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
    pickup = np.asarray(profile.get("pickup_offset_m", [0, 0, 0.030]), float)
    if pickup.shape != (3,) or not np.isfinite(pickup).all() or np.max(np.abs(pickup)) > 0.06:
        raise ValueError("Rack pickup offset must be a finite bounded three-dimensional displacement")
    if not 0 <= pickup[2] <= 0.06:
        raise ValueError("Rack pickup must preserve a nonnegative lift")
    entry = profile.get("entry_lift_m")
    if entry is not None:
        if not np.isfinite(entry) or not 0 <= entry <= 0.42 - profile.get("lift_assist_m", 0):
            raise ValueError("Entry column height exceeds the native total range")
        if not profile.get("lift_assist_m", 0):
            raise ValueError("Entry staging requires the native column-assisted expert")
    transit = profile.get("column_raise_height_m")
    if transit is not None and (not np.isfinite(transit) or not profile.get("placement_lift_m", 0) <= transit <= 0.42):
        raise ValueError("Transit column height must fit the registered stroke")
    for key in ("lift_clearance_steps", "column_raise_steps", "column_lower_steps", "controller_step_budget"):
        if key in profile and (type(profile[key]) is not int or not 0 < profile[key] <= 2910):
            raise ValueError("Rack control count exceeds the native episode budget: " + key)
    vertical = profile.get("grasp_vertical_offset_m", 0)
    if not np.isfinite(vertical) or abs(vertical) > 0.015:
        raise ValueError("Vertical grasp adjustment exceeds 15 mm")
    release_descent = profile.get("release_descent_m", 0)
    if not np.isfinite(release_descent) or not 0 <= release_descent <= min(0.02, profile.get("placement_lift_m", 0)):
        raise ValueError("Final seating descent must fit the placement column height")
    entry_guides = np.asarray(profile.get("entry_joint_waypoints", []), float)
    if entry_guides.size and (
        entry_guides.ndim != 2 or entry_guides.shape[1] != 7 or not np.isfinite(entry_guides).all()
    ):
        raise ValueError("Entry guides must be finite seven-joint waypoints")
    entry_seed = np.asarray(profile.get("grasp_endpoint_seed", [0.0] * 7), float)
    if entry_seed.shape != (7,) or not np.isfinite(entry_seed).all():
        raise ValueError("Invalid rack grasp endpoint seed")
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
        if abs(profile.get("slot_x_offset_m", 0.01)) > 0.03:
            raise ValueError("Middle-slot endpoint offset exceeds its bounded search")
        guides = np.asarray(profile.get("transport_joint_waypoints", []), float)
        if guides.size and (guides.ndim != 2 or guides.shape[1] != 7 or not np.isfinite(guides).all()):
            raise ValueError("Joint transport guides must be finite seven-joint waypoints")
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
        from scripts.g1d.unscrew_runtime.robot import registered_urdf

        robot = self.robot.arms[0].robot
        path = registered_urdf(robot)
        contract = None
        prefix = "right_dex1_"
        if robot.asset_name == "g1d_aurora_lite_ws":
            from env.robot_manager.aurora_contract import planning_collision_contract

            contract = planning_collision_contract(path)
            prefix = "right_aurora_"
        self.rack_geometry = RobotGeometry(path, margin=0, physics_contract=contract)
        grouped = {}
        for name, _, points, _ in self.rack_geometry.colliders:
            if name.startswith(prefix):
                grouped.setdefault(name, []).append(points)
        if not grouped:
            raise RuntimeError("Registered rack hand collision geometry missing")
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
        raw.update(
            lift_position_m=lift_position,
            lift_velocity_m_s=lift_velocity,
            rack_pose=self.pose("file_rack").tolist(),
            rack_asset=self.binding,
            rack_support_impulse=support.tolist(),
            rack_contact_error=error,
            hand_bounds_world=bounds.tolist(),
        )
        return dict(raw=raw, **reconstruct(raw, self.profile))


def controller_module():
    module = adapted()
    parameters = motion_profile()

    class RackFolder(module.DesktopFolder):
        goal_label = "file_rack"
        motion_parameters = parameters
        planning_velocity = 0.45
        planning_acceleration = 1.5
        lift_offset = tuple(parameters.get("pickup_offset_m", (0, 0, 0.030)))
        lift_clearance_steps = parameters.get("lift_clearance_steps", 100)
        control_step_budget = parameters.get("controller_step_budget", 2700)
        pressure_steps = int(parameters.get("pressure_steps", 120))
        adaptive_carry_pressure = not parameters.get("freeze_carry_pressure", False)

        def __init__(self, env, out):
            super().__init__(env, out)
            self.initial_lift = self.lift_position()
            self.entry_lift = parameters.get("entry_lift_m", self.initial_lift)
            self.placement_lift = parameters.get("placement_lift_m", self.entry_lift)
            if parameters.get("lift_assist_m", 0):
                self.robot.hold["lift_joint_state"] = np.array([self.initial_lift])

        def run(self):
            if parameters.get("entry_lift_m") is not None:
                distance = abs(self.lift_position() - self.entry_lift)
                if distance > 1e-6:
                    count = max(60, int(np.ceil(1.875 * distance * 30 / 0.05)))
                    yield from self.lift_to(self.entry_lift, count, "rack_column_entry", carry=False)
            yield from super().run()

        def lift_position(self):
            indices = [self.key.joint_names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]
            return float(demo.as_np(self.key.data.joint_pos[0, indices]).sum())

        def command_joints(self, target, grip):
            joints = super().command_joints(target, grip)
            if "lift_joint_state" in self.robot.hold:
                height = float(np.asarray(self.robot.hold["lift_joint_state"]).reshape(-1)[0])
                joints.update(LZ_mt_Joint=height / 2, LZ_it_Joint=height / 2)
            return joints

        def lift_to(self, height, count, phase, carry):
            from scripts.g1d.xense_gripper.timing import controls

            start = self.lift_position()
            # The loaded native column develops more than 2 mm of lag near
            # its velocity ceiling. Preserve the tracking gate with headroom.
            command_velocity = 0.060
            count = max(
                controls(count, self.arm.robot), int(np.ceil(1.875 * abs(height - start) * 30 / command_velocity))
            )
            if not 0 <= height <= 0.42 or 1.875 * abs(height - start) * 30 / count > command_velocity:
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
                    self.carried() if carry else (),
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
            yield from self.hold(15, "rack_column_settle", carry=carry)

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

        def joint_transfer_to_slot(self):
            from scripts.g1d.unscrew_runtime.tabletop_joint_entry import (
                JointEntryFailure,
                certify_joint_path,
                plan_joint_entry,
            )
            from scripts.g1d.unscrew_runtime.tabletop_planner import PlanningFailure, TabletopPlanner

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
            destination[2] = (
                FLOOR - HEIGHT / 2 + np.ptp(self.t.profile["points"][:, 1]) / 2 + parameters["pre_release_clearance_m"]
            )
            destination[2] += self.lift_position() - self.placement_lift
            point = rack[:3] + rack_rotation.apply(destination) - target_rotation.apply(offset)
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
            # These are bounded joint-position commands. They do not invert a
            # Cartesian velocity Jacobian while carrying the folder. Keep sigma
            # as telemetry and retain every geometry, rate and native state gate.
            guides = parameters.get("transport_joint_waypoints", [])
            if guides:
                try:
                    plan = certify_joint_path(
                        planner,
                        [*guides, goal],
                        previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                        allowed_pairs=self.allowed,
                        require_nonsingular=False,
                    )
                    plan["search"] = dict(method="joint_guides_recertified_from_native_grasp")
                except JointEntryFailure as guide_error:
                    plan = plan_joint_entry(
                        planner,
                        goal,
                        previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                        allow_rrt=True,
                        allowed_pairs=self.allowed,
                        seed=int(parameters.get("joint_search_seed", 20261117)),
                        require_nonsingular=False,
                    )
                    plan["search"]["prior_rejection"] = str(guide_error)
            else:
                plan = plan_joint_entry(
                    planner,
                    goal,
                    previous_velocity=self.guard.prev_velocity[self.arm.arm_key],
                    allow_rrt=True,
                    allowed_pairs=self.allowed,
                    seed=int(parameters.get("joint_search_seed", 20261117)),
                    require_nonsingular=False,
                )
            closed = self.command_joints(goal, self.robot.grip[self.arm.grip_key][0])
            opened = self.command_joints(goal, 1.0)
            clear, why = self.g.certify_segment(
                closed, opened, self.base(), "right", self.obstacles(exclude=("folder",)), self.allowed
            )
            if not clear:
                raise PlanningFailure("Middle-slot opening sweep rejected: " + str(why))
            plan["phase"] = "rack_middle_slot_joint_transport"
            self.plans.append(plan)
            (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
            for command in plan["motor"]:
                yield from self.emit(command, self.robot.grip[self.arm.grip_key][0], plan["phase"], carry=True)

        def transfer_to_goal(self):
            if parameters.get("transport_strategy") == "joint":
                assist = parameters.get("lift_assist_m", 0)
                if assist:
                    transit = parameters.get("column_raise_height_m", self.placement_lift + assist)
                    yield from self.lift_to(
                        transit,
                        parameters.get(
                            "column_raise_steps", int(np.ceil(1.875 * abs(transit - self.lift_position()) * 30 / 0.05))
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
                yield from self.joint_transfer_to_slot()
                if assist:
                    yield from self.lift_to(
                        self.placement_lift,
                        parameters.get(
                            "column_lower_steps",
                            int(np.ceil(1.875 * abs(self.lift_position() - self.placement_lift) * 30 / 0.05)),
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
            descent = parameters.get("release_descent_m", 0)
            if descent:
                yield from self.lift_to(self.placement_lift - descent, 60, "rack_final_seating", carry=True)
            yield from self.hold(60 if descent else 15, "rack_pre_release_dwell", carry=True)
            start = self.robot.grip[self.arm.grip_key][0]
            from scripts.g1d.xense_gripper.timing import controls

            low, high = self.arm.robot.gripper_scale
            count = max(controls(30, self.arm.robot), int(np.ceil(1.875 * (1 - start) * (high - low) * 30 / 0.064)))
            for u in np.linspace(0, 1, count):
                smooth = u**3 * (10 + u * (-15 + 6 * u))
                yield from self.emit(
                    self.robot.hold[self.arm.arm_key],
                    float(start + (1 - start) * smooth),
                    "rack_release",
                    allowed=self.allowed,
                )
            if parameters.get("lift_assist_m", 0):
                yield from self.lift_to(self.placement_lift + 0.08, 90, "rack_column_withdraw", carry=False)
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
        result.update(rack_motion_profile=parameters, auxiliary_action_channels=channels)
        if channels:
            result["action_semantics"] += ", with native G1-D column targets in meters recorded separately"
        return result

    def controller_module(self):
        return controller_module()


class ReplayEpisode(FolderReplayEpisode, Episode):
    def before_action(self, action):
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
