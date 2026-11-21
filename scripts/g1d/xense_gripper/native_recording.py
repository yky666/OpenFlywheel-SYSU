"""Pre-action Aurora observations from native body poses and cooked colliders."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from env.global_configs import ROBOTS_PATH
from env.robot_manager.aurora_contract import (
    CHANNELS,
    GRASP_SENSOR_MARGIN_M,
    fixed_assembly_pairs,
)
from env.robot_manager.tactile_geometry import object_matrix
from scripts.g1d.cup_hold import finger_hold, world_bottom
from scripts.g1d.xense_gripper.urdf_tools import origin_transform


def array(value):
    return np.asarray(value.detach().cpu() if hasattr(value, "detach") else value)


def unintended_room_contacts(payload, body_names):
    """Positive native robot-room impulses, allowing the base's ground supports."""
    supports = {"AGV_link", "Left_Wheel_Link", "RIght_Wheel_Link"}
    violations = []
    for batch in (payload or {}).get("batches", []):
        for contact in batch["contacts"]:
            actors = (contact["actor0"], contact["actor1"])
            for index in (0, 1):
                name = actors[index].split("/")[-1]
                if name in body_names and name not in supports and "/Rooms/" in actors[1 - index]:
                    impulse = sum(float(np.linalg.norm(value)) for value in contact["impulses"])
                    if impulse > 0:
                        violations.append(dict(robot_link=name, room_actor=actors[1 - index], impulse_ns=impulse))
    return violations


NATIVE_RGB_CAMERAS = ("cam_head", "cam_head_right", "cam_third")


def native_rgb_files(directory, success):
    """Resolve exact episode filenames so left head never aliases right head."""
    if not isinstance(success, bool):
        raise ValueError("A completed native verdict is required")
    suffix = "success" if success else "fail"
    files = {camera: Path(directory) / f"episode_0000000_{camera}_{suffix}.mp4" for camera in NATIVE_RGB_CAMERAS}
    for path in files.values():
        if not path.is_file():
            raise FileNotFoundError(path)
    return files


def native_rgb_reference(env, physics_time):
    captured_time = getattr(env, "aurora_last_rgb_time_s", None)
    if captured_time is None or not np.isfinite(captured_time) or abs(captured_time - physics_time) > 1e-7:
        raise ValueError("RGB capture and tactile observation have different physics times")
    writers = getattr(env, "video_writers", {}).get(0, {})
    cameras = NATIVE_RGB_CAMERAS
    if any(camera not in writers for camera in cameras):
        raise ValueError("Missing native RGB camera stream")
    counts = [int(writers[camera].n_frames) for camera in cameras]
    if min(counts) < 1 or len(set(counts)) != 1:
        raise ValueError("Native RGB camera streams have incomplete frame coverage")
    return dict(zip(cameras, (count - 1 for count in counts)))


def cube_collision_triangles(size):
    from trimesh.creation import box

    if not np.isfinite(size) or size <= 0:
        raise ValueError("Native Cube size must be finite and positive")
    mesh = box(extents=[size, size, size])
    return np.asarray(mesh.vertices), np.asarray(mesh.faces)


def cooked_geometry(stage, actor):
    from omni.physx import get_physx_cooking_interface
    from omni.physx.bindings._physx import PhysxCollisionRepresentationResult
    from pxr import PhysicsSchemaTools, Usd, UsdGeom, UsdPhysics, UsdUtils

    cache = UsdGeom.XformCache()
    actor_world = np.asarray(cache.GetLocalToWorldTransform(actor)).T
    actor_scale = np.linalg.norm(actor_world[:3, :3], axis=0)
    stage_id = UsdUtils.StageCache.Get().GetId(stage).ToLongInt()
    if stage_id < 0:
        stage_id = UsdUtils.StageCache.Get().Insert(stage).ToLongInt()
    vertices, triangles, sources = [], [], []
    for prim in Usd.PrimRange(actor, Usd.TraverseInstanceProxies()):
        if prim.IsA(UsdGeom.Xform):
            continue
        if not prim.HasAPI(UsdPhysics.CollisionAPI):
            continue
        if UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get() is False:
            continue
        representation = "physx_cooked_convex"
        if prim.IsA(UsdGeom.Cube):
            result = [cube_collision_triangles(float(UsdGeom.Cube(prim).GetSizeAttr().Get()))]
            representation = "exact_usd_cube"
        elif prim.IsA(UsdGeom.Mesh):
            result = []

            def receive(status, convexes):
                if status != PhysxCollisionRepresentationResult.RESULT_VALID:
                    raise ValueError("Native cooked collision geometry unavailable: " + str(status))
                for convex in convexes:
                    points = np.asarray([list(point) for point in convex.vertices], dtype=float)
                    faces = []
                    for polygon in convex.polygons:
                        ids = list(convex.indices)[polygon.index_base : polygon.index_base + polygon.num_vertices]
                        faces.extend([[ids[0], ids[index], ids[index + 1]] for index in range(1, len(ids) - 1)])
                    result.append((points, faces))

            get_physx_cooking_interface().request_convex_collision_representation(
                stage_id,
                PhysicsSchemaTools.sdfPathToInt(prim.GetPath()),
                False,
                receive,
            )
        else:
            raise ValueError("Unsupported native tactile collider: " + str(prim.GetPath()))
        if not result:
            raise ValueError("No collision pieces returned for " + str(prim.GetPath()))
        relative = np.asarray(cache.ComputeRelativeTransform(prim, actor)[0]).T
        for points, faces in result:
            local = (points @ relative[:3, :3].T + relative[:3, 3]) * actor_scale
            offset = len(vertices)
            vertices.extend(local.tolist())
            triangles.extend((np.asarray(faces, dtype=int) + offset).tolist())
        sources.append(
            dict(
                path=str(prim.GetPath()),
                convex_pieces=len(result),
                mesh_to_actor=relative.tolist(),
                representation=representation,
            )
        )
    if not triangles:
        raise ValueError("No native collision triangles for " + str(actor.GetPath()))
    geometry = dict(kind="triangle_mesh", vertices_local_m=vertices, triangles=triangles)
    geometry["provenance"] = dict(
        source="PhysX cooked convex meshes and exact USD primitive colliders",
        actor_scale=actor_scale.tolist(),
        colliders=sources,
    )
    return geometry


class NativeTactileRecorder:
    def __init__(
        self,
        env,
        destination,
        labels,
        fps=30,
        expert_parameters=None,
        monitor=None,
        terminal_details=None,
        instruction=None,
        object_sources=None,
    ):
        from isaacsim.core.utils.stage import get_current_stage
        import omni.physics.tensors as tensors

        self.env, self.out, self.labels, self.count = env, Path(destination), tuple(labels), 0
        self.monitor = env.cup_hold if monitor is None else monitor
        self.terminal_details = terminal_details
        self.object_sources = object_sources
        if object_sources is not None and set(object_sources) != set(self.labels):
            raise ValueError("Native object-source labels differ from the recording labels")
        if env.num_envs != 1:
            raise ValueError("Native tactile recording requires one environment")
        self.out.mkdir(parents=True, exist_ok=False)
        manager = env.robot_manager
        self.robots = [robot for robot in manager.robot_list if robot.type == "target"]
        if len(self.robots) != 2 or any(robot.asset_name != "g1d_aurora_lite_ws" for robot in self.robots):
            raise ValueError("Registered full dual-arm Aurora body required")
        self.key = manager.robot_key[manager.robot_list.index(self.robots[0])]
        if any(manager.robot_key[manager.robot_list.index(robot)] is not self.key for robot in self.robots):
            raise ValueError("Expected both arms in one coupled articulation")
        urdf_path = Path(ROBOTS_PATH) / "g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"
        urdf = ET.parse(urdf_path).getroot()
        self.local, self.body_ids = {}, {}
        for channel in CHANNELS:
            side, pad = channel.split("_")
            name = f"{side}_aurora_{pad}_gel_link"
            self.body_ids[channel] = self.key.body_names.index(name)
            self.local[channel] = origin_transform(
                urdf.find(f"joint[@name='{side}_aurora_{pad}_contact_frame_fixed']/origin")
            )
        stage = get_current_stage()
        self.lm = env.scene_manager.layout_manager
        actors, geometry = {}, {}
        for label in labels:
            if object_sources is None:
                obj = self.lm.get_scene_object(0, self.lm.get_instance_name(0, label))
                actors[label] = obj.usd_prim_path
            else:
                actors[label] = object_sources[label]["actor_path"]
            geometry[label] = (
                object_sources[label]["geometry"]
                if object_sources is not None and "geometry" in object_sources[label]
                else cooked_geometry(stage, stage.GetPrimAtPath(actors[label]))
            )
        self.particle_actors = {name for name, value in geometry.items() if value["kind"] == "particle_cloud"}
        if self.particle_actors and len(self.particle_actors) != len(self.labels):
            raise ValueError("The cloth recorder requires a particle-only task actor set")
        self.task_actors = set(actors.values())
        self.robot_link_names = set(self.key.body_names)
        robot_paths = self.monitor.contacts.robot_paths
        self.physics = tensors.create_simulation_view("torch")
        self.physics.set_subspace_roots("/")
        self.views = {}
        for channel in () if self.particle_actors else CHANNELS:
            side, pad = channel.split("_")
            paths = [path for path in robot_paths if path.endswith(f"/{side}_aurora_{pad}_gel_link")]
            if len(paths) != 1:
                raise ValueError("Missing or ambiguous native tactile pad actor")
            view = self.physics.create_rigid_contact_view(paths, [list(actors.values())], max_contact_data_count=512)
            if view.sensor_count != 1 or view.filter_count != len(actors):
                raise ValueError("Incomplete four-pad native contact coverage")
            self.views[channel] = view
        self.dt = float(env.sim.sim.get_physics_dt())
        schema = dict(
            channels=CHANNELS,
            objects=geometry,
            fps=fps,
            sim_dt_s=self.dt,
            source_frames="pre-action native body and collision observations",
            native_rgb_association="same physics time; per-frame native VideoStreamWriter indices",
            task=env.task_name,
            instruction=instruction
            or "Lift both cups, pour the beans into the receiving cup, and restore the source upright.",
            native_force=(
                "last physics-step rigid normal/friction force, N; unavailable entries have an explicit validity mask"
            ),
            native_force_available={channel: not bool(self.particle_actors) for channel in CHANNELS},
            cloth_fixture_force=(
                "1 kg no-slip fixture momentum change per native physics step, N; estimated constraint reaction"
            ),
            urdf_sha256=hashlib.sha256(urdf_path.read_bytes()).hexdigest(),
            asset_directory=str(urdf_path.parent.resolve()),
            model_version=json.loads((urdf_path.parent / "model_contract.json").read_text()).get("model_version"),
            fixed_assembly_collision_filters=fixed_assembly_pairs(urdf_path.read_text()),
            hardware_connected=False,
            body_names=list(self.key.body_names),
            joint_soft_limits=array(self.key.data.soft_joint_pos_limits[0]).tolist(),
            native_root_pose_wxyz=array(self.key.data.root_pose_w[0]).tolist(),
            native_actor_filters=actors,
            contact_sidecar="native_contacts.jsonl.gz",
            expert_parameters={
                **(expert_parameters or {}),
                "requested_physical_speed_scale": float(os.environ.get("AURORA_SPEED_SCALE", "1")),
            },
            grasp_planning=(
                dict(
                    assigned_sensor_halfspace_margin_m=GRASP_SENSOR_MARGIN_M,
                    maximum_jaw_force_preload_m=40.0 / 1e4,
                    jaw_geometry_source="measured joints while closing; commanded geometry while opening",
                    native_actual_sensor_solids_checked=True,
                    scope="Assigned gel-object pairs only; sensor solid intersection remains forbidden",
                )
                if env.task_name in {"g1d_put_phone_into_the_box", "g1d_folder_return", "g1d_bimanual_unscrew"}
                else None
            ),
            source_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        )
        pending_schema = self.out / "scene_schema.pending.json"
        pending_schema.write_text(json.dumps(schema, indent=2) + "\n")
        pending_schema.replace(self.out / "scene_schema.json")
        self.contact_stream = gzip.open(self.out / "native_contacts.jsonl.gz", "wt", compresslevel=3)
        self.contact_count = 0

    def object_pose(self, label):
        if self.object_sources is None:
            pos, quat = self.lm.get_instance_pose(0, label=label, relative=False)
            pose = np.r_[array(pos).reshape(-1), array(quat).reshape(-1)]
        else:
            pose = np.asarray(self.object_sources[label]["world_pose"](), dtype=float)
        if pose.shape != (7,) or not np.isfinite(pose).all() or np.linalg.norm(pose[3:]) < 1e-9:
            raise ValueError("Invalid native object-body pose for " + label)
        return pose

    def sample(self, action, phase):
        manager = self.env.robot_manager
        positions = array(self.key.data.joint_pos[0]).copy()
        targets = array(self.key.data.joint_pos_target[0]).copy()
        for robot in self.robots:
            arm = manager.process_name(robot.arm_name)
            grip = manager.process_name(robot.gripper_name)
            targets[list(robot.arm_joint_indices)] = np.asarray(action[arm], dtype=float)
            targets[list(robot.gripper_joint_indices)] = float(np.asarray(action[grip]).reshape(-1)[0]) * 0.0425
        names = list(self.key.joint_names)
        if "waist_joint_state" in action:
            targets[[names.index(name) for name in ("torso_Joint", "Yaw_Joint")]] = action["waist_joint_state"]
        if "lift_joint_state" in action:
            targets[[names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]] = (
                float(action["lift_joint_state"][0]) / 2
            )
        pads, normal, friction = {}, {}, {}
        body_poses = array(self.key.data.body_link_pose_w[0])
        for channel in CHANNELS:
            pose = body_poses[self.body_ids[channel]]
            pads[channel] = (object_matrix(pose) @ self.local[channel]).tolist()
            if channel not in self.views:
                normal[channel], friction[channel] = [0.0] * 3, [0.0] * 3
                continue
            view = self.views[channel]
            force = array(view.get_contact_force_matrix(dt=self.dt)).reshape(-1, 3).sum(axis=0)
            forces, _, counts, starts = view.get_friction_data(dt=self.dt)
            forces, counts, starts = array(forces), array(counts).reshape(-1), array(starts).reshape(-1)
            shear = np.zeros(3)
            for count, start in zip(counts, starts):
                if count:
                    shear += forces[int(start) : int(start + count)].sum(axis=0)
            if int(counts.sum()) >= 512 or not np.isfinite(np.r_[force, shear]).all():
                raise ValueError("Incomplete or non-finite native force observation")
            normal[channel], friction[channel] = force.tolist(), shear.tolist()
        objects = {}
        for label in self.labels:
            objects[label] = dict(pose_wxyz=self.object_pose(label).tolist())
            if label in getattr(self, "particle_actors", ()):
                from scripts.g1d.xense_gripper.particle_recording import write_particles

                source = self.object_sources[label]
                objects[label].update(
                    write_particles(self.out, label, self.count, array(source["particle_positions"]()))
                )
                objects[label]["fixture_reactions"] = source["fixture_reactions"]()
        timestamp = float(self.env.sim.sim.current_time)
        rgb_indices = native_rgb_reference(self.env, timestamp)
        contacts = self.monitor.last_payload
        self_impulse, unintended_impulse = 0.0, 0.0
        for batch in (contacts or {}).get("batches", []):
            for row in batch["contacts"]:
                actors = (row["actor0"], row["actor1"])
                robot = [actor.split("/")[-1] in self.robot_link_names for actor in actors]
                impulse = sum(float(np.linalg.norm(value)) for value in row["impulses"])
                if all(robot):
                    self_impulse = max(self_impulse, impulse)
                for index in (0, 1):
                    if robot[index] and actors[1 - index] in self.task_actors and "_gel_link" not in actors[index]:
                        unintended_impulse = max(unintended_impulse, impulse)
        self.contact_stream.write(
            json.dumps(dict(frame_id=self.count, simulation_time_s=timestamp, report=contacts), allow_nan=False) + "\n"
        )
        self.contact_count += 1
        frame = dict(
            frame_id=self.count,
            simulation_time_s=timestamp,
            native_rgb_frame_indices=rgb_indices,
            phase=phase,
            expert_reference=getattr(self.env, "aurora_expert_reference", None),
            joint_names=list(self.key.joint_names),
            joint_pos_m_or_rad=positions.tolist(),
            target_m_or_rad=targets.tolist(),
            pad_world=pads,
            objects=objects,
            native_force_available={channel: channel in self.views for channel in CHANNELS},
            native_contact_normal_force_w_n=normal,
            native_friction_force_w_n=friction,
            body_pose_wxyz=body_poses.tolist(),
            native_contact_report_frame_id=self.count,
            robot_self_contact_impulse_ns=self_impulse,
            unintended_robot_object_impulse_ns=unintended_impulse,
            aux_action={
                name: list(action[name]) for name in ("waist_joint_state", "lift_joint_state") if name in action
            },
        )
        with (self.out / "frames.jsonl").open("a") as stream:
            stream.write(json.dumps(frame, allow_nan=False) + "\n")
        self.count += 1

    def close(self, executed_frames):
        self.contact_stream.close()
        monitor = self.monitor
        poses = {}
        for label in self.labels:
            poses[label] = self.object_pose(label).tolist()
        timestamp = float(self.env.sim.sim.current_time)
        try:
            rgb_indices = native_rgb_reference(self.env, timestamp)
            rgb_error = None
        except ValueError as error:
            rgb_indices, rgb_error = None, str(error)
        if self.terminal_details is None:
            task_state = dict(
                cup_hold=dict(
                    failed=monitor.failed,
                    seen_airborne=monitor.seen_airborne,
                    last_valid=monitor.last_valid,
                    failure_reason=getattr(monitor, "failure_reason", None),
                    table_top_m=monitor.table,
                    bottom_by_label_m={
                        label: world_bottom(pose, monitor.bboxes[label]) for label, pose in poses.items()
                    },
                    held_by_label={
                        label: finger_hold(
                            monitor.contacts.active,
                            actor,
                            monitor.assignment[label],
                            monitor.contacts.robot_paths,
                            monitor.finger_prefixes[monitor.assignment[label]],
                        )
                        if monitor.assignment is not None
                        else None
                        for label, actor in monitor.paths.items()
                    },
                ),
            )
        else:
            task_state = dict(task_state=self.terminal_details())
        terminal = dict(
            simulation_time_s=timestamp,
            executed_frames=executed_frames,
            joint_names=list(self.key.joint_names),
            joint_pos_m_or_rad=array(self.key.data.joint_pos[0]).tolist(),
            body_pose_wxyz=array(self.key.data.body_link_pose_w[0]).tolist(),
            objects=poses,
            native_rgb_frame_indices=rgb_indices,
            native_rgb_error=rgb_error,
            normal_force_by_actor_w_n={
                channel: array(view.get_contact_force_matrix(dt=self.dt)).reshape(-1, 3).tolist()
                for channel, view in self.views.items()
            },
            **task_state,
            native_contact_report=monitor.last_payload,
            active_native_contacts=list(monitor.contacts.active.values()),
        )
        pending_terminal = self.out / "terminal_state.pending.json"
        pending_terminal.write_text(json.dumps(terminal, allow_nan=False))
        pending_terminal.replace(self.out / "terminal_state.json")
        pending_receipt = self.out / "recording_complete.pending.json"
        pending_receipt.write_text(
            json.dumps(
                dict(
                    frames=self.count,
                    executed_frames=executed_frames,
                    contact_records=self.contact_count,
                    terminal_state_sha256=hashlib.sha256((self.out / "terminal_state.json").read_bytes()).hexdigest(),
                    contact_sidecar_sha256=hashlib.sha256(
                        (self.out / "native_contacts.jsonl.gz").read_bytes()
                    ).hexdigest(),
                    hardware_connected=False,
                )
            )
        )
        pending_receipt.replace(self.out / "recording_complete.json")
