"""Native PhysX observations and motor expert for the registered three-slot rack."""

import hashlib
import itertools
import json
import os
from pathlib import Path
import time

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.folder_runtime.expert import Episode as FolderEpisode, ReplayEpisode as FolderReplayEpisode, adapted
from scripts.g1d.folder_runtime.protocol import load
from scripts.g1d.folder_runtime.shape import reconstruct as original_reconstruct
from scripts.g1d.folder_runtime.telemetry import FolderTelemetry
from scripts.g1d.unscrew_runtime.gripper_feedback import preload_opening
from scripts.g1d.unscrew_runtime.judge import Judge
from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry
from scripts.objects.file_rack_geometry import FLOOR, FRONT_HEIGHT, HEIGHT, placement_metrics, slot_bounds

TASK = "g1d_folder_return_to_rack"
PROFILE = "synthetic_a4_hard_source_recovered_v1"
ROOT = Path(__file__).resolve().parents[2]


def motion_profile():
    override = os.environ.get("RACK_MOTION_PROFILE")
    profile = None
    if override is None and os.environ.get("ROBODOJO_REPLAY"):
        replay = json.loads(os.environ["ROBODOJO_REPLAY"])
        source = Path(next(iter(replay["episodes"].values()))).with_suffix(".json")
        profile = json.loads(source.read_text()).get("rack_motion_profile")
    if profile is None:
        path = Path(override) if override else ROOT / "real2sim/tasks" / TASK / "motion.json"
        profile = json.loads(path.read_text())
    numeric = [
        *profile["grasp_yaw_deg"],
        *profile["grasp_lateral_offsets_m"],
        *profile.get("grasp_edge_insets_m", []),
        profile["upright_yaw_deg"],
        profile["pre_release_clearance_m"],
        profile["front_lip_clearance_m"],
        profile["turn_raise_m"],
        profile["turn_outboard_inset_m"],
    ]
    if not np.isfinite(numeric).all() or max(abs(x) for x in profile["grasp_lateral_offsets_m"]) > 0.10:
        raise ValueError("Invalid rack grasp/placement motion profile")
    if any(abs(x) > 0.03 for x in profile.get("grasp_edge_insets_m", [])):
        raise ValueError("Rack edge inset exceeds the bounded grasp search")
    if any(x not in (0, 180) for x in profile.get("grasp_jaw_roll_flips_deg", [])):
        raise ValueError("Unsupported rack jaw roll flip")
    if not 0 <= profile.get("lift_assist_m", 0) <= 0.30:
        raise ValueError("Native column assist is outside the bounded task range")
    if not 0 <= profile.get("placement_lift_m", 0) <= 0.42 - profile.get("lift_assist_m", 0):
        raise ValueError("Placement column height exceeds the native total range")
    entry = profile.get("entry_lift_m")
    if entry is not None:
        if not np.isfinite(entry) or not 0 <= entry <= 0.42 - profile.get("lift_assist_m", 0):
            raise ValueError("Entry column height exceeds the native total range")
        if not profile.get("lift_assist_m", 0):
            raise ValueError("Entry staging requires the native column-assisted expert")
    transit_height = profile.get("column_raise_height_m")
    if transit_height is not None and (
        not np.isfinite(transit_height) or not profile.get("placement_lift_m", 0) <= transit_height <= 0.42
    ):
        raise ValueError("Transit column height must be above placement and within the native stroke")
    lift_steps = profile.get("lift_clearance_steps", 100)
    if type(lift_steps) is not int or not 0 < lift_steps <= 2700:
        raise ValueError("Lift clearance controls must fit the native episode budget")
    column_steps = profile.get("column_raise_steps")
    if column_steps is not None and (type(column_steps) is not int or not 0 < column_steps <= 2700):
        raise ValueError("Column raise controls must fit the native episode budget")
    pre_column_offset = np.asarray(profile.get("pre_column_offset_m", [0, 0, 0.03]), float)
    if pre_column_offset.shape != (3,) or not np.isfinite(pre_column_offset).all():
        raise ValueError("Pre-column carry offset must be a finite XYZ vector")
    vertical_offset = profile.get("grasp_vertical_offset_m", 0)
    if not np.isfinite(vertical_offset) or abs(vertical_offset) > 0.015:
        raise ValueError("Vertical grasp adjustment exceeds 15 mm")
    if profile.get("grasp_affordance", "cover") not in ("cover", "metal_clip", "metal_clip_depth"):
        raise ValueError("Unsupported authored folder grasp affordance")
    grasp_seed = profile.get("grasp_endpoint_seed")
    if grasp_seed is not None:
        grasp_seed = np.asarray(grasp_seed, float)
        if grasp_seed.shape != (7,) or not np.isfinite(grasp_seed).all():
            raise ValueError("Grasp seed must contain seven finite joint angles")
    entry_guides = np.asarray(profile.get("entry_joint_waypoints", []), float)
    if entry_guides.size and (
        entry_guides.ndim != 2 or entry_guides.shape[1] != 7 or not np.isfinite(entry_guides).all()
    ):
        raise ValueError("Invalid open-hand entry guide waypoints")
    feedback_slew = profile.get("transport_feedback_slew_m", 0.0001)
    if not np.isfinite(feedback_slew) or not 0 < feedback_slew <= 0.0001:
        raise ValueError("Transport pressure slew must not exceed the legacy 100 um limit")
    settle_steps = profile.get("transport_feedback_settle_steps", 0)
    if type(settle_steps) is not int or not 0 <= settle_steps <= 300:
        raise ValueError("Transport pressure settling controls exceed the bounded hold")
    release_clearance = profile.get("release_column_clearance_m", 0)
    if not np.isfinite(release_clearance) or not 0 <= release_clearance <= 0.02:
        raise ValueError("Release column clearance must stay within 20 mm")
    if profile.get("placement_lift_m", 0) + release_clearance > 0.42:
        raise ValueError("Release column height exceeds the native stroke")
    retreat = profile.get("release_retreat_tool_m", 0)
    if not np.isfinite(retreat) or not 0 <= retreat <= 0.15:
        raise ValueError("Tool-axis release retreat exceeds the bounded150mm stroke")
    if retreat and (not profile.get("coordinated_slot", False) or profile.get("entry_waist_joint_state") is None):
        raise ValueError("Tool-axis release retreat requires native coordinated arm and waist targets")
    retreat_steps = profile.get("release_retreat_steps", 120)
    if type(retreat_steps) is not int or not 0 < retreat_steps <= 600:
        raise ValueError("Tool-axis release retreat duration exceeds its bounded leg budget")
    lower_steps = profile.get("column_lower_steps")
    if lower_steps is not None and (type(lower_steps) is not int or not 0 < lower_steps <= 2700):
        raise ValueError("Column lowering controls must fit the native episode budget")
    if type(profile.get("post_turn_alignment", False)) is not bool:
        raise ValueError("Post-turn alignment mode must be boolean")
    freeze_feedback = profile.get("transport_feedback_freeze_after_settle", False)
    if type(freeze_feedback) is not bool:
        raise ValueError("Transport feedback freeze mode must be boolean")
    feedback_preload = profile.get("transport_feedback_preload_m")
    if feedback_preload is not None and (not np.isfinite(feedback_preload) or not 0 <= feedback_preload <= 0.012):
        raise ValueError("Transport feedback preload exceeds the native grasp preload range")
    if freeze_feedback and (feedback_preload is None or not settle_steps):
        raise ValueError("Transport feedback freeze requires measured preload and a positive settling hold")
    transport_preload = profile.get("transport_preload_m")
    if transport_preload is not None:
        if not np.isfinite(transport_preload) or not 0 <= transport_preload <= 0.012:
            raise ValueError("Transport preload exceeds the native grasp preload range")
        steps = profile.get("transport_pressure_steps", 120)
        if type(steps) is not int or steps <= 0:
            raise ValueError("Transport pressure ramp requires a positive control count")
    if profile.get("transport_strategy") == "joint":
        seed = np.asarray(profile.get("place_endpoint_seed", []), float)
        retreat = np.asarray(profile.get("withdraw_offset_m", [0, -0.09, 0.10]), float)
        if seed.shape != (7,) or retreat.shape != (3,) or not np.isfinite(np.r_[seed, retreat]).all():
            raise ValueError("Invalid middle-slot joint transport parameters")
        slot_y_offset = profile.get("slot_y_offset_m", 0)
        if not np.isfinite(slot_y_offset) or abs(slot_y_offset) > 0.02:
            raise ValueError("Middle-slot depth offset exceeds 20 mm")
        if profile.get("lift_assist_m", 0) and not 0 < retreat[2] <= 0.42 - profile.get("placement_lift_m", 0):
            raise ValueError("Column withdrawal offset exceeds the native stroke")
        if abs(profile.get("slot_x_offset_m", 0.01)) > 0.03:
            raise ValueError("Middle-slot endpoint offset exceeds its bounded search")
        guides = np.asarray(profile.get("transport_joint_waypoints", []), float)
        if guides.size and (guides.ndim != 2 or guides.shape[1] != 7 or not np.isfinite(guides).all()):
            raise ValueError("Joint transport guides must be finite seven-joint waypoints")
    waist = profile.get("entry_waist_joint_state")
    if waist is not None and (np.asarray(waist).shape != (2,) or not np.isfinite(waist).all()):
        raise ValueError("Entry waist target requires finite yaw/pitch radians")
    engage_depth = profile.get("grasp_engage_depth_m", 0.0143)
    if not np.isfinite(engage_depth) or not 0 < engage_depth <= 0.02:
        raise ValueError("Clip engagement depth exceeds the bounded 20 mm approach")
    supported_release = profile.get("supported_slot_release", False)
    if type(supported_release) is not bool:
        raise ValueError("Supported slot release must be boolean")
    if supported_release and (not profile.get("lift_assist_m", 0) or profile.get("transport_strategy") != "joint"):
        raise ValueError("Supported slot release requires native joint/column transport")
    pre_raise_steps = profile.get("coordinated_pre_raise_steps", 300)
    if type(pre_raise_steps) is not int or not 0 < pre_raise_steps <= 600:
        raise ValueError("Coordinated pre-raise duration exceeds the bounded leg budget")
    alignment_steps = profile.get("coordinated_alignment_steps", 100)
    if type(alignment_steps) is not int or not 0 < alignment_steps <= 600:
        raise ValueError("Coordinated alignment duration exceeds the bounded leg budget")
    coordinated_steps = profile.get("coordinated_slot_steps", 300)
    if type(coordinated_steps) is not int or not 0 < coordinated_steps <= 600:
        raise ValueError("Coordinated slot duration exceeds the bounded leg budget")
    if type(profile.get("coordinated_slot", False)) is not bool:
        raise ValueError("Coordinated slot mode must be boolean")
    if profile.get("coordinated_slot", False) and waist is None:
        raise ValueError("Coordinated slot motion requires recorded native waist targets")
    wrist_hint = profile.get("coordinated_wrist_pitch_hint_rad")
    if wrist_hint is not None and (not np.isfinite(wrist_hint) or abs(wrist_hint) > np.pi):
        raise ValueError("Coordinated wrist pitch hint must be finite radians within pi")
    yaw_floor = profile.get("coordinated_wrist_yaw_floor_rad")
    if yaw_floor is not None and (not np.isfinite(yaw_floor) or abs(yaw_floor) > np.pi):
        raise ValueError("Coordinated wrist yaw floor must be finite radians within pi")
    supported_peel = profile.get("supported_clip_peel", False)
    if type(supported_peel) is not bool:
        raise ValueError("Supported clip peel mode must be boolean")
    if supported_peel and (
        profile.get("grasp_affordance") != "metal_clip_depth"
        or waist is None
        or not profile.get("direct_column_liftoff", False)
        or not profile.get("lift_assist_m", 0)
    ):
        raise ValueError("Supported clip peel requires the native depth-clip and waist/column controller")
    prior = profile.get("recorded_joint_column_prior")
    if prior is not None:
        path = ROOT / prior["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != prior["sha256"]:
            raise ValueError("Recorded joint prior hash differs from its verified source")
        rows = json.loads(path.read_text())["controls"]
        for row in rows:
            command = np.asarray(row["motor"], float)
            height = row["height_m"]
            if command.shape != (7,) or not np.isfinite(command).all():
                raise ValueError("Recorded joint prior requires seven finite motor targets")
            if type(height) not in (int, float) or not np.isfinite(height) or not 0 <= height <= 0.42:
                raise ValueError("Recorded column target exceeds the native stroke")
        if not 0 < len(rows) <= 2700:
            raise ValueError("Recorded prior exceeds the native episode budget")
    return profile


def rack_binding():
    from env.global_configs import object_dir

    directory = Path(object_dir("Rigid/file_rack/00000"))
    expected = json.loads((ROOT / "real2sim/tasks" / TASK / "rack_asset_binding.json").read_text())
    for name, digest in expected["files"].items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Registered rack asset changed: " + name)
    return expected


def reconstruct(raw, profile):
    frame = original_reconstruct(raw, profile)
    pose = np.asarray(raw["rack_pose"], float)
    rotation = demo.from_wxyz(pose[3:])
    points = profile["points"]
    corners = np.array(list(itertools.product(*zip(points.min(0), points.max(0)))))
    folder_pose = np.asarray(raw["folder_pose"], float)
    world = demo.from_wxyz(folder_pose[3:]).apply(corners) + folder_pose[:3]
    local = rotation.inv().apply(world - pose[:3])
    geometry = placement_metrics(local, 1)
    upright = float(
        np.degrees(np.arccos(np.clip(abs((rotation.inv() * demo.from_wxyz(folder_pose[3:])).as_matrix()[2, 1]), 0, 1)))
    )
    tilt = float(np.degrees(np.arccos(np.clip(rotation.as_matrix()[2, 2], -1, 1))))
    hand = np.asarray(raw.get("hand_bounds_world", raw.get("hand_collision_vertices_world")), float)
    if hand.ndim != 2 or hand.shape[1] != 3 or not len(hand) or not np.isfinite(hand).all():
        raise ValueError("Native right-hand collision geometry missing")
    # AABB separation is a conservative lower bound on full hand/object clearance.
    separation = np.maximum(np.maximum(hand.min(0) - world.max(0), world.min(0) - hand.max(0)), 0)
    clearance = float(np.linalg.norm(separation))
    support = np.asarray(raw["rack_support_impulse"], float)
    if support.shape != (3,) or not np.isfinite(support).all():
        raise ValueError("Invalid filtered folder/rack contact impulse")
    folder = frame["folder"]
    folder["inside_target"] = bool(geometry["inside_slot"] and geometry["on_floor"] and upright <= 5)
    folder["supported"] = bool(np.dot(support, rotation.apply([0, 0, 1])) > 5e-5 and geometry["on_floor"])
    folder["released"] = bool(folder["released"] and clearance >= 0.03)
    frame["safety"]["solver_invalid"] |= bool(tilt > 5 or raw["rack_contact_error"] is not None)
    frame["diagnostics"].update(
        geometry,
        folder_upright_deg=upright,
        rack_tilt_deg=tilt,
        hand_clearance_m=clearance,
        rack_support_impulse_ns=support.tolist(),
    )
    return frame


class RackTelemetry(FolderTelemetry):
    def __init__(self, env, table):
        self.binding = rack_binding()
        super().__init__(env, table, profile_id=PROFILE)
        self.judge = Judge(load(TASK))
        lm = env.scene_manager.layout_manager
        rack = lm.get_scene_object(0, lm.get_instance_name(0, "file_rack"))
        self.rack_contact = self.contact.source.sim_view.create_rigid_contact_view(
            self.contact.source.phone_path, [rack.usd_prim_path], max_contact_data_count=256
        )
        if self.rack_contact.sensor_count != 1:
            raise RuntimeError("Native folder/rack pair sensor missing")
        if self.native_hands:
            model = self.native_hands[1].robot.asset_name
            urdf = ROOT / "Assets/Robots" / model / "robot.urdf"
            dynamics = json.loads((urdf.parent / "vendor_dynamics.json").read_text())
            hand_links = set(dynamics["right"]["rigid_bodies"])
        else:
            urdf = ROOT / "Assets/Robots/g1d/g1d_dex1.urdf"
            hand_links = None
        self.hand_model = model if self.native_hands else "g1d"
        self.hand_urdf_sha256 = hashlib.sha256(urdf.read_bytes()).hexdigest()
        if self.native_hands:
            from scripts.dexhands.bench.arm_mesh_guard import source_filters

            contract = json.loads((urdf.parent / "model_contract.json").read_text())
            self.rack_geometry = RobotGeometry(urdf, physics_contract=source_filters(urdf, contract))
        else:
            self.rack_geometry = RobotGeometry(urdf)
        if hand_links is None:
            hand_links = {name for name, *_ in self.rack_geometry.colliders if name.startswith("right_dex1_")}
        grouped = {}
        for name, _, points, _ in self.rack_geometry.colliders:
            if name in hand_links:
                grouped.setdefault(name, []).append(points)
        self.hand_points = {self.key.body_names.index(name): np.concatenate(parts) for name, parts in grouped.items()}

    def pose(self, label):
        return super().pose("file_rack" if label == "folder_home" else label)

    def measure(self):
        frame = super().measure()
        raw = frame["raw"]
        body_poses = demo.as_np(self.key.data.body_link_pose_w[0]).reshape(-1, 7)
        vertices = []
        for index, points in self.hand_points.items():
            pose = body_poses[index]
            vertices.append(demo.from_wxyz(pose[3:]).apply(points) + pose[:3])
        hand = np.concatenate(vertices)
        bounds = np.array([hand.min(0), hand.max(0)])
        error = None
        try:
            support = demo.as_np(self.rack_contact.get_contact_force_matrix(dt=1.0)).reshape(-1, 3).sum(0)
        except Exception as exc:
            support, error = np.zeros(3), repr(exc)
        lift_indices = [self.key.joint_names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]
        lift_position = float(demo.as_np(self.key.data.joint_pos[0, lift_indices]).sum())
        lift_velocity = float(demo.as_np(self.key.data.joint_vel[0, lift_indices]).sum())
        waist_names = ("torso_Joint", "Yaw_Joint")
        waist_indices = [self.key.joint_names.index(name) for name in waist_names if name in self.key.joint_names]
        raw.update(
            waist_position_rad=demo.as_np(self.key.data.joint_pos[0, waist_indices]).tolist(),
            waist_velocity_rad_s=demo.as_np(self.key.data.joint_vel[0, waist_indices]).tolist(),
            lift_position_m=lift_position,
            lift_velocity_m_s=lift_velocity,
            rack_pose=self.pose("file_rack").tolist(),
            rack_asset=self.binding,
            rack_support_impulse=support.tolist(),
            rack_contact_error=error,
            hand_bounds_world=bounds.tolist(),
            hand_model=self.hand_model,
            hand_urdf_sha256=self.hand_urdf_sha256,
            hand_link_poses_world_wxyz={
                self.key.body_names[index]: body_poses[index].tolist() for index in self.hand_points
            },
        )
        return dict(raw=raw, **reconstruct(raw, self.profile))


def rack_floor_contacts(obstacles, rack_pose, body_vertices, margin):
    """Bound intentional seating to the registered floor plane and underlying tabletop.

    Side panels retain the ordinary clearance margin. The payload stays at least
    floor-minus0.5mm above every lower obstacle, including the tabletop below it.
    """
    rack = np.asarray(rack_pose, float)
    rotation = demo.from_wxyz(rack[3:])
    vertices = np.asarray(body_vertices, float)
    local = rotation.inv().apply(vertices - rack[:3])
    floor_z = FLOOR - HEIGHT / 2
    floor_points = local.copy()
    floor_points[:, 2] = floor_z
    floor_world = rotation.apply(floor_points) + rack[:3]
    floor_low, floor_high = floor_world[:, 2].min(), floor_world[:, 2].max()
    contacts = {}
    for obstacle in obstacles:
        label = obstacle.get("label")
        points = obstacle["vertices"]
        if label == "file_rack":
            top = rotation.inv().apply(points - rack[:3])[:, 2].max()
            eligible = floor_z - 0.01 <= top <= floor_z + 1e-5
        elif label == "room":
            top = points[:, 2].max()
            eligible = floor_low - 0.01 <= top <= floor_low + 1e-5
        else:
            eligible = False
        if eligible:
            contacts[obstacle["name"]] = dict(
                initial_bottom_z=float(floor_low),
                until_bottom_z=float(floor_high + 2 * margin + 1e-6),
                initial_center_xy=vertices.mean(0)[:2].tolist(),
            )
    return contacts


def controller_module():
    module = adapted()
    parameters = motion_profile()

    class RackFolder(module.DesktopFolder):
        goal_label = "file_rack"
        motion_parameters = parameters
        planning_velocity = 0.45
        planning_acceleration = 1.5
        lift_offset = parameters.get("pre_column_offset_m", (0, 0, 0.030))
        lift_clearance_steps = parameters.get("lift_clearance_steps", 100)
        pressure_steps = int(parameters.get("pressure_steps", 120))
        adaptive_carry_pressure = not parameters.get("freeze_carry_pressure", False)
        grasp_axis_local = {"metal_clip": (1, 0, 0), "metal_clip_depth": (0, 1, 0)}.get(
            parameters.get("grasp_affordance"), (0, 0, 1)
        )
        carry_pressure_slew_m = parameters.get("transport_feedback_slew_m", 0.0001)

        def __init__(self, env, out):
            super().__init__(env, out)
            self.initial_lift = self.lift_position()
            self.entry_lift = parameters.get("entry_lift_m", self.initial_lift)
            self.placement_lift = parameters.get("placement_lift_m", self.entry_lift)
            if parameters.get("lift_assist_m", 0):
                self.robot.hold["lift_joint_state"] = np.array([self.initial_lift])
            if parameters.get("entry_waist_joint_state") is not None:
                self.robot.hold["waist_joint_state"] = self.waist_position()
                self.previous_waist_velocity = np.zeros(2)

        def run(self):
            if parameters.get("entry_lift_m") is not None:
                distance = abs(self.lift_position() - self.entry_lift)
                if distance > 1e-6:
                    count = max(60, int(np.ceil(1.875 * distance * 30 / 0.05)))
                    yield from self.lift_to(self.entry_lift, count, "rack_column_entry", carry=False)
            if parameters.get("entry_waist_joint_state") is not None:
                target_waist = np.asarray(parameters["entry_waist_joint_state"])
                if np.max(abs(self.waist_position() - target_waist)) > 0.002:
                    yield from self.waist_to(target_waist, 150, "rack_waist_entry")
                else:
                    self.robot.hold["waist_joint_state"] = target_waist.copy()
            yield from super().run()

        def align_before_close(self):
            yield from super().align_before_close()
            if parameters.get("grasp_affordance") in ("metal_clip", "metal_clip_depth"):
                # Descend open pads alongside the existing rigid metal clip.
                # Native contacts and the unchanged payload lift audit decide success.
                if parameters.get("grasp_affordance") == "metal_clip_depth":
                    yield from self.lift_to(
                        self.lift_position() - parameters.get("grasp_engage_depth_m", 0.0143),
                        60,
                        "rack_clip_engage",
                        carry=False,
                    )
                    return
                yield from self.move(
                    self.arm.grasp_point() + [0, 0, -0.0143],
                    self.arm.pose()[1],
                    80,
                    "rack_clip_engage",
                )

        def waist_position(self):
            indices = [self.key.joint_names.index(name) for name in ("torso_Joint", "Yaw_Joint")]
            return demo.as_np(self.key.data.joint_pos[0, indices]).copy()

        def waist_to(self, destination, count, phase):
            start = self.waist_position()
            destination = np.asarray(destination, float)
            indices = [self.key.joint_names.index(name) for name in ("torso_Joint", "Yaw_Joint")]
            limits = demo.as_np(self.key.data.soft_joint_pos_limits[0, indices]).reshape(-1, 2)
            if np.any(destination < limits[:, 0] + 0.025) or np.any(destination > limits[:, 1] - 0.025):
                raise RuntimeError("Waist target exceeds native joint margin")
            if 1.875 * np.abs(destination - start).max() * 30 / count > 0.45:
                raise RuntimeError("Waist command exceeds bounded native staging speed")
            for u in np.arange(1, count + 1) / count:
                smooth = u**3 * (10 + u * (-15 + 6 * u))
                self.robot.hold["waist_joint_state"] = start + (destination - start) * smooth
                target = self.command_joints(self.robot.hold[self.arm.arm_key], self.robot.grip[self.arm.grip_key][0])
                clear, why = self.g.certify_segment(
                    self.joints(),
                    target,
                    self.base(),
                    "left",
                    self.obstacles(),
                    self.allowed,
                )
                if not clear:
                    raise RuntimeError("Waist idle-arm sweep rejected: " + str(why))
                if not self.room.check(self.g.world(target, self.base())[0])["passed"]:
                    raise RuntimeError("Waist whole-robot room sweep rejected")
                yield from self.emit(
                    self.robot.hold[self.arm.arm_key],
                    self.robot.grip[self.arm.grip_key][0],
                    phase,
                    allowed=self.allowed,
                )
            yield from self.hold(15, "rack_waist_settle")

        def move(self, point, rotation, count, phase, carry=False, support=False):
            if parameters.get("direct_column_liftoff", False):
                if phase == "lift_clearance":
                    if parameters.get("supported_clip_peel", False):
                        yield from self.supported_clip_peel()
                        return
                    yield from self.lift_to(parameters["column_raise_height_m"], 260, phase, carry=True)
                    return
                if phase == "lift":
                    return  # Full-object clearance and held-contact gates still run in the inherited expert.
            yield from super().move(point, rotation, count, phase, carry=carry, support=support)

        def supported_clip_peel(self):
            from scripts.g1d.folder_runtime.clip_peel import plan_supported_peel

            plan = plan_supported_peel(self)
            self.plans.append(plan)
            (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
            for command in plan["commands"]:
                self.robot.hold["lift_joint_state"] = np.array([command["height_m"]])
                self.robot.hold["waist_joint_state"] = np.asarray(command["waist"])
                target = self.command_joints(command["motor"], self.robot.grip[self.arm.grip_key][0])
                clear, why = self.g.certify_segment(
                    self.joints(),
                    target,
                    self.base(),
                    "left",
                    self.obstacles(exclude=("folder",)),
                    self.allowed,
                    self.carried(support=True),
                )
                if not clear:
                    raise RuntimeError("Supported clip peel idle-arm sweep rejected: " + str(why))
                if not self.room.check(self.g.world(target, self.base())[0])["passed"]:
                    raise RuntimeError("Supported clip peel whole-robot room sweep rejected")
                yield from self.emit(
                    command["motor"],
                    self.robot.grip[self.arm.grip_key][0],
                    "lift_clearance",
                    carry=True,
                    allowed=self.allowed,
                )

        def lift_position(self):
            indices = [self.key.joint_names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]
            return float(demo.as_np(self.key.data.joint_pos[0, indices]).sum())

        def command_joints(self, target, grip):
            joints = super().command_joints(target, grip)
            if "lift_joint_state" in self.robot.hold:
                height = float(np.asarray(self.robot.hold["lift_joint_state"]).reshape(-1)[0])
                joints.update(LZ_mt_Joint=height / 2, LZ_it_Joint=height / 2)
            if "waist_joint_state" in self.robot.hold:
                joints.update(zip(("torso_Joint", "Yaw_Joint"), self.robot.hold["waist_joint_state"]))
            return joints

        def carried(self, support=False):
            bodies = super().carried(support=support)
            if not getattr(self, "seating_support", False):
                return bodies
            measured = self.t.measure()
            diagnostics = measured["diagnostics"]
            if (
                not diagnostics["inside_slot"]
                or diagnostics["folder_upright_deg"] > 5
                or diagnostics["rack_tilt_deg"] > 5
                or diagnostics["bottom_error_m"] < -0.0005
            ):
                raise RuntimeError("Controlled seating left the registered upright middle-slot support region")
            pose = self.t.pose("folder")
            previous = getattr(self, "seating_previous_xy", pose[:2].copy())
            if np.linalg.norm(pose[:2] - previous) > 0.002:
                raise RuntimeError("Controlled seating lateral step exceeds2mm")
            self.seating_previous_xy = pose[:2].copy()
            obstacles = self.obstacles()
            folder_meshes = {item["name"]: item for item in obstacles if item["label"] == "folder"}
            for body in bodies:
                body["support_contacts"] = rack_floor_contacts(
                    obstacles,
                    self.t.pose("file_rack"),
                    folder_meshes[body["name"]]["vertices"],
                    self.g.margin,
                )
            return bodies

        def seat_on_rack(self):
            initial = self.t.measure()["diagnostics"]["bottom_error_m"]
            minimum_height = self.lift_position() - initial - 0.0001
            supported, contact_latched = 0, False
            for _ in range(120):
                measured = self.t.measure()
                diagnostics, raw = measured["diagnostics"], measured["raw"]
                normal = demo.from_wxyz(raw["rack_pose"][3:]).apply([0, 0, 1])
                contact = float(np.dot(raw["rack_support_impulse"], normal)) > 5e-5
                supported = supported + 1 if (contact and abs(diagnostics["bottom_error_m"]) <= 0.0025) else 0
                if supported >= 3:
                    return
                # Latch first physical contact, including a touched floor between filtered samples.
                # A temporary zero impulse must never resume pushing against a seated payload.
                contact_latched = contact_latched or contact or diagnostics["bottom_error_m"] <= 0
                if contact_latched:
                    # Transfer weight to the floor without pushing the arm downward.
                    opening = min(1.0, self.robot.grip[self.arm.grip_key][0] + 0.001)
                    yield from self.emit(
                        self.robot.hold[self.arm.arm_key],
                        opening,
                        "rack_supported_seat",
                        carry=True,
                        allowed=self.allowed,
                    )
                else:
                    step = 0.000025 if diagnostics["bottom_error_m"] <= 0.0005 else 0.00015
                    height = max(minimum_height, self.lift_position() - step)
                    yield from self.lift_to(height, 1, "rack_supported_seat", carry=True, settle_steps=0)
            raise RuntimeError("Controlled seating failed to establish native rack support within120controls")

        def lift_to(self, height, count, phase, carry, settle_steps=15):
            start = self.lift_position()
            if not 0 <= height <= 0.42 or 1.875 * abs(height - start) * 30 / count > 0.0765:
                raise RuntimeError("Native G1-D column position or speed limit exceeded")
            for progress in np.arange(1, count + 1) / count:
                smooth = progress**3 * (10 + progress * (-15 + 6 * progress))
                value = start + (height - start) * smooth
                self.robot.hold["lift_joint_state"] = np.array([value])
                target = self.command_joints(self.robot.hold[self.arm.arm_key], self.robot.grip[self.arm.grip_key][0])
                obstacles = self.obstacles(exclude=("folder",) if carry else ())
                clear, why = self.g.certify_segment(
                    self.joints(),
                    target,
                    self.base(),
                    "left",
                    obstacles,
                    self.allowed,
                    self.carried(support=phase == "lift_clearance") if carry else (),
                )
                if not clear:
                    raise RuntimeError("Native lift idle-arm sweep rejected: " + str(why))
                if not self.room.check(self.g.world(target, self.base())[0])["passed"]:
                    raise RuntimeError("Native lift whole-robot room sweep rejected")
                yield from self.emit(
                    self.robot.hold[self.arm.arm_key],
                    self.robot.grip[self.arm.grip_key][0],
                    phase,
                    carry=carry,
                    allowed=self.allowed,
                )
            yield from self.hold(settle_steps, "rack_column_settle", carry=carry)

        def emit(self, *args, **kwargs):
            if len(args) >= 3 and args[2] == "recorded_replay":
                kwargs["carry"] = False  # The replay observer certifies the saved payload sweep before dispatch.
            started = time.perf_counter()
            dispatched = returned = None
            try:
                for action in super().emit(*args, **kwargs):
                    dispatched = time.perf_counter()
                    yield action
                    returned = time.perf_counter()
                    if parameters.get("lift_assist_m", 0):
                        height = float(np.asarray(self.robot.hold["lift_joint_state"]).reshape(-1)[0])
                        indices = [self.key.joint_names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]
                        measured = demo.as_np(self.key.data.joint_pos[0, indices])
                        speed = float(demo.as_np(self.key.data.joint_vel[0, indices]).sum())
                        if np.any(measured < -1e-4) or np.any(measured > 0.2101) or abs(speed) > 0.0766:
                            raise RuntimeError(
                                "Native column readback exceeds the source actuator contract: "
                                + str(dict(position_m=measured.tolist(), speed_m_s=speed))
                            )
                        if abs(measured.sum() - height) > 0.002:
                            raise RuntimeError("Native column tracking exceeds 2 mm")
                    if "waist_joint_state" in self.robot.hold:
                        indices = [self.key.joint_names.index(name) for name in ("torso_Joint", "Yaw_Joint")]
                        position = self.waist_position()
                        velocity = demo.as_np(self.key.data.joint_vel[0, indices])
                        limits = demo.as_np(self.key.data.soft_joint_pos_limits[0, indices]).reshape(-1, 2)
                        command = np.asarray(self.robot.hold["waist_joint_state"])
                        if np.any(command < limits[:, 0] + 0.025) or np.any(command > limits[:, 1] - 0.025):
                            raise RuntimeError("Native waist command exceeds source joint margin")
                        if np.max(abs(position - command)) > 0.002:
                            raise RuntimeError("Native waist tracking exceeds 2 mrad")
                        if (
                            abs(velocity).max() > 1.2
                            or abs((velocity - self.previous_waist_velocity) * 30).max() > 4.001
                        ):
                            raise RuntimeError("Native waist rate or acceleration exceeds source limits")
                        self.previous_waist_velocity = velocity.copy()
            finally:
                ended = time.perf_counter()
                row = {
                    "phase": self.phase,
                    "total_wall_s": ended - started,
                    "prepare_wall_s": None if dispatched is None else dispatched - started,
                    "step_and_capture_wall_s": None if returned is None else returned - dispatched,
                    "post_audit_wall_s": None if returned is None else ended - returned,
                }
                if not hasattr(self, "wall_timings"):
                    self.wall_timings = []
                self.wall_timings.append(row)
                if len(self.wall_timings) % 30 == 0:
                    (self.out / "wall_timings.json").write_text(json.dumps(self.wall_timings, indent=2))

        def joint_transfer_to_slot(self, *, align=False):
            from scripts.g1d.unscrew_runtime.tabletop_joint_entry import (
                JointEntryFailure,
                certify_joint_path,
                plan_joint_entry,
            )
            from scripts.g1d.unscrew_runtime.tabletop_planner import PlanningFailure, TabletopPlanner

            if not align and parameters.get("recorded_joint_column_prior"):
                prior = parameters["recorded_joint_column_prior"]
                rows = json.loads((ROOT / prior["path"]).read_text())["controls"]
                if abs(self.lift_position() - rows[0]["height_m"]) > 0.0001:
                    raise RuntimeError("Recorded prior starts at a different column height")
                planner = TabletopPlanner(
                    self.g,
                    self.joints(),
                    self.base(),
                    "right",
                    self.obstacles(exclude=("folder",)),
                    carried=self.carried(),
                    wrist_caps=None,
                    velocity=self.planning_velocity,
                    acceleration=self.planning_acceleration,
                    native_limits=dict(
                        zip(
                            self.key.joint_names,
                            demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist(),
                        )
                    ),
                )
                entry = certify_joint_path(
                    planner,
                    [rows[0]["motor"]],
                    previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                    allowed_pairs=self.allowed,
                )
                entry["phase"] = "rack_shared_prior_entry"
                self.plans.append(entry)
                (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
                for command in entry["motor"]:
                    yield from self.emit(command, self.robot.grip[self.arm.grip_key][0], entry["phase"], carry=True)
                # Retain the verified joint-space timing. Each target receives
                # a fresh full payload, active-arm and idle-arm sweep before dispatch.
                previous_height = float(rows[0]["height_m"])
                for row in rows[1:]:
                    height = float(row["height_m"])
                    if abs(height - previous_height) * 30 > 0.0765:
                        raise RuntimeError("Recorded column prior exceeds native speed")
                    previous_height = height
                    self.robot.hold["lift_joint_state"] = np.array([height])
                    target = self.command_joints(row["motor"], self.robot.grip[self.arm.grip_key][0])
                    clear, why = self.g.certify_segment(
                        self.joints(),
                        target,
                        self.base(),
                        "left",
                        self.obstacles(exclude=("folder",)),
                        self.allowed,
                        self.carried(),
                    )
                    if not clear:
                        raise RuntimeError("Recorded prior idle-arm sweep rejected: " + str(why))
                    if not self.room.check(self.g.world(target, self.base())[0])["passed"]:
                        raise RuntimeError("Recorded prior whole-robot room sweep rejected")
                    yield from self.emit(
                        row["motor"], self.robot.grip[self.arm.grip_key][0], "rack_shared_native_prior", carry=True
                    )

            folder = self.t.pose("folder")
            rack = self.t.pose("file_rack")
            hand_rotation = self.arm.pose()[1]
            folder_rotation = demo.from_wxyz(folder[3:])
            rack_rotation = demo.from_wxyz(rack[3:])
            grip_local = folder_rotation.inv().apply(self.arm.grasp_point() - folder[:3])
            if abs(grip_local[1]) < 0.10:
                raise PlanningFailure("The measured grasp is outside the folder top edge")
            upright = Rotation.from_quat([-0.5, -0.5, 0.5, 0.5] if grip_local[1] < 0 else [0.5, 0.5, 0.5, 0.5])
            desired = rack_rotation * Rotation.from_euler("z", parameters["upright_yaw_deg"], degrees=True) * upright
            target_rotation = desired * folder_rotation.inv() * hand_rotation
            offset = hand_rotation.inv().apply(folder[:3] - self.arm.grasp_point())
            destination = slot_bounds(1).mean(0)
            destination[0] += parameters.get("slot_x_offset_m", 0.01)
            destination[1] += parameters.get("slot_y_offset_m", 0)
            destination[2] = (
                FLOOR - HEIGHT / 2 + np.ptp(self.t.profile["points"][:, 1]) / 2 + parameters["pre_release_clearance_m"]
            )
            destination[2] += self.lift_position() - self.placement_lift
            point = rack[:3] + rack_rotation.apply(destination) - target_rotation.apply(offset)
            if parameters.get("coordinated_slot", False):
                yield from self.coordinated_pose(
                    point,
                    target_rotation,
                    phase="rack_post_turn_alignment" if align else "rack_coordinated_slot",
                    control_count=parameters.get("coordinated_alignment_steps", 100) if align else None,
                )
                return
            planner = TabletopPlanner(
                self.g,
                self.joints(),
                self.base(),
                "right",
                self.obstacles(exclude=("folder",)),
                carried=self.carried(),
                wrist_caps=None,
                velocity=self.planning_velocity,
                acceleration=self.planning_acceleration,
                native_limits=dict(
                    zip(
                        self.key.joint_names, demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist()
                    )
                ),
            )
            seed = np.asarray(parameters["place_endpoint_seed"], float)
            goal, _ = planner.chain.solve(
                seed,
                planner.br.inv().apply(point - planner.bp),
                planner.br.inv() * target_rotation,
                planner.limits[:, 0],
                planner.limits[:, 1],
                restarts=True,
            )
            actual_point, actual_rotation = planner.tcp(goal)
            if (
                np.linalg.norm(actual_point - point) > 0.002
                or np.degrees((actual_rotation * target_rotation.inv()).magnitude()) > 2
            ):
                raise PlanningFailure("The measured top-edge grasp cannot reach the middle-slot endpoint")
            guides = [] if align else parameters.get("transport_joint_waypoints", [])
            if guides:
                try:
                    plan = certify_joint_path(
                        planner,
                        [*guides, goal],
                        previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                        allowed_pairs=self.allowed,
                    )
                    plan["search"] = dict(method="joint_guides_recertified_from_native_grasp")
                except JointEntryFailure as rejection:
                    plan = plan_joint_entry(
                        planner,
                        goal,
                        previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                        allow_rrt=True,
                        allowed_pairs=self.allowed,
                        seed=int(parameters.get("joint_search_seed", 20261117)),
                        search_singularity=True,
                    )
                    plan["search"]["transport_guide_rejection"] = str(rejection)
            else:
                plan = plan_joint_entry(
                    planner,
                    goal,
                    previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                    allow_rrt=True,
                    allowed_pairs=self.allowed,
                    seed=int(parameters.get("joint_search_seed", 20261117)),
                    search_singularity=True,
                )
            closed = self.command_joints(goal, self.robot.grip[self.arm.grip_key][0])
            opened = self.command_joints(goal, 1.0)
            clear, why = self.g.certify_segment(
                closed, opened, self.base(), "right", self.obstacles(exclude=("folder",)), self.allowed
            )
            if not clear:
                raise PlanningFailure("Middle-slot opening sweep rejected: " + str(why))
            plan["phase"] = "rack_post_turn_alignment" if align else "rack_middle_slot_joint_transport"
            self.plans.append(plan)
            (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
            for command in plan["motor"]:
                yield from self.emit(command, self.robot.grip[self.arm.grip_key][0], plan["phase"], carry=True)

        def coordinated_pose(self, point, rotation, *, phase="rack_coordinated_slot", control_count=None, carry=True):
            from scipy.optimize import least_squares
            from scipy.spatial.transform import Slerp

            from scripts.g1d.unscrew_runtime.kinematics import Chain
            from scripts.g1d.unscrew_runtime.tabletop_planner import PlanningFailure, TabletopPlanner

            native_limits = dict(
                zip(self.key.joint_names, demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist())
            )
            planner = TabletopPlanner(
                self.g,
                self.joints(),
                self.base(),
                "right",
                self.obstacles(exclude=("folder",) if carry else ()),
                carried=self.carried() if carry else (),
                wrist_caps=None,
                native_limits=native_limits,
            )
            waist_limits = np.asarray([native_limits[name] for name in ("torso_Joint", "Yaw_Joint")])
            lower = np.r_[planner.limits[:, 0], np.maximum(waist_limits[:, 0] + 0.025, [-0.6, 0.0])]
            upper = np.r_[planner.limits[:, 1], np.minimum(waist_limits[:, 1] - 0.025, [0.6, 0.7])]
            previous = np.r_[self.robot.hold[self.arm.arm_key], self.robot.hold["waist_joint_state"]]
            velocity = np.r_[self.guard.prev_velocity[self.arm.arm_key], [0.0, 0.0]]
            maximum_velocity = np.r_[np.full(7, 0.45), 0.12, 0.12]
            maximum_acceleration = np.r_[np.full(7, 1.5), 0.3, 0.3]
            body_chain = Chain(
                self.g.urdf, "AGV_link", "torso_link", ["LZ_mt_Joint", "LZ_it_Joint", "Yaw_Joint", "torso_Joint"]
            )
            base = np.asarray(self.base())
            base_rotation = demo.from_wxyz(base[3:])
            height = float(self.robot.hold["lift_joint_state"][0])
            start_point, start_rotation = planner.tcp(previous[:7])
            interpolate = Slerp([0, 1], Rotation.from_quat([start_rotation.as_quat(), rotation.as_quat()]))
            commands = []
            wrist_hint = parameters.get("coordinated_wrist_pitch_hint_rad")
            wrist_weight = 0.01 if wrist_hint is not None else 0.0
            wrist_hint = 0.0 if wrist_hint is None else wrist_hint
            if control_count is None:
                control_count = int(parameters.get("coordinated_slot_steps", 300))
            yaw_floor = parameters.get("coordinated_wrist_yaw_floor_rad", lower[6])
            starting_yaw_floor = min(previous[6], yaw_floor)
            for control in range(1, control_count + 1):
                u = control / control_count
                smooth = u**3 * (10 + u * (-15 + 6 * u))
                wanted_point = start_point + smooth * (point - start_point)
                wanted_rotation = interpolate(smooth)
                positive_stop = -maximum_acceleration / 30 + np.sqrt(
                    (maximum_acceleration / 30) ** 2 + 2 * maximum_acceleration * np.maximum(0, upper - previous)
                )
                negative_stop = -maximum_acceleration / 30 + np.sqrt(
                    (maximum_acceleration / 30) ** 2 + 2 * maximum_acceleration * np.maximum(0, previous - lower)
                )
                speed_limit = maximum_velocity
                if phase in ("rack_post_turn_alignment", "rack_grip_disengage"):
                    # Leave a bounded stopping velocity before the fixed-arm column leg.
                    # The half-acceleration envelope keeps feasible braking intervals.
                    remaining = control_count - control
                    speed_limit = np.minimum(maximum_velocity, 0.5 * maximum_acceleration * (remaining + 2) / 30)
                lo = np.maximum(
                    lower,
                    np.maximum(
                        previous - np.minimum(speed_limit, negative_stop) / 30,
                        previous + velocity / 30 - maximum_acceleration / 900,
                    ),
                )
                hi = np.minimum(
                    upper,
                    np.minimum(
                        previous + np.minimum(speed_limit, positive_stop) / 30,
                        previous + velocity / 30 + maximum_acceleration / 900,
                    ),
                )
                yaw_progress = min(control / 60, 1.0)
                yaw_smooth = yaw_progress**3 * (10 + yaw_progress * (-15 + 6 * yaw_progress))
                lo[6] = max(lo[6], starting_yaw_floor + yaw_smooth * (yaw_floor - starting_yaw_floor))
                if np.any(hi - lo < 1e-10):
                    raise PlanningFailure("Coordinated native slot motion exhausted its rate interval")

                def residual(values):
                    body = body_chain.fk([height / 2, height / 2, values[8], values[7]])
                    body_point = base[:3] + base_rotation.apply(body[:3, 3])
                    body_rotation = base_rotation * Rotation.from_matrix(body[:3, :3])
                    arm = planner.chain.fk(values[:7])
                    actual_point = body_point + body_rotation.apply(arm[:3, 3] + arm[:3, :3] @ [0.12, 0, 0])
                    actual_rotation = body_rotation * Rotation.from_matrix(arm[:3, :3])
                    return np.r_[
                        actual_point - wanted_point,
                        0.15 * (actual_rotation * wanted_rotation.inv()).as_rotvec(),
                        1e-5 * (values[:7] - previous[:7]),
                        0.0005 * values[7],
                        0.0005 * (values[8] - 0.25 * smooth),
                        wrist_weight * (values[5] - wrist_hint),
                        10 * max(0, 0.004 - planner.sigma_min(values[:7])),
                    ]

                fit = least_squares(
                    residual,
                    np.clip(previous, lo + 1e-10, hi - 1e-10),
                    bounds=(lo, hi),
                    max_nfev=100,
                    ftol=1e-11,
                    xtol=1e-11,
                    gtol=1e-11,
                )
                error = residual(fit.x)
                if np.linalg.norm(error[:3]) > 0.002 or np.linalg.norm(error[3:6]) / 0.15 > np.deg2rad(2):
                    raise PlanningFailure("Coordinated native slot target is unreachable")
                if planner.sigma_min(fit.x[:7]) < 0.0015:
                    raise PlanningFailure("Coordinated native slot motion approaches an arm singularity")
                commands.append(dict(motor=fit.x[:7].tolist(), waist=fit.x[7:].tolist()))
                velocity, previous = (fit.x - previous) * 30, fit.x.copy()
            plan = dict(
                phase=phase,
                commands=commands,
                geometry_certified=False,
                native_segment_certification_required=True,
            )
            self.plans.append(plan)
            (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
            for command in commands:
                self.robot.hold["waist_joint_state"] = np.asarray(command["waist"])
                target = self.command_joints(command["motor"], self.robot.grip[self.arm.grip_key][0])
                clear, why = self.g.certify_segment(
                    self.joints(),
                    target,
                    self.base(),
                    "left",
                    self.obstacles(exclude=("folder",) if carry else ()),
                    self.allowed,
                    self.carried() if carry else (),
                )
                if not clear:
                    raise RuntimeError("Coordinated slot idle-arm sweep rejected: " + str(why))
                if not self.room.check(self.g.world(target, self.base())[0])["passed"]:
                    raise RuntimeError("Coordinated slot whole-robot room sweep rejected")
                yield from self.emit(
                    command["motor"],
                    self.robot.grip[self.arm.grip_key][0],
                    plan["phase"],
                    carry=carry,
                    allowed=self.allowed,
                )

        def transfer_to_goal(self):
            if parameters.get("transport_strategy") == "joint":
                assist = parameters.get("lift_assist_m", 0)
                if assist:
                    transit_height = parameters.get("column_raise_height_m", self.placement_lift + assist)
                    yield from self.lift_to(
                        transit_height,
                        parameters.get(
                            "column_raise_steps",
                            int(np.ceil(1.875 * abs(transit_height - self.lift_position()) * 30 / 0.05)),
                        ),
                        "rack_column_raise",
                        carry=True,
                    )
                transport_preload = parameters.get("transport_preload_m")
                if transport_preload is not None:
                    start = self.robot.grip[self.arm.grip_key][0]
                    robot = self.arm.robot
                    fingers = demo.as_np(self.key.data.joint_pos[0, list(robot.gripper_joint_indices)])
                    closing = preload_opening(
                        fingers,
                        start,
                        robot.gripper_scale,
                        robot.gripper_move["sign"],
                        robot.gripper_move["mimic"],
                        preload=transport_preload,
                    )
                    self.preload = float(transport_preload)
                    for u in np.linspace(0, 1, parameters.get("transport_pressure_steps", 120)):
                        smooth = u**3 * (10 + u * (-15 + 6 * u))
                        yield from self.emit(
                            self.robot.hold[self.arm.arm_key],
                            float(start + (closing - start) * smooth),
                            "rack_transport_pressure",
                            allowed=self.allowed,
                            carry=True,
                        )
                    yield from self.hold(30, "rack_transport_pressure_settle", carry=True)
                feedback_preload = parameters.get("transport_feedback_preload_m")
                if feedback_preload is not None:
                    # Keep the proven low-force liftoff; refresh pressure from
                    # real finger positions only for the subsequent turn. The
                    # inherited slew and full geometry rejection remain active.
                    self.preload = float(feedback_preload)
                    self.adaptive_carry_pressure = True
                    settle = parameters.get("transport_feedback_settle_steps", 0)
                    if settle:
                        yield from self.hold(settle, "rack_feedback_pressure_settle", carry=True)
                    if parameters.get("transport_feedback_freeze_after_settle", False):
                        # Preserve the established target while moving; do not
                        # chase contact-driven finger jitter through the turn.
                        self.adaptive_carry_pressure = False
                if parameters.get("direct_column_liftoff", False):
                    yield from self.coordinated_pose(
                        self.arm.grasp_point() + [0, 0, parameters["turn_raise_m"]],
                        self.arm.pose()[1],
                        phase="rack_pre_turn_clearance",
                        control_count=parameters.get("coordinated_pre_raise_steps", 300),
                    )
                yield from self.joint_transfer_to_slot()
                if parameters.get("post_turn_alignment", False):
                    yield from self.joint_transfer_to_slot(align=True)
                if assist:
                    release_height = self.placement_lift + parameters.get("release_column_clearance_m", 0)
                    yield from self.lift_to(
                        release_height,
                        parameters.get(
                            "column_lower_steps",
                            int(np.ceil(1.875 * abs(self.lift_position() - release_height) * 30 / 0.05)),
                        ),
                        "lower_to_home",
                        carry=True,
                    )
                yield from self.release_from_slot()
                return
            folder = self.t.pose("folder")
            folder_rotation = demo.from_wxyz(folder[3:])
            hand_rotation = self.arm.pose()[1]
            grip_local = folder_rotation.inv().apply(self.arm.grasp_point() - folder[:3])
            if abs(grip_local[1]) < 0.10:
                raise RuntimeError("Rack insertion requires a long-edge grasp near the future top")
            rack = self.t.pose("file_rack")
            rack_rotation = demo.from_wxyz(rack[3:])
            # Turn the grasped edge upward. A front-edge grasp has negative local Y.
            upright = Rotation.from_quat([-0.5, -0.5, 0.5, 0.5] if grip_local[1] < 0 else [0.5, 0.5, 0.5, 0.5])
            upright = Rotation.from_euler("z", parameters["upright_yaw_deg"], degrees=True) * upright
            desired = rack_rotation * upright
            target_hand = desired * folder_rotation.inv() * hand_rotation
            offset = hand_rotation.inv().apply(folder[:3] - self.arm.grasp_point())
            bounds = slot_bounds(1)
            centre = bounds.mean(0)
            half_height = float(np.ptp(self.t.profile["points"][:, 1]) / 2)
            half_depth = float(np.ptp(self.t.profile["points"][:, 0]) / 2)
            entry = centre.copy()
            entry[1] = bounds[0, 1] - half_depth - 0.025
            entry[2] = FRONT_HEIGHT + parameters["front_lip_clearance_m"] + half_height - HEIGHT / 2
            # Clear the tabletop before rotating a 320 mm folder upright.
            yield from self.move(
                self.arm.grasp_point() + [0, 0, parameters["turn_raise_m"]],
                hand_rotation,
                180,
                "rack_rotation_clearance",
                carry=True,
            )
            high = self.t.pose("folder")[:3].copy()
            high[0] = rack[0] - parameters["turn_outboard_inset_m"]
            high[2] = max(high[2], self.t.table + FRONT_HEIGHT + parameters["front_lip_clearance_m"] + half_height)
            yield from self.move(
                high - target_hand.apply(offset), target_hand, 180, "rack_turn_grasped_edge_up", carry=True
            )
            yield from self.move(
                rack[:3] + rack_rotation.apply(entry) - target_hand.apply(offset),
                target_hand,
                210,
                "rack_front_upper_entry",
                carry=True,
            )
            entry[1] = centre[1]
            yield from self.move(
                rack[:3] + rack_rotation.apply(entry) - target_hand.apply(offset),
                target_hand,
                180,
                "rack_middle_slot_transfer",
                carry=True,
            )
            destination = centre.copy()
            destination[2] = FLOOR - HEIGHT / 2 + half_height + parameters["pre_release_clearance_m"]
            yield from self.move(
                rack[:3] + rack_rotation.apply(destination) - target_hand.apply(offset),
                target_hand,
                180,
                "lower_to_home",
                carry=True,
            )
            yield from self.release_from_slot()

        def release_from_slot(self):
            rack_rotation = demo.from_wxyz(self.t.pose("file_rack")[3:])
            target_hand = self.arm.pose()[1]
            if parameters.get("supported_slot_release", False):
                self.seating_support = True
                self.seating_previous_xy = self.t.pose("folder")[:2].copy()
                try:
                    yield from self.seat_on_rack()
                finally:
                    self.seating_support = False
            else:
                yield from self.hold(15, "rack_pre_release_dwell", carry=True)
            start = self.robot.grip[self.arm.grip_key][0]
            for u in np.linspace(0, 1, 30):
                smooth = u**3 * (10 + u * (-15 + 6 * u))
                yield from self.emit(
                    self.robot.hold[self.arm.arm_key],
                    float(start + (1 - start) * smooth),
                    "rack_release",
                    allowed=self.allowed,
                )
            if parameters.get("release_retreat_tool_m", 0):
                # Leave the clip along the open fingers before moving across its lip.
                yield from self.coordinated_pose(
                    self.arm.grasp_point() - target_hand.apply([parameters["release_retreat_tool_m"], 0, 0]),
                    target_hand,
                    phase="rack_grip_disengage",
                    control_count=parameters.get("release_retreat_steps", 120),
                    carry=False,
                )
            elif parameters.get("lift_assist_m", 0):
                height = self.placement_lift + parameters.get("withdraw_offset_m", [0, 0, 0.08])[2]
                count = max(90, int(np.ceil(1.875 * abs(height - self.lift_position()) * 30 / 0.05)))
                yield from self.lift_to(height, count, "rack_column_withdraw", carry=False)
            else:
                yield from self.move(
                    self.arm.grasp_point() + rack_rotation.apply(parameters.get("withdraw_offset_m", [0, -0.09, 0.10])),
                    target_hand,
                    180,
                    "rack_hand_withdraw",
                )
            yield from self.hold(120, "rack_final_stability")

    module.DesktopFolder = RackFolder
    return module


class Episode(FolderEpisode):
    task = TASK
    goal_label = "file_rack"

    def summary(self):
        result = super().summary()
        parameters = self.controller.motion_parameters
        channels = ["lift_joint_state"] if parameters.get("lift_assist_m", 0) else []
        if parameters.get("entry_waist_joint_state") is not None:
            channels.append("waist_joint_state")
        result.update(rack_motion_profile=parameters, auxiliary_action_channels=channels)
        if parameters.get("supported_slot_release", False):
            result["supported_release_controls"] = [
                frame["step"]
                for frame in self.controller.frames
                if frame["phase"] in ("rack_supported_seat", "rack_supported_release_dwell")
            ]
        if channels:
            result["action_semantics"] += ", with native G1-D column targets in meters recorded separately"
        if "waist_joint_state" in channels:
            result["action_semantics"] += ", and native waist [yaw, pitch] targets in radians"
        return result

    def controller_module(self):
        return controller_module()


class ReplayEpisode(FolderReplayEpisode, Episode):
    def before_action(self, action):
        if self.controller.motion_parameters.get("supported_slot_release", False):
            if not hasattr(self, "support_controls"):
                replay = json.loads(os.environ["ROBODOJO_REPLAY"])
                source = Path(next(iter(replay["episodes"].values()))).with_suffix(".json")
                quality = json.loads(source.read_text())
                self.support_controls = set(quality["supported_release_controls"])
            self.controller.seating_support = len(self.controller.frames) in self.support_controls
        if "waist_joint_state" in action:
            waist = np.asarray(action["waist_joint_state"], float)
            if waist.shape != (2,) or not np.isfinite(waist).all():
                raise RuntimeError("Invalid saved native waist command")
            self.controller.robot.hold["waist_joint_state"] = waist.copy()
        if "lift_joint_state" in action:
            controller = self.controller
            height = np.asarray(action["lift_joint_state"], float)
            if height.shape != (1,) or not np.isfinite(height).all() or not 0 <= height[0] <= 0.42:
                raise RuntimeError("Invalid saved native column command")
            controller.robot.hold["lift_joint_state"] = height.copy()
            held = bool(controller.t.measure()["folder"]["held"])
            target = controller.command_joints(
                action[controller.arm.arm_key], float(action[controller.arm.grip_key][0])
            )
            clear, why = controller.g.certify_segment(
                controller.joints(),
                target,
                controller.base(),
                "left",
                controller.obstacles(exclude=("folder",) if held else ()),
                controller.allowed,
                controller.carried(support=True) if held else (),
            )
            if not clear:
                raise RuntimeError("Saved column idle-arm sweep rejected: " + str(why))
            if not controller.room.check(controller.g.world(target, controller.base())[0])["passed"]:
                raise RuntimeError("Saved column whole-robot room sweep rejected")
        super().before_action(action)
