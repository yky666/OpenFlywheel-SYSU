"""Wuji2.2 phone grasp, lift, place and release under the original native judge."""

from collections import deque
import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.contact_control import (
    BalancedContactClosure,
    ClosureTrajectory,
    ContactClosure,
    measured_object_grasp_pose,
)
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.joint_segments import JointSegments
from scripts.dexhands.bench.prop_probe import BimanualScrewProbe, PropProbe
from scripts.g1d.dexterous_prop_adapter import wrist_target


def phone_lift_rotation(case, fallback):
    target = case.get("phone_lift_hand_orientation_xyzw")
    if target is None:
        return fallback
    quaternion = np.asarray(target, float)
    if quaternion.shape != (4,) or not np.isfinite(quaternion).all() or abs(np.linalg.norm(quaternion) - 1) > 1e-5:
        raise ValueError("Finite unit phone lift orientation required")
    return Rotation.from_quat(quaternion)


def pivot_pose(tcp, hand_rotation, anchor, axis, angle_deg):
    axis = np.asarray(axis, float)
    if axis.shape != (3,) or not np.isfinite(axis).all() or np.linalg.norm(axis) < 1e-8:
        raise ValueError("Finite measured pinch axis required")
    turn = Rotation.from_rotvec(axis / np.linalg.norm(axis) * np.radians(angle_deg))
    return np.asarray(anchor) + turn.apply(np.asarray(tcp) - anchor), turn * hand_rotation


def pinch_tcp_target(opened, frame, material_point, closing_axis, tangent):
    _, rotation = wrist_target(frame, material_point, closing_axis, tangent, [0, 0, -1])
    delta = np.asarray(opened["pinch_midpoint_hand_frame_m"]) - frame["pinch_midpoint_hand_frame_m"]
    return np.asarray(material_point) + rotation.apply(delta), rotation


def upright_release_target(box_centre, box_top, points, rotation, clearance, tip_direction=None, tip_offset=None):
    centre = np.asarray(box_centre, float).copy()
    if tip_direction is not None:
        direction = np.asarray(tip_direction, float)
        if (
            direction.shape != (3,)
            or not np.isfinite(direction).all()
            or abs(direction[2]) > 1e-8
            or np.linalg.norm(direction[:2]) < 1e-8
        ):
            raise ValueError("Finite horizontal tipping direction required")
        # Place the lower end near the receiving floor edge so the expected
        # half-length displacement on tipping finishes near the box centre.
        offset = float(np.ptp(points[:, 1])) / 2 - 0.003 if tip_offset is None else float(tip_offset)
        if not np.isfinite(offset) or not 0 <= offset <= float(np.ptp(points[:, 1])) / 2:
            raise ValueError("Tipping offset must stay within half the phone length")
        centre[:2] -= direction[:2] / np.linalg.norm(direction[:2]) * offset
    centre[2] = box_top + clearance - rotation.apply(points)[:, 2].min()
    return centre


def release_lean_rotation(rotation, direction, degrees):
    """Lean a held upright phone toward the intended gravity-assisted landing."""
    angle = float(degrees)
    if not np.isfinite(angle) or not 0 <= angle <= 30:
        raise ValueError("Phone release lean must be finite and within 30 degrees")
    if angle == 0:
        return rotation
    direction = np.asarray(direction, float)
    if direction.shape != (3,) or not np.isfinite(direction).all() or abs(direction[2]) > 1e-8:
        raise ValueError("Horizontal finite phone tipping direction required")
    length = np.linalg.norm(direction)
    if length < 1e-8:
        raise ValueError("Nonzero phone tipping direction required")
    axis = np.cross([0, 0, 1], direction / length)
    return Rotation.from_rotvec(axis * np.radians(angle)) * rotation


class PhoneTask(JointSegments, PropProbe):
    prop_label = "phone"
    expected_task = "g1d_put_phone_into_the_box"
    support_label = "folder_home"

    def __init__(self, env):
        super().__init__(env)
        # Phone pickup need not remain upright; the unchanged native judge
        # requires the final phone to lie correctly inside the box.
        self.grasp_digits = tuple(self.case.get("grasp_contact_groups", {}).get("target", ["thumb", "index"]))
        self.gate = GraspGate(
            max_upright_deg=None,
            required_digits=self.case.get("required_grasp_digits", self.case.get("grasp_contact_groups")),
            allowed_digits=self.case.get("grasp_contact_groups"),
            held_contact_field="contact_fingers" if self.case.get("allow_finger_load_transfer", False) else "fingers",
            allow_finger_load_transfer=self.case.get("allow_finger_load_transfer", False),
        )
        if self.model != "g1d_wuji_hand2_2" or env.task_name != self.expected_task:
            raise ValueError("Only the original phone task with Wuji2.2 is admitted")
        self.command_velocity_limit = float(self.case.get("prop_arm_velocity_limit", 0.4))
        self.command_acceleration_limit = float(self.case.get("prop_arm_acceleration_limit", 0.6))
        self.prop_motion_time_scale = float(self.case.get("prop_motion_time_scale", 1.0))
        if (
            not np.isfinite(
                [self.command_velocity_limit, self.command_acceleration_limit, self.prop_motion_time_scale]
            ).all()
            or not 0 < self.command_velocity_limit <= 1.2
            or not 0 < self.command_acceleration_limit <= 4
            or not 0 < self.prop_motion_time_scale <= 1
        ):
            raise ValueError("Prop timing must fit native 1.2rad/s and4rad/s2 bounds")
        self.released = self.verified_lift = False
        self.pinch_plan = self.case.get("pinch_plan", {})
        if "goal" in self.pinch_plan:
            self.planners[self.active_arm.arm_key].preferred_seeds = [np.asarray(self.pinch_plan["goal"])]
        for arm in self.arms:
            self.hand[arm.grip_key] = base.demo.as_np(
                arm.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)]
            ).copy()
        # Unused digits stay at their measured reset posture. The previous
        # generic tucked posture produced a native ring/pinky self-collision.
        if self.case.get("preserve_unused_reset", True):
            from scripts.dexhands.bench.contact_control import digit_indices

            unused = [
                index
                for digit, indices in digit_indices(self.active_arm.robot.gripper_joints_name).items()
                if digit not in self.grasp_digits
                for index in indices
            ]
            self.open_hand[unused] = self.hand[self.active_arm.grip_key][unused]
            self.closed_hand[unused] = self.hand[self.active_arm.grip_key][unused]
        self.profile = self.profile._replace(preshape=self.open_hand, closed=self.closed_hand)
        for planner in self.planners.values():
            planner.position_tolerance_m = 0.0005
            planner.angle_tolerance_deg = 0.5
        if self.expected_task == "g1d_put_phone_into_the_box":
            env.phone_monitor.update()
        if "shoulder_yaw_upper_rad" in self.pinch_plan:
            planner = self.planners[self.active_arm.arm_key]
            planner.upper[2] = min(planner.upper[2], float(self.pinch_plan["shoulder_yaw_upper_rad"]))
        if "shoulder_roll_upper_rad" in self.pinch_plan:
            planner = self.planners[self.active_arm.arm_key]
            planner.upper[1] = min(planner.upper[1], float(self.pinch_plan["shoulder_roll_upper_rad"]))
        from scripts.dexhands.bench.arm_mesh_guard import ArmMeshGuard
        from scripts.dexhands.bench.hand_mesh_screen import HandMeshScreen, native_table

        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
        contract = json.loads((root / "model_contract.json").read_text())
        waypoints = self.case.get("closure_path_rad")
        if waypoints is not None:
            waypoints = np.asarray(waypoints, float).copy()
            if self.case.get("preserve_unused_reset", True):
                waypoints[:, unused] = self.open_hand[unused]
        self.closure_path = (
            ClosureTrajectory(waypoints, contract["hands"]["right"], self.open_hand, self.closed_hand)
            if waypoints is not None
            else None
        )
        self.hand_mesh_screen = HandMeshScreen(root / "robot.urdf", contract["hands"]["right"])
        self.table_hull, self.table_paths = native_table(self)
        self.arm_mesh_guard = ArmMeshGuard(self)
        self.planners[self.active_arm.arm_key].solution_filter = lambda q: self.arm_mesh_guard.clear(self.active_arm, q)

        self.planners[self.active_arm.arm_key].preferred_seeds = [
            np.asarray(goal) for goal in self.case.get("forehand_grasp_frame", {}).get("goals", {}).values()
        ]

    def refresh_phone_guard(self, arm):
        from scripts.dexhands.bench.hand_mesh_screen import object_hull

        guard = self.arm_mesh_guard
        phone = object_hull(self, "phone")
        cradle = object_hull(self, "cradle", separate=True)
        guard.scene_obstacles = [self.table_hull] + object_hull(self, "box", separate=True) + cradle
        guard.scene_carried = []
        held = arm.arm_key in self.grasp_hand
        if held and not getattr(self, "phone_pivoting", False):
            position, rotation = arm.pose()
            carried = dict(
                name="phone",
                anchor_link=arm.robot.ee_link_name,
                vertices_local=rotation.inv().apply(phone["vertices"] - position),
            )
            if not self.verified_lift:
                carried["support_contacts"] = {
                    "cradle": dict(
                        initial_bottom_z=float(phone["lo"][2]),
                        until_bottom_z=max(float(hull["hi"][2]) for hull in cradle) + 2 * guard.geometry.margin,
                        initial_center_xy=phone["vertices"].mean(0)[:2].tolist(),
                    )
                }
                table_top = float(self.table_hull["hi"][2])
                bottom = float(phone["lo"][2])
                if table_top - 0.0005 <= bottom <= table_top + 2 * guard.geometry.margin:
                    # The near table surface needs the same bounded vertical
                    # departure used for cradle support. Robot/table clearance
                    # and native impacts remain checked independently.
                    carried["support_contacts"][self.table_hull["name"]] = dict(
                        initial_bottom_z=bottom,
                        until_bottom_z=table_top + 2 * guard.geometry.margin,
                        initial_center_xy=phone["vertices"].mean(0)[:2].tolist(),
                    )
            guard.scene_carried = [carried]
        else:
            guard.scene_obstacles.append(phone)
        guard.scene_allowed_pairs = [
            (name, "phone")
            for name, *_ in guard.geometry.colliders
            if (held or self.released or getattr(self, "inserting_phone", False))
            and self.telemetry.mapping["right"].get(name) in self.grasp_digits
        ]
        if (
            held
            and self.verified_lift
            and getattr(self, "placement_descent", False)
            and self.case.get("phone_box_placement_contact")
        ):
            guard.scene_allowed_pairs.append(("phone", "box"))

    def move(self, *args, **kwargs):
        if self.expected_task == "g1d_put_phone_into_the_box":
            phase = kwargs.get("phase", args[5] if len(args) > 5 else "")
            if phase == "align_phone_pinch" and self.pinch_plan.get("precurled_index"):
                self.inserting_phone = True
            arm = args[0] if args else kwargs["arm"]
            self.refresh_phone_guard(arm)
            if phase == "lift_verified_phone":
                point = args[1] if len(args) > 1 else kwargs["point"]
                hand = args[3] if len(args) > 3 else kwargs["hand"]
                yield from self.feedback_lift(
                    arm, point, hand, phase, "target", self.refresh_phone_guard, self.gate.min_lift + 0.01
                )
                return
        scale = getattr(self, "prop_motion_time_scale", 1.0)
        if len(args) > 4:
            args = (*args[:4], max(1, int(np.ceil(args[4] * scale))), *args[5:])
        elif "frames" in kwargs:
            kwargs["frames"] = max(1, int(np.ceil(kwargs["frames"] * scale)))
        yield from super().move(*args, **kwargs)

    def lift_pose_target(self, arm, requested, initial_orientation):
        gain = float(self.case.get("phone_lift_follow_gain", 0.0))
        if not np.isfinite(gain) or not 0 <= gain <= 1:
            raise ValueError("Phone wrist-follow gain must lie between zero and one")
        target_rotation = self.case.get("phone_lift_hand_orientation_xyzw")
        if gain == 0 and target_rotation is None:
            return requested, initial_orientation
        centre, object_rotation, *_ = self.object("target")
        if not hasattr(self, "phone_lift_reference"):
            self.phone_lift_reference = (object_rotation, arm.pose()[1])
        reference_object, reference_hand = self.phone_lift_reference
        turn = object_rotation * reference_object.inv()
        # The fixed hint seeds the grasp/lift IK branch. Object following must
        # rotate that reference, rather than being overwritten by it each frame.
        preserve_grasp = self.case.get("phone_lift_preserve_measured_orientation", False)
        if type(preserve_grasp) is not bool:
            raise ValueError("Measured grasp-orientation selection must be boolean")
        reference = reference_hand if preserve_grasp else phone_lift_rotation(self.case, reference_hand)
        desired = Rotation.from_rotvec(turn.as_rotvec() * gain) * reference
        rotation = arm.pose()[1]
        correction = desired * rotation.inv()
        angle = correction.magnitude()
        row = self.telemetry.sample()["target"]
        anchor = centre + object_rotation.apply(row["grasp_feature_local_m"])
        tcp = arm.grasp_point().copy()
        lead = requested[2] - tcp[2]
        if angle < 1e-12:
            return tcp + [0, 0, lead], rotation
        point, orientation = pivot_pose(tcp, rotation, anchor, correction.as_rotvec(), min(0.5, np.degrees(angle)))
        return point + [0, 0, lead], orientation

    def pivot_phone(self, arm, angle):
        if not np.isfinite(angle) or abs(angle) > 60:
            raise ValueError("Bounded in-hand pivot proposal required")
        centre, rotation, *_ = self.object("target")
        row = self.telemetry.sample()["target"]
        anchor = centre + rotation.apply(row["grasp_feature_local_m"])
        tcp, hand_rotation = arm.grasp_point().copy(), arm.pose()[1]
        axis = hand_rotation.apply(self.case["hand_proposal"]["pinch_axis_hand_frame"])
        self.phone_pivoting = True
        try:
            for value in np.linspace(0, angle, max(1, int(np.ceil(abs(angle) / 15))) + 1)[1:]:
                point, orientation = pivot_pose(tcp, hand_rotation, anchor, axis, value)
                self.planners[arm.arm_key].preferred_seeds = [arm.q().copy()]
                yield from self.move(
                    arm,
                    point,
                    orientation,
                    self.closed_hand,
                    45,
                    "pivot_phone_at_measured_contact_" + str(round(value)),
                )
                yield from self.wait_pose(arm, "target", point, orientation)
        finally:
            self.phone_pivoting = False

    def object(self, label):
        return super().object(self.prop_label if label == "target" else label)

    @property
    def grasp_validated(self):
        return self.verified_lift

    def check_held(self):
        if self.native_safety():
            raise GraspFailure("original_task_safety: " + self.native_safety())
        row = self.telemetry.sample()["target"]
        required = self.gate.required_digits.get("target", self.grasp_digits)
        if (
            self.gate.acquired
            and not self.released
            and getattr(self.gate, "held_contact_field", "fingers") == "fingers"
            and not set(required) <= set(row["fingers"])
        ):
            raise GraspFailure("opposed_phone_contact_lost")
        if not self.released:
            if self.verified_lift and getattr(self, "placement_descent", False):
                self.gate.require_present("target", row)
                self.gate.require_held("target", row, airborne=False)
            else:
                super().check_held()

    def finish_check(self):
        if not self.verified_lift or not self.native_passed() or not bool(self.env.task_success[0]):
            raise GraspFailure("original_phone_complete_task_not_passed")

    def native_safety(self):
        return self.env.phone_monitor.safety_violation

    def native_passed(self):
        return self.env.phone_monitor.update()

    def close_pinch(self, arm, point, rotation):
        """Latch the current hand command once the native holding gate passes."""
        self.phase = "close_" + self.prop_label + "_thumb_index"
        closure = ContactClosure(arm.robot.gripper_joints_name, preload_rad=0.06)
        balanced = (
            BalancedContactClosure(arm.robot.gripper_joints_name, self.grasp_digits)
            if self.pinch_plan.get("balance_contact_close")
            else None
        )
        reference = np.asarray(self.pinch_plan.get("closure_reference_local_m", [0, 0, 0]), float)
        if reference.shape != (3,) or not np.isfinite(reference).all():
            raise ValueError("Finite local closure reference required")
        centre, orientation, *_ = self.object("target")
        anchor = centre + orientation.apply(reference)
        closure_centre, closure_rotation = centre.copy(), orientation
        closure_point, closure_hand_rotation = np.asarray(point).copy(), rotation
        follow = self.pinch_plan.get("follow_object_pose_during_close", False)
        for index in range(90):
            centre, orientation, *_ = self.object("target")
            measured_reference = centre + orientation.apply(reference)
            if follow:
                point, rotation = measured_object_grasp_pose(
                    closure_point, closure_hand_rotation, closure_centre, closure_rotation, centre, orientation
                )
            if np.linalg.norm(measured_reference - anchor) > 0.01:
                raise GraspFailure("phone_displaced_during_close")
            self.check_held()
            row = self.telemetry.sample()["target"]
            step = int(self.env.take_action_cnt[0])
            if self.gate.sample("target", step, row, "grip"):
                break
            fraction = (index + 1) / 90
            if row["sensor_error"]:
                raise GraspFailure("native_contact_sensor_unavailable_" + self.prop_label)
            if self.closure_path is not None:
                # Preserve the opposed pad path through contact; latching every
                # digit joint at first touch prevented the final pad orientation.
                hand = self.closure_path.target(fraction)
            else:
                hand = closure.update(
                    self.open_hand + fraction * (self.closed_hand - self.open_hand),
                    self.hand[arm.grip_key],
                    row["fingers"],
                    row["sensor_error"],
                )
            if balanced is not None:
                hand = balanced.update(hand, self.hand[arm.grip_key], row["fingers"], row["sensor_error"])
            yield self.command(arm, point, rotation, hand)
        preload_frames = self.pinch_plan.get("post_contact_preload_frames", 0)
        if type(preload_frames) is not int or not 0 <= preload_frames <= 90:
            raise ValueError("Post-contact preload requires zero to ninety controls")
        if preload_frames:
            # Keep the wrist stationary while loading the opposed pads before lift.
            # Every control retains the acquired native contact and slip gates.
            if "target" not in self.gate.acquired:
                yield from self.wait_for_grasp(arm, "target", rotation, point, "grip")
            self.phase = "preload_verified_" + self.prop_label + "_grip"
            for _ in range(preload_frames):
                self.check_held()
                centre, orientation, *_ = self.object("target")
                if follow:
                    point, rotation = measured_object_grasp_pose(
                        closure_point, closure_hand_rotation, closure_centre, closure_rotation, centre, orientation
                    )
                if np.linalg.norm(centre + orientation.apply(reference) - anchor) > 0.01:
                    raise GraspFailure("phone_displaced_during_close")
                previous = self.hand[arm.grip_key]
                hand = previous + np.clip(self.closed_hand - previous, -0.001, 0.001)
                yield self.command(arm, point, rotation, hand)
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        # Reconfirm after entering verify_grip so its native material-point
        # anchor is measured before lift, including after early closure stop.
        self.gate.acquired.discard("target")
        self.gate.reference.pop("target", None)
        self.gate.history.pop(("target", "grip"), None)
        self.gate.last_step.pop(("target", "grip"), None)
        yield from self.wait_for_grasp(arm, "target", rotation, point, "grip")

    def grip_actions(self):
        arm = self.active_arm
        self.phase = "plan_full_" + self.prop_label + "_task"
        yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
        centre, object_rotation, extent, _, _ = self.object("target")
        point = centre + object_rotation.apply(
            self.pinch_plan.get("object_point_local_m", [extent[0] / 2 - 0.012, -extent[1] / 2 + 0.012, 0])
        )
        material_point = point.copy()
        frame_name = self.pinch_plan.get("frame", "open_pad")
        if frame_name not in ["open_pad", "closed_pad"]:
            raise ValueError("Unknown measured pinch frame")
        frame_proposal = self.case["closed_proposal"] if frame_name == "closed_pad" else self.case["hand_proposal"]
        hover_height = float(self.pinch_plan.get("hover_height_m", 0.07))
        lift_height = float(self.pinch_plan.get("lift_height_m", 0.12))
        self.arm_mesh_guard.planning_hand_targets[arm.grip_key] = self.open_hand
        rotation = None
        reports = []
        from scripts.dexhands.bench.hand_mesh_screen import object_hull

        labels = (
            [self.prop_label, "box", "cradle"]
            if self.expected_task.endswith("box")
            else [self.prop_label, self.support_label]
        )
        obstacles = [self.table_hull]
        for label in labels:
            obstacles.extend(object_hull(self, label, separate=True))
        for sign in [self.pinch_plan["axis_sign"]] if self.pinch_plan else [-1, 1]:
            for angle in (
                [self.pinch_plan["yaw_deg"]]
                if self.pinch_plan
                else [0, 45, -45, 90, -90, 135, -135, 180, -15, 15, -30, 30]
            ):
                tangent = (
                    object_rotation.apply(self.pinch_plan["finger_tangent_object"])
                    if "finger_tangent_object" in self.pinch_plan
                    else Rotation.from_euler("z", angle, degrees=True).apply([-1, 0, 0])
                )
                closing_axis = (
                    object_rotation.apply(self.pinch_plan["closing_axis_object"])
                    if "closing_axis_object" in self.pinch_plan
                    else [0, 0, sign]
                )
                fixed_frame = self.case.get("forehand_grasp_frame")
                if fixed_frame:
                    from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

                    candidate = Rotation.from_quat(fixed_frame["orientation_xyzw"])
                    arm.REACH = np.asarray(fixed_frame["grasp_reference_hand_frame_m"], float)
                    validate_forehand_frame(
                        candidate,
                        arm.REACH,
                        "right",
                        fixed_frame.get("outward_axis_world"),
                        fixed_frame.get("finger_direction_world", [0, 1, 0]),
                    )
                    point = material_point.copy()
                else:
                    point, candidate = pinch_tcp_target(
                        self.case["hand_proposal"], frame_proposal, material_point, closing_axis, tangent
                    )
                for offset in (
                    [self.pinch_plan["approach_offset_m"]] if self.pinch_plan else [[0, -0.07, 0], [0.07, 0, 0]]
                ):
                    approach = point + offset
                    open_clear, why = self.hand_mesh_screen.clear(
                        point,
                        candidate,
                        self.case["hand_proposal"],
                        obstacles,
                        allowed_label=self.prop_label if self.pinch_plan.get("precurled_index") else None,
                        reach=arm.REACH,
                        allowed_digits=self.grasp_digits,
                    )
                    closed_clear, why_closed = self.hand_mesh_screen.clear(
                        point,
                        candidate,
                        self.case["closed_proposal"],
                        obstacles,
                        allowed_label=self.prop_label,
                        reach=arm.REACH,
                        allowed_digits=self.grasp_digits,
                    )
                    if not open_clear or not closed_clear:
                        reports.append(
                            dict(
                                axis_sign=sign,
                                yaw_deg=angle,
                                approach_offset_m=offset,
                                accepted=False,
                                mesh_rejection=why or why_closed,
                                native_validated=False,
                            )
                        )
                        continue
                    targets = [
                        (point, candidate, self.open_hand),
                        (approach, candidate, self.open_hand),
                        (approach + [0, 0, hover_height], candidate, self.open_hand),
                        (point + [0, 0, lift_height], phone_lift_rotation(self.case, candidate), self.closed_hand),
                    ]
                    accepted = True
                    for target, target_rotation, target_hand in targets:
                        self.arm_mesh_guard.planning_hand_targets[arm.grip_key] = target_hand
                        if self.planners[arm.arm_key].solve(target, target_rotation) is None:
                            accepted = False
                            break
                    self.arm_mesh_guard.planning_hand_targets[arm.grip_key] = self.open_hand
                    reports.append(
                        dict(
                            axis_sign=sign,
                            yaw_deg=angle,
                            approach_offset_m=offset,
                            accepted=accepted,
                            **self.planners[arm.arm_key].last_report,
                        )
                    )
                    if accepted:
                        rotation = candidate
                        break
                if rotation is not None:
                    break
            if rotation is not None:
                break
        self.planning_reports["lateral_phone_pinch"] = dict(proposals=reports, native_validated=False)
        if rotation is None:
            raise GraspFailure("no_reachable_lateral_phone_pinch")
        self.arm_mesh_guard.planning_hand_targets.pop(arm.grip_key, None)
        empty_offset = self.case.get("empty_hand_clearance_offset_m")
        if empty_offset is not None:
            empty_offset = np.asarray(empty_offset, float)
            if empty_offset.shape != (3,) or not np.isfinite(empty_offset).all():
                raise ValueError("Finite empty-hand clearance offset required")
            clearance = arm.grasp_point() + empty_offset
            empty_rotation = arm.pose()[1]
            empty_hand = self.hand[arm.grip_key].copy()
            yield from self.move(arm, clearance, empty_rotation, empty_hand, 60, "empty_clearance_" + self.prop_label)
            yield from self.wait_pose(arm, "target", clearance, empty_rotation)
        self.phase = "preshape_" + self.prop_label + "_at_home"
        orders = self.pinch_plan.get("preshape_orders")
        if orders:
            yield from BimanualScrewProbe.preshape_hand(self, arm, self.open_hand, orders, self.prop_label)
        else:
            hand_start = self.hand[arm.grip_key].copy()
            home_q = arm.q().copy()
            for index in range(60):
                self.check_held()
                yield self.command(
                    arm,
                    arm.grasp_point(),
                    arm.pose()[1],
                    hand_start + (index + 1) / 60 * (self.open_hand - hand_start),
                    joint_target=home_q,
                )
        for goal, phase, frames in [
            (approach + [0, 0, hover_height], "hover_" + self.prop_label, 120),
            (approach, "approach_" + self.prop_label + "_edge", 90),
            (point, "align_" + self.prop_label + "_pinch", 90),
        ]:
            yield from self.move(arm, goal, rotation, self.open_hand, frames, phase)
            yield from self.wait_pose(arm, "target", goal, rotation)
        if self.pinch_plan.get("follow_object_pose_before_close", False):
            current_centre, current_rotation, *_ = self.object("target")
            point, rotation = measured_object_grasp_pose(
                point, rotation, centre, object_rotation, current_centre, current_rotation
            )
            yield from self.move(
                arm, point, rotation, self.open_hand, 45, "align_measured_" + self.prop_label + "_grasp"
            )
            yield from self.wait_pose(arm, "target", point, rotation)
        yield from self.close_pinch(arm, point, rotation)
        if self.pinch_plan.get("follow_object_pose_during_close", False):
            point, rotation = arm.grasp_point().copy(), arm.pose()[1]
        lift = point + [0, 0, lift_height]
        yield from self.move(arm, lift, rotation, self.closed_hand, 120, "lift_verified_" + self.prop_label)
        yield from self.wait_for_grasp(arm, "target", rotation, lift, "lift")
        self.verified_lift = True
        return arm, lift, rotation

    def transfer_phone(self, arm, centre_goal, desired_rotation):
        from scripts.datagen.original_phone_geometry import profiles

        centre_start, rotation_start, *_ = self.object("target")
        points = np.asarray(profiles()[0]["points_local"])
        distance = np.linalg.norm(centre_goal - centre_start)
        angle = (desired_rotation * rotation_start.inv()).magnitude()
        count = max(1, int(np.ceil(distance / 0.02)), int(np.ceil(angle / np.radians(8))))
        rotations = Slerp([0, 1], Rotation.from_quat([rotation_start.as_quat(), desired_rotation.as_quat()]))
        last = None
        for index, fraction in enumerate(np.linspace(0, 1, count + 1)[1:]):
            desired = rotations(fraction)
            centre = centre_start + fraction * (centre_goal - centre_start)
            centre[2] = max(centre[2], self.table + 0.07 - desired.apply(points)[:, 2].min())
            measured_centre, measured_rotation, *_ = self.object("target")
            turn = desired * measured_rotation.inv()
            point = centre + turn.apply(arm.grasp_point() - measured_centre)
            orientation = turn * arm.pose()[1]
            planner = self.planners[arm.arm_key]
            planner.preferred_seeds = [arm.q().copy()]
            planner.previous_goal = arm.q().copy()
            planner.goal_cache.clear()
            yield from self.move(arm, point, orientation, self.closed_hand, 8, "transfer_phone_cartesian_" + str(index))
            yield from self.wait_pose(arm, "target", point, orientation, frames=120)
            last = point, orientation
        return last

    def recentre_phone(self, arm, centre_goal, phase):
        orientation = arm.pose()[1]
        progress = deque(maxlen=13)
        index = 0
        while True:
            self.check_held()
            measured = self.object("target")[0]
            error = np.asarray(centre_goal) - measured
            if np.linalg.norm(error[:2]) <= 0.003 and abs(error[2]) <= 0.003:
                return arm.grasp_point().copy(), arm.pose()[1]
            progress.append(float(np.linalg.norm(error)))
            if len(progress) == progress.maxlen and progress[-1] >= progress[0] - 1e-6:
                raise GraspFailure("measured_phone_centroid_stalled_" + phase)
            point = arm.grasp_point() + error * min(1.0, 0.01 / max(np.linalg.norm(error), 1e-12))
            planner = self.planners[arm.arm_key]
            planner.preferred_seeds = [arm.q().copy()]
            planner.previous_goal = arm.q().copy()
            planner.goal_cache.clear()
            yield from self.move(arm, point, orientation, self.closed_hand, 8, phase + "_" + str(index))
            yield from self.wait_pose(arm, "target", point, orientation, frames=90)
            index += 1

    def release_phone(self, arm, goal, goal_rotation):
        start = self.hand[arm.grip_key].copy()
        release_frames = int(self.case.get("phone_release_frames", 60))
        if not 15 <= release_frames <= 60:
            raise ValueError("Bounded finger release duration required")
        order = self.case.get("phone_release_order", "simultaneous")
        if order not in {"simultaneous", "thumb_first"}:
            raise ValueError("Unknown physical finger release order")
        targets = [self.open_hand]
        if order == "thumb_first":
            from scripts.dexhands.bench.contact_control import digit_indices

            thumb = digit_indices(arm.robot.gripper_joints_name)["thumb"]
            thumb_open = start.copy()
            thumb_open[thumb] = self.open_hand[thumb]
            targets.insert(0, thumb_open)
        for stage, target in enumerate(targets):
            self.phase = "release_phone_thumb" if len(targets) == 2 and stage == 0 else "release_phone_into_box"
            start = self.hand[arm.grip_key].copy()
            for index in range(release_frames):
                self.check_held()
                yield self.command(arm, goal, goal_rotation, start + (index + 1) / release_frames * (target - start))
            if len(targets) == 2 and stage == 0:
                for _ in range(45):
                    self.check_held()
                    if "thumb" not in self.telemetry.sample()["target"]["fingers"]:
                        break
                    yield self.command(arm, goal, goal_rotation, target)
                else:
                    raise GraspFailure("thumb_release_not_confirmed")

    def actions(self):
        arm, lift, rotation = yield from self.grip_actions()
        if self.case.get("phone_inhand_pivot_deg"):
            yield from self.pivot_phone(arm, float(self.case["phone_inhand_pivot_deg"]))
        self.refresh_phone_guard(arm)
        seeds = self.case.get("phone_placement_seeds", [])
        if seeds:
            self.planners[arm.arm_key].preferred_seeds = [np.asarray(q, float) for q in seeds]
        # Compensate the measured object-to-hand transform, not an assumed TCP centre.
        phone_centre, phone_rotation, _, _, _ = self.object("target")
        box_centre, box_rotation, _, _, box_top = self.object("box")
        goal_centre = np.r_[box_centre[:2], box_top + 0.04]
        from scripts.datagen.original_phone_geometry import resting_support

        points = np.asarray(self.env.phone_monitor.phone["points_local"])
        if self.case.get("phone_place_mode", "flat") == "upright_release":
            yaw = float(self.case.get("phone_upright_yaw_deg", -90))
            clearance = float(self.case.get("phone_release_bottom_above_rim_m", 0.01))
            if not np.isfinite([yaw, clearance]).all() or not 0.005 <= clearance <= 0.02:
                raise ValueError("Bounded upright phone release proposal required")
            desired_phone = box_rotation * Rotation.from_euler("z", yaw, degrees=True) * phone_rotation
            lean = float(self.case.get("phone_release_lean_deg", 0))
            desired_phone = release_lean_rotation(desired_phone, self.case.get("phone_tip_direction_world"), lean)
            goal_centre = upright_release_target(
                box_centre,
                box_top,
                points,
                desired_phone,
                clearance,
                self.case.get("phone_tip_direction_world"),
                self.case.get("phone_tip_offset_m"),
            )
            floor_clearance = self.case.get("phone_release_bottom_above_floor_m")
            if floor_clearance is not None:
                from scripts.datagen.original_phone_geometry import profiles

                floor_clearance = float(floor_clearance)
                if not np.isfinite(floor_clearance) or not 0.006 <= floor_clearance <= 0.02:
                    raise ValueError("Registered floor release clearance required")
                floor = box_centre + box_rotation.apply([0, 0, profiles()[1]["floor_top_m"]])
                goal_centre[2] = floor[2] + floor_clearance - desired_phone.apply(points)[:, 2].min()
            self.planning_reports["phone_release_proposal"] = dict(
                mode="upright_release",
                release_lean_deg=lean,
                bottom_above_rim_m=clearance if floor_clearance is None else None,
                bottom_above_floor_m=floor_clearance,
                native_validated=False,
                scope="physical release only; original final flat/containment/stability judge unchanged",
            )
        else:
            support, support_report = resting_support(points)
            self.planning_reports["phone_resting_support"] = support_report
            desired_phone = box_rotation * Rotation.from_euler("z", -90, degrees=True) * support
        delta = desired_phone * phone_rotation.inv()
        goal_rotation = delta * arm.pose()[1]
        goal = goal_centre + delta.apply(arm.grasp_point() - phone_centre)
        approach_height = float(self.case.get("phone_approach_height_m", 0.06))
        if not np.isfinite(approach_height) or not 0.02 <= approach_height <= 0.10:
            raise ValueError("Bounded phone placement approach required")
        above, goal_rotation = yield from self.transfer_phone(arm, goal_centre + [0, 0, approach_height], desired_phone)
        if self.case.get("phone_place_mode") == "upright_release":
            above, goal_rotation = yield from self.recentre_phone(
                arm, goal_centre + [0, 0, approach_height], "recentre_phone_above_box"
            )
        # The original judge remembers the verified lift. Placement must then
        # descend into the box while maintaining contact and material-point stability.
        self.placement_descent = self.case.get("phone_release_bottom_above_floor_m") is not None
        above_rotation = goal_rotation
        goal = above - [0, 0, approach_height]
        if self.case.get("phone_cartesian_descent"):
            goal, goal_rotation = yield from self.recentre_phone(arm, goal_centre, "lower_phone_clear_of_box_rim")
        else:
            yield from self.move(arm, goal, goal_rotation, self.closed_hand, 90, "lower_phone_clear_of_box_rim")
            yield from self.wait_pose(arm, "target", goal, goal_rotation)
        if self.case.get("phone_place_mode") == "upright_release":
            goal, goal_rotation = yield from self.recentre_phone(arm, goal_centre, "recentre_phone_before_release")
        self.released = True
        self.gate.acquired.clear()
        self.gate.lifted.clear()
        self.grasp_hand.pop(arm.arm_key, None)
        yield from self.release_phone(arm, goal, goal_rotation)
        retreat = above
        yield from self.move(arm, retreat, above_rotation, self.open_hand, 120, "withdraw_phone_hand")
        yield from self.wait_pose(arm, "target", retreat, above_rotation)
        self.phase = "original_phone_final_stability"
        for _ in range(120):
            self.check_held()
            if self.env.phone_monitor.update():
                return
            yield self.command(arm, retreat, goal_rotation, self.open_hand)
        raise GraspFailure("original_phone_final_stability_not_met")


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = PhoneTask
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        monitor = TASK_ENV.phone_monitor
        output = Path(os.environ["ROBORSR_EPISODE_DIR"])
        if monitor is not None and output.exists():
            (output / "original_phone_summary.json").write_text(json.dumps(monitor.summary(), indent=2))
            if monitor.frames:
                np.savez_compressed(output / "original_phone_native.npz", **monitor.privileged())


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=(
            "--/app/extensions/fsWatcherEnabled=false --/app/settings/persistent=false "
            f"--/app/userConfigPath={os.environ['ROBORSR_KIT_USER_CONFIG']} "
            f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}"
        ),
        policy_module="scripts.dexhands.bench.wuji22_phone",
    )
