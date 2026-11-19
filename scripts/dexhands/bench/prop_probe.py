"""Task-specific native thin-prop grasp/lift probes, never full-task certificates."""

import gzip
import json
import os
from pathlib import Path

import numpy as np

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.beans_feedback import FeedbackPour
from scripts.dexhands.bench.contact_control import ContactClosure, contact_patch_anchor, grasp_feature_relative
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.pose_plan import PosePlanner
from scripts.dexhands.cup_grasp_demo import HANDS, HandArm
from scripts.g1d.dexterous_contacts import build_finger_links, finger_contacts
from scripts.g1d.dexterous_prop_adapter import validate_hand_target, wrist_target

SCREW_GRASP_DIGITS = {"left": {"thumb", "index", "middle", "ring", "little"}, "right": {"thumb", "index"}}


def screw_contact_groups(case):
    groups = case.get("grasp_contact_groups", {})
    return {
        side: set(groups.get(label, SCREW_GRASP_DIGITS[side]))
        for side, label in [("left", "bottle"), ("right", "target")]
    }


class PropTelemetry:
    def __init__(self, expert, output):
        from scripts.datagen.original_phone_contacts import NativeContacts

        self.expert = expert
        lm = expert.layout
        self.path = lm.get_scene_object(
            0, lm.get_instance_name(0, getattr(expert, "prop_label", "target"))
        ).usd_prim_path
        if expert.case["task"] == "g1d_bimanual_unscrew":
            self.path += "/cap"
        self.contacts = NativeContacts(expert.env, self.path, self.path, "/no_cradle")
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / expert.model
        dynamics = json.loads((root / "vendor_dynamics.json").read_text())
        self.mapping = build_finger_links(
            (root / "robot.urdf").read_text(), {side: data["rigid_bodies"] for side, data in dynamics.items()}
        )
        self.robot_root = str(Path(self.contacts.robot_paths[0]).parent)
        key = expert.active_arm.key
        self.finger_body_names = [
            name
            for name in key.body_names
            if self.mapping["right"].get(name)
            in set(expert.case.get("grasp_contact_groups", {}).get("target", ["thumb", "index"]))
        ]
        self.finger_body_indices = [key.body_names.index(name) for name in self.finger_body_names]
        self.step, self.rows = None, None
        self.contact_anchor_local = None
        self.log = gzip.open(output / "native_grasp_measurements.jsonl.gz", "wt", compresslevel=1)

    def sample(self):
        step = int(self.expert.env.take_action_cnt[0])
        if step == self.step:
            return self.rows
        payload = self.contacts.sample()
        centre, rotation, _, bottom, _ = self.expert.object("target")
        arm = self.expert.active_arm
        point, hand_rotation = arm.pose()
        active = self.contacts.active
        contact_digits = finger_contacts(active, self.path, "right", self.robot_root, self.mapping)
        if getattr(self.expert, "expected_task", None) in {
            "g1d_put_phone_into_the_box",
            "g1d_folder_return",
            "g1d_folder_return_to_rack",
        }:
            active = loaded_screw_contacts(active, payload["batches"])
        digits = finger_contacts(active, self.path, "right", self.robot_root, self.mapping)
        planned_feature = self.expert.case.get("pinch_plan", {}).get("object_point_local_m", [0, 0, 0])
        if self.contact_anchor_local is None and self.expert.phase.startswith("verify_grip_"):
            anchor = contact_patch_anchor(active, self.path, self.mapping["right"], centre, rotation)
            if anchor is not None:
                if np.linalg.norm(anchor - planned_feature) > 0.04:
                    raise ValueError("Native contact position is inconsistent with the registered grasp region")
                self.contact_anchor_local = anchor.copy()
        local_feature = self.contact_anchor_local.tolist() if self.contact_anchor_local is not None else planned_feature
        feature_relative = grasp_feature_relative(centre, rotation, local_feature, point, hand_rotation)
        row = dict(
            cup_centre_world=centre.tolist(),
            tcp_world=arm.grasp_point().tolist(),
            fingers=sorted(digits),
            contact_fingers=sorted(contact_digits),
            sensor_error=payload["sensor_error"],
            height=float(bottom - self.expert.table),
            relative=feature_relative.tolist(),
            relative_centroid_to_hand=hand_rotation.inv().apply(centre - point).tolist(),
            grasp_feature_local_m=local_feature,
            planned_grasp_feature_local_m=planned_feature,
            grasp_feature_source="native_contact_patches"
            if self.contact_anchor_local is not None
            else "planned_feature",
            object_rotation_xyzw=rotation.as_quat().tolist(),
            upright_deg=float(np.degrees(np.arccos(np.clip(rotation.apply([0, 0, 1])[2], -1, 1)))),
        )
        body_poses = base.demo.as_np(arm.key.data.body_link_pose_w[0, self.finger_body_indices]).reshape(-1, 7)
        row["finger_body_poses_world_wxyz"] = dict(zip(self.finger_body_names, body_poses.tolist()))
        row["hand_root_pose_world_xyzw"] = np.r_[point, hand_rotation.as_quat()].tolist()
        self.rows, self.step = {"target": row}, step
        self.log.write(json.dumps(dict(step=step, measurements=self.rows, native_callbacks=payload)) + "\n")
        self.log.flush()
        return self.rows

    def close(self):
        self.contacts.close()
        self.log.close()


class PropProbe(FeedbackPour):
    def __init__(self, env):
        self.env, self.manager = env, env.robot_manager
        self.layout = env.scene_manager.layout_manager
        self.robots = sorted((r for r in self.manager.robot_list if r.type == "target"), key=lambda r: r.arm_name)
        self.model = self.robots[0].asset_name
        self.profile = HANDS[self.model]
        self.objects = ["target"]
        self.table = float(self.layout.table_info[0]["height"])
        self.case = json.loads(os.environ["ROBORSR_CASE_JSON"])
        proposal = self.case["hand_proposal"]
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
        contract = json.loads((root / "model_contract.json").read_text())["hands"]["right"]
        self.open_hand = validate_hand_target(proposal, contract)
        self.closed_hand = validate_hand_target(self.case["closed_proposal"], contract)
        self.arms = [HandArm(env, r, np.asarray(proposal["pinch_midpoint_hand_frame_m"])) for r in self.robots]
        self.active_arm = next(a for a in self.arms if a.arm_key.startswith("right"))
        self.hold = {a.arm_key: a.q().copy() for a in self.arms}
        self.hand = {a.grip_key: np.zeros(len(a.robot.gripper_joints_name)) for a in self.arms}
        self.bias = {a.arm_key: np.zeros(7) for a in self.arms}
        self.velocity = {a.arm_key: np.zeros(7) for a in self.arms}
        self.grasp_hand = {}
        self.profile = self.profile._replace(preshape=self.open_hand, closed=self.closed_hand, thumb_first=0)
        self.planners = {a.arm_key: PosePlanner(a, self.model) for a in self.arms}
        self.grip_height, self.planning_reports = {}, {}
        self.phase, self.gate = "initial", GraspGate(required_digits=self.case.get("grasp_contact_groups"))
        self.telemetry = PropTelemetry(self, Path(os.environ["ROBORSR_EPISODE_DIR"]))

    def wait_pose(self, arm, label, point, rotation, frames=450):
        # Keep the current hand target until an explicitly certified preshape.
        profile = self.profile
        self.profile = profile._replace(preshape=self.hand[arm.grip_key].copy())
        try:
            yield from super().wait_pose(arm, label, point, rotation, frames)
        finally:
            self.profile = profile

    def actions(self):
        arm = self.active_arm
        self.phase = "plan_task_specific_pinch"
        yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
        centre, object_rotation, extent, bottom, _ = self.object("target")
        # Pinch the front edge, keeping both fingertips clear of the solid tabletop.
        cap_probe = self.case["task"] == "g1d_bimanual_unscrew"
        point = centre + object_rotation.apply([0, -extent[1] / 2 + 0.012, 0])
        if cap_probe:
            point = np.r_[centre[:2], self.object("target")[4] - 0.008]
        closing = [1, 0, 0] if cap_probe else [0, 0, 1]
        _, rotation = wrist_target(
            self.case["hand_proposal"],
            point,
            object_rotation.apply(closing),
            object_rotation.apply([0, 1, 0]),
            self.profile.palm,
        )
        approach = point + [0, -0.07, 0]
        for destination, frames, phase in [
            (approach + [0, 0, 0.07], 120, "hover_prop"),
            (approach, 90, "approach_edge"),
            (point, 90, "align_pinch"),
        ]:
            yield from self.move(arm, destination, rotation, self.open_hand, frames, phase)
            yield from self.wait_pose(arm, "target", destination, rotation)
        self.phase = "close_prop_native_contacts"
        closure = ContactClosure(arm.robot.gripper_joints_name)
        start = centre.copy()
        for index in range(90):
            now = self.object("target")[0]
            if np.linalg.norm(now - start) > 0.01:
                raise GraspFailure("prop_displaced_during_pinch")
            row = self.telemetry.sample()["target"]
            fraction = (index + 1) / 90
            hand = closure.update(
                self.open_hand + fraction * (self.closed_hand - self.open_hand),
                self.hand[arm.grip_key],
                row["fingers"],
                row["sensor_error"],
            )
            self.check_held()
            yield self.command(arm, point, rotation, hand)
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        yield from self.wait_for_grasp(arm, "target", rotation, point, "grip")
        if cap_probe:
            self.phase = "cap_contact_probe_complete_bimanual_stabilization_pending"
            return
        lift = point + [0, 0, 0.10]
        yield from self.move(arm, lift, rotation, self.grasp_hand[arm.arm_key], 150, "lift_prop")
        yield from self.wait_for_grasp(arm, "target", rotation, lift, "lift")
        self.phase = "native_grasp_lift_probe_complete"

    def finish_check(self):
        raise GraspFailure("grasp_probe_only_full_task_trajectory_pending")


def outer_palm_target(proposal, point, side, swivel_deg=0, yaw_deg=0):
    """Use each registered hand's own palm normal and approach from its outer side."""
    if side not in {"left", "right"}:
        raise ValueError("Registered left or right hand required")
    if not np.isfinite(swivel_deg) or abs(swivel_deg) > 60:
        raise ValueError("Finite outer-palm swivel within 60 degrees required")
    local_axis = np.asarray(proposal["pinch_axis_hand_frame"], float)
    if abs(local_axis[2]) > 0.05 * np.linalg.norm(local_axis):
        raise ValueError("Lateral thumb/index preshape required for horizontal screw grasp")
    if not np.isfinite(yaw_deg) or abs(yaw_deg) > 60:
        raise ValueError("Finite outer-side yaw within 60 degrees required")
    sign = -1 if side == "left" else 1
    yaw = base.demo.Rotation.from_euler("z", yaw_deg, degrees=True)
    tangent = yaw.apply(base.demo.Rotation.from_rotvec([0, np.radians(swivel_deg), 0]).apply([-sign, 0, 0]))
    position, rotation = wrist_target(proposal, point, yaw.apply([0, -1, 0]), tangent, [0, sign, 0])
    if sign * (position[0] - point[0]) <= 0:
        raise ValueError("Pinch proposal places the palm on the inner side")
    return position, rotation


def screw_grasp_frame(proposal, point, side, frame, object_rotation_delta=None):
    """Keep cylindrical control references separate from fingertip query frames."""
    reference = np.asarray(frame.get("grasp_reference_hand_frame_m", proposal["pinch_midpoint_hand_frame_m"]), float)
    if reference.shape != (3,) or not np.isfinite(reference).all() or np.linalg.norm(reference) > 0.25:
        raise ValueError("Finite manufacturer-hand grasp reference within 250 mm required")
    if "orientation_xyzw" not in frame:
        _, rotation = outer_palm_target(proposal, point, side, frame.get("swivel_deg", 0), frame.get("yaw_deg", 0))
        if object_rotation_delta is not None:
            rotation = object_rotation_delta * rotation
        return rotation, reference
    quaternion = np.asarray(frame["orientation_xyzw"], float)
    if quaternion.shape != (4,) or not np.isfinite(quaternion).all() or abs(np.linalg.norm(quaternion) - 1) > 1e-5:
        raise ValueError("Unit finite hand orientation required")
    if side not in {"left", "right"}:
        raise ValueError("Registered left or right hand required")
    rotation = base.demo.Rotation.from_quat(quaternion)
    if frame.get("forehand_required"):
        from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

        validate_forehand_frame(
            rotation, reference, side, frame.get("outward_axis_world"), frame.get("finger_direction_world", [0, 1, 0])
        )
    # Forehand is defined in the registered object frame. Native bottle
    # tilt is followed rigidly, while the actual wrist must remain outside.
    if object_rotation_delta is not None:
        rotation = object_rotation_delta * rotation
    sign = -1 if side == "left" else 1
    offset = -rotation.apply(reference)
    if sign * offset[0] <= 0 or np.dot(rotation.apply([0, sign, 0]), -offset) <= 0:
        raise ValueError("Hand palm must face the bottle from its outer side")
    return rotation, reference


def screw_approach_offsets(side, frame, outer_offset):
    """Reach above the cap before descending toward its sidewall grip."""
    outer = np.asarray(outer_offset, float)
    hover = float(frame.get("hover_m", 0.08))
    if outer.shape != (3,) or not np.isfinite(outer).all() or not np.isfinite(hover) or hover <= 0:
        raise ValueError("Finite outer offset and positive screw hover required")
    mode = frame.get("approach_mode", "outer_then_lateral")
    if mode == "above_then_lower":
        if side != "right":
            raise ValueError("Above-cap approach requires the right cap hand")
        # Keep lateral travel level even when the original approach offset
        # includes a vertical component. Descent begins only above the cap.
        safe_height = hover + max(0.0, outer[2])
        return [(np.array([outer[0], outer[1], safe_height]), "hover"), (np.array([0.0, 0.0, safe_height]), "above")]
    if mode != "outer_then_lateral":
        raise ValueError("Unknown screw approach mode")
    return [(outer + [0, 0, hover], "hover"), (outer, "approach")]


def loaded_screw_contacts(active, batches=None):
    """Measure current-control impulse only while the contact remains active.

    Native reports arrive at physics frequency. A zero-impulse final substep
    must not erase a loaded contact earlier in the same control interval.
    Lost/found events reset the interval so an ended contact cannot carry load.
    """
    if batches is None:
        candidates = active
    else:
        accumulated = {}
        for batch in batches:
            for row in batch["contacts"]:
                key = tuple(sorted((row["collider0"], row["collider1"])))
                if row["event"] == "lost":
                    accumulated.pop(key, None)
                    continue
                if row["event"] == "found":
                    accumulated[key] = []
                accumulated.setdefault(key, []).extend(row.get("impulses", []))
        candidates = {key: dict(row, impulses=accumulated.get(key, [])) for key, row in active.items()}
    result = {}
    for key, row in candidates.items():
        impulses = np.asarray(row.get("impulses", []), float).reshape(-1, 3)
        if not np.isfinite(impulses).all():
            raise GraspFailure("nonfinite_native_screw_contact_impulse")
        if np.linalg.norm(impulses, axis=1).sum() > 1e-6:
            result[key] = row
    return result


class BimanualScrewTelemetry:
    """Separate native body/cap contacts and poses for the two assigned hands."""

    def __init__(self, expert, output):
        from scripts.datagen.original_phone_contacts import NativeContacts

        self.expert = expert
        self.grasp_groups = screw_contact_groups(expert.case)
        asset_label = expert.case.get("screw_asset_label", "target")
        self.obj = expert.layout.get_scene_object(0, expert.layout.get_instance_name(0, asset_label))
        self.paths = {
            label: self.obj.usd_prim_path + "/" + body for label, body in [("bottle", "bottle"), ("target", "cap")]
        }
        self.contacts = NativeContacts(expert.env, self.paths["bottle"], self.paths["target"], "/no_cradle")
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / expert.model
        dynamics = json.loads((root / "vendor_dynamics.json").read_text())
        self.mapping = build_finger_links(
            (root / "robot.urdf").read_text(), {side: data["rigid_bodies"] for side, data in dynamics.items()}
        )
        self.robot_root = str(Path(self.contacts.robot_paths[0]).parent)
        self.intended_pairs = {
            tuple(sorted((self.robot_root + "/" + link, self.paths[label])))
            for side, label in [("left", "bottle"), ("right", "target")]
            for link, digit in self.mapping[side].items()
            if digit in self.grasp_groups[side]
        }
        import omni.usd
        from pxr import Usd, UsdGeom

        stage = omni.usd.get_context().get_stage()
        bounds = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        self.body_corners = {}
        for label, path in self.paths.items():
            box = bounds.ComputeUntransformedBound(stage.GetPrimAtPath(path)).ComputeAlignedBox()
            low, high = np.asarray(box.GetMin()), np.asarray(box.GetMax())
            if not np.isfinite([low, high]).all() or np.any(high <= low):
                raise ValueError("Missing native screw-body bounds: " + path)
            self.body_corners[label] = np.array(
                [[x, y, z] for x in [low[0], high[0]] for y in [low[1], high[1]] for z in [low[2], high[2]]]
            )
        self.baseline = None
        self.step, self.rows = None, None
        self.native_payload = None
        self.log = gzip.open(output / "native_grasp_measurements.jsonl.gz", "wt", compresslevel=1)

    def bodies(self):
        poses = base.demo.as_np(self.obj.body_view.get_transforms()).reshape(-1, 7)
        origin = base.demo.as_np(self.expert.env.scene_manager.env_origins[0])
        return {
            name: (pose[:3] - origin, base.demo.Rotation.from_quat(pose[3:]))
            for name, pose in zip(self.obj.names, poses)
        }

    def sample(self):
        import copy

        from scripts.dexhands.bench.grasp_telemetry import cup_forbidden_impulse

        step = int(self.expert.env.take_action_cnt[0])
        if step == self.step:
            return self.rows
        payload = self.contacts.sample()
        self.native_payload = payload
        if payload["sensor_error"]:
            raise GraspFailure("native_contact_sensor_unavailable")
        if self.baseline is None:
            self.baseline = copy.deepcopy(self.contacts.active)
        impulse, pair = cup_forbidden_impulse(
            payload["batches"],
            self.contacts.robot_paths,
            self.baseline,
            self.intended_pairs,
            intended_colliders=getattr(self, "intended_colliders", ()),
        )
        if impulse > 1e-6:
            raise GraspFailure("forbidden_native_screw_contact: " + str(pair))
        bodies, rows = self.bodies(), {}
        velocities = base.demo.as_np(self.obj.body_view.get_velocities()).reshape(-1, 6)
        speeds = dict(zip(self.obj.names, velocities))
        for side, label, body in [("left", "bottle", "bottle"), ("right", "target", "cap")]:
            arm = self.expert.arm_by_side[side]
            centre, rotation = bodies[body]
            point, hand_rotation = arm.pose()
            active = self.contacts.active
            contact_digits = finger_contacts(active, self.paths[label], side, self.robot_root, self.mapping)
            if self.expert.case.get("expert_variant") == "wuji22_unscrew_full_v1":
                active = loaded_screw_contacts(active, payload["batches"])
            digits = finger_contacts(active, self.paths[label], side, self.robot_root, self.mapping)
            rows[label] = dict(
                cup_centre_world=centre.tolist(),
                object_rotation_xyzw=rotation.as_quat().tolist(),
                tcp_world=arm.grasp_point().tolist(),
                linear_velocity_m_s=speeds[body][:3].tolist(),
                angular_velocity_rad_s=speeds[body][3:].tolist(),
                fingers=sorted(digits),
                contact_fingers=sorted(contact_digits),
                sensor_error=None,
                height=float(centre[2] - self.expert.table),
                relative=hand_rotation.inv().apply(centre - point).tolist(),
                upright_deg=float(np.degrees(np.arccos(np.clip(rotation.apply([0, 0, 1])[2], -1, 1)))),
            )
        self.step, self.rows = step, rows
        self.log.write(json.dumps(dict(step=step, measurements=rows, native_callbacks=payload)) + "\n")
        self.log.flush()
        return rows

    def close(self):
        self.contacts.close()
        self.log.close()


class BimanualScrewProbe(PropProbe):
    """Verify left-body stabilization before the outer-palm right-cap approach."""

    bottle_displacement_limit_m = 0.01

    def __init__(self, env):
        super().__init__(env)
        self.telemetry.close()
        self.objects = ["bottle", "target"]
        self.grasp_groups = screw_contact_groups(self.case)
        self.arm_by_side = {
            side: next(a for a in self.arms if a.arm_key.startswith(side)) for side in ["left", "right"]
        }
        self.proposals = {
            "left": self.case["bottle_hand_proposals"],
            "right": dict(open=self.case["hand_proposal"], closed=self.case["closed_proposal"]),
        }
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
        contract = json.loads((root / "model_contract.json").read_text())
        self.open_by_side, self.closed_by_side = {}, {}
        self.grasp_closures = {}
        for side, arm in self.arm_by_side.items():
            poses = self.proposals[side]
            self.open_by_side[side] = validate_hand_target(poses["open"], contract["hands"][side])
            self.closed_by_side[side] = validate_hand_target(poses["closed"], contract["hands"][side])
            arm.REACH = np.asarray(poses["open"]["pinch_midpoint_hand_frame_m"])
        self.telemetry = BimanualScrewTelemetry(self, Path(os.environ["ROBORSR_EPISODE_DIR"]))
        from scripts.dexhands.bench.arm_mesh_guard import ArmMeshGuard

        self.arm_mesh_guard = ArmMeshGuard(self)
        self.refresh_screw_scene_geometry()
        self.precontact_side = None
        self.set_contact_scope()
        for arm in self.arms:
            self.planners[arm.arm_key].solution_filter = lambda q, a=arm: self.clear_planned_arm(a, q)

    def refresh_screw_scene_geometry(self):
        from scripts.dexhands.bench.hand_mesh_screen import native_table, object_hull

        table, _ = native_table(self)
        pieces = object_hull(self, self.case.get("screw_asset_label", "target"), separate=True)
        for piece in pieces:
            piece["name"] = "target"
        self.arm_mesh_guard.scene_obstacles = (table, *pieces)
        self.planning_reports["screw_scene_geometry"] = dict(
            collision_pieces=len(pieces), source="original_native_collision_pieces", native_validated=False
        )

    def set_contact_scope(self, new_side=None):
        self.arm_mesh_guard.scene_allowed_pairs = tuple(
            (name, "target")
            for side, label in [("left", "bottle"), ("right", "target")]
            if label in self.gate.acquired or side == new_side
            for name, digit in self.telemetry.mapping[side].items()
            if digit in self.grasp_groups[side]
        )

    def preshape_hand(self, arm, target, orders, label):
        from scripts.dexhands.bench.contact_control import preshape_waypoints

        self.phase = "plan_safe_preshape_" + label
        guard = self.arm_mesh_guard
        joints, base_pose = guard.snapshot(arm)
        names = arm.robot.gripper_joints_name
        start = np.array([joints[name] for name in names])
        side = "left" if arm.arm_key.startswith("left") else "right"
        admitted = None
        for order in orders:
            waypoints = preshape_waypoints(start, target, names, order)
            before, reports = dict(joints), []
            for waypoint in waypoints:
                after = before | dict(zip(names, waypoint))
                coarse = all(
                    guard.geometry.clear(
                        {name: before[name] + fraction * (after[name] - before[name]) for name in before},
                        base_pose,
                        side,
                        obstacles=guard.scene_obstacles,
                        allowed_pairs=guard.scene_allowed_pairs,
                    )[0]
                    for fraction in np.linspace(0, 1, 17)
                )
                if not coarse:
                    break
                okay, report = guard.geometry.certify_segment(
                    before,
                    after,
                    base_pose,
                    side,
                    obstacles=guard.scene_obstacles,
                    allowed_pairs=guard.scene_allowed_pairs,
                )
                reports.append(report)
                if not okay:
                    break
                before = after
            else:
                admitted = waypoints
                self.planning_reports[label + "_preshape"] = dict(order=order, segments=reports, native_validated=False)
                break
        if admitted is None:
            raise GraspFailure("no_source_clear_hand_preshape_" + label)
        for index, waypoint in enumerate(admitted):
            self.phase = "ordered_preshape_" + label + "_" + str(index)
            first = self.hand[arm.grip_key].copy()
            frames = max(1, round(30 * getattr(self, "motion_time_scale", 1.0)))
            for frame in range(frames):
                self.check_held()
                self.hand[arm.grip_key] = first + (frame + 1) / frames * (waypoint - first)
                yield {key: value.copy() for key, value in (self.hold | self.hand).items()}

    def align_first_contact(self, arm, label, point, rotation, hand):
        motions = (
            self.move(arm, point, rotation, hand, 90, "align_" + label),
            self.wait_pose(arm, label, point, rotation),
        )
        for motion in motions:
            try:
                while True:
                    row = self.telemetry.sample()[label]
                    if row["fingers"]:
                        contact_point, contact_rotation = arm.grasp_point().copy(), arm.pose()[1]
                        self.planning_reports[label + "_first_contact"] = dict(
                            control_step=int(self.env.take_action_cnt[0]),
                            fingers=row["fingers"],
                            tcp_world=contact_point.tolist(),
                            hand_rotation_xyzw=contact_rotation.as_quat().tolist(),
                        )
                        return contact_point, contact_rotation
                    try:
                        action = next(motion)
                    except StopIteration:
                        break
                    yield action
            finally:
                motion.close()
        return point, rotation

    def clear_planned_arm(self, arm, target):
        guard = self.arm_mesh_guard
        okay, rejection = guard.clear(arm, target)
        key = arm.arm_key + "_endpoint_geometry"
        if key not in self.planning_reports:
            joints, base_pose = guard.snapshot(arm)
            self.planning_reports[key] = dict(
                snapshot_joints=joints,
                snapshot_base=base_pose,
                obstacles=[dict(name=h["name"], vertices=h["vertices"].tolist()) for h in guard.scene_obstacles],
                allowed_pairs=list(guard.scene_allowed_pairs),
                queries=[],
            )
        queries = self.planning_reports[key]["queries"]
        query = dict(goal_rad=np.asarray(target).tolist(), passed=okay, rejection=rejection)
        if len(queries) < 12:
            queries.append(query)
        else:
            queries[-1] = query
        return okay

    def check_held(self):
        super().check_held()
        rows = self.telemetry.sample()
        start = getattr(self, "bottle_start", None)
        limit = getattr(self, "bottle_displacement_limit_m", 0.01)
        if (
            limit is not None
            and start is not None
            and np.linalg.norm(self.telemetry.bodies()["bottle"][0] - start) > limit
        ):
            raise GraspFailure("bottle_displaced_during_bimanual_grasp")
        if rows["bottle"]["upright_deg"] > 15:
            raise GraspFailure("bottle_tilt_exceeds_15_degrees")
        if self.precontact_side is not None:
            label = "bottle" if self.precontact_side == "left" else "target"
            if rows[label]["fingers"]:
                raise GraspFailure("unexpected_precontact_finger_contact_" + label)

    def wait_for_bottle_stability(self, arm, point, rotation, frames=90):
        self.phase = "verify_native_bottle_stability"
        stable = 0
        for _ in range(frames):
            self.check_held()
            row = self.telemetry.sample()["bottle"]
            # Same native body-speed thresholds used by unscrew_audit.reconstruct.
            settled = (
                np.linalg.norm(row["linear_velocity_m_s"]) < 0.03
                and np.linalg.norm(row["angular_velocity_rad_s"]) < 0.2
            )
            stable = stable + 1 if settled else 0
            if stable >= self.gate.hold_frames:
                return
            yield self.command(arm, point, rotation, self.grasp_hand[arm.arm_key])
        raise GraspFailure("native_bottle_stability_not_confirmed")

    def object(self, label):
        body = {"bottle": "bottle", "target": "cap"}[label]
        position, rotation = self.telemetry.bodies()[body]
        local = self.telemetry.body_corners[label]
        world = rotation.apply(local) + position
        return world.mean(0), rotation, np.ptp(local, axis=0), float(world[:, 2].min()), float(world[:, 2].max())

    def move(self, *args, **kwargs):
        from scripts.dexhands.bench.joint_segments import JointSegments

        yield from JointSegments.move(self, *args, **kwargs)

    def contact_centre(self, side):
        body = "bottle" if side == "left" else "cap"
        point, rotation = self.telemetry.bodies()[body]
        height = float(self.case.get("cap_grasp_raise_m", 0.0)) if side == "right" else 0.0
        offset = np.asarray(self.case.get("cap_grasp_offset_m", [0, 0, 0]) if side == "right" else [0, 0, 0], float)
        if not np.isfinite(height) or offset.shape != (3,) or not np.isfinite(offset).all():
            raise ValueError("Finite cap contact height and three-axis offset required")
        return np.asarray(point) + rotation.apply(offset + [0, 0, height])

    def actions(self):
        self.phase = "plan_bimanual_outer_palm_grasps"
        yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
        body_start = self.telemetry.bodies()["bottle"][0].copy()
        cap_relative = self.case.get("cap_grasp_frames", {}).get("right", {}).get("object_relative_grasp_frame", False)
        initial_cap_rotation = self.telemetry.bodies()["cap"][1] if cap_relative else None
        self.bottle_start = body_start.copy()
        for side, label in [("left", "bottle"), ("right", "target")]:
            self.refresh_screw_scene_geometry()
            arm = self.arm_by_side[side]
            open_hand, closed_hand = self.open_by_side[side], self.closed_by_side[side]
            centre = self.contact_centre(side)
            point = centre.copy()
            frame = self.case.get("cap_grasp_frames", {}).get(side, {})
            if side == "left":
                point[2] = self.table + frame.get("height_m", self.case.get("bottle_grasp_height_m", 0.11))
            reference_body_rotation = self.telemetry.bodies()["bottle" if side == "left" else "cap"][1]
            object_delta = (
                reference_body_rotation * initial_cap_rotation.inv() if side == "right" and cap_relative else None
            )
            rotation, arm.REACH = screw_grasp_frame(
                self.proposals[side]["open"], point, side, frame, object_rotation_delta=object_delta
            )
            reference_point, reference_rotation = point.copy(), rotation

            def target_pose(offset):
                if side == "right" and frame.get("follow_cap_pose", False):
                    _, cap_rotation = self.telemetry.bodies()["cap"]
                    cap_point = self.contact_centre("right")
                    change = cap_rotation * reference_body_rotation.inv()
                    return cap_point + change.apply(offset), change * reference_rotation
                return reference_point + offset, reference_rotation

            closure_mode = frame.get("closure_mode", "contact_latched")
            if closure_mode not in {"contact_latched", "bounded_power_wrap", "cylindrical_contact_latched"}:
                raise ValueError("Unknown native screw hand closure mode")
            self.planners[arm.arm_key].preferred_seeds = [np.asarray(q) for q in frame.get("goals", {}).values()]
            if side == "right" and self.case.get("cap_grasp_raise_m", 0.0):
                self.planners[arm.arm_key].preferred_seeds = []
            sign = -1 if side == "left" else 1
            yaw = base.demo.Rotation.from_euler("z", frame.get("yaw_deg", 0), degrees=True)
            offset = np.asarray(
                frame.get("approach_offset_m", yaw.apply([sign * frame.get("approach_m", 0.10), 0, 0])), float
            )
            if offset.shape != (3,) or not np.isfinite(offset).all():
                raise ValueError("Finite outer approach offset required")
            approach = point + offset
            self.profile = self.profile._replace(preshape=open_hand, closed=closed_hand)
            self.precontact_side = side
            self.set_contact_scope()
            if "empty_clearance_offset_m" in frame:
                offset = np.asarray(frame["empty_clearance_offset_m"], float)
                if offset.shape != (3,) or not np.isfinite(offset).all() or sign * offset[0] <= 0:
                    raise ValueError("Finite outward empty-hand clearance required")
                clearance = arm.grasp_point() + offset
                empty_rotation = arm.pose()[1]
                current_hand = self.hand[arm.grip_key].copy()
                yield from self.move(arm, clearance, empty_rotation, current_hand, 60, "empty_clearance_" + label)
                yield from self.wait_pose(arm, label, clearance, empty_rotation)
            if frame.get("preshape_after_hover", False):
                hover_offset, _ = screw_approach_offsets(side, frame, approach - point)[0]
                destination, target_rotation = target_pose(hover_offset)
                current_hand = self.hand[arm.grip_key].copy()
                yield from self.move(
                    arm, destination, target_rotation, current_hand, 90, "hover_before_preshape_" + label
                )
                yield from self.wait_pose(arm, label, destination, target_rotation)
            self.phase = "preshape_before_approach_" + label
            if frame.get("preshape_orders"):
                yield from self.preshape_hand(arm, open_hand, frame["preshape_orders"], label)
            else:
                start_hand = self.hand[arm.grip_key].copy()
                for index in range(60):
                    self.check_held()
                    fraction = (index + 1) / 60
                    self.hand[arm.grip_key] = start_hand + fraction * (open_hand - start_hand)
                    yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
            self.arm_mesh_guard.planning_hand_targets[arm.grip_key] = open_hand
            if frame.get("allow_intended_precontact", False):
                self.set_contact_scope(side)
            for offset, phase in screw_approach_offsets(side, frame, approach - point):
                destination, target_rotation = target_pose(offset)
                yield from self.move(arm, destination, target_rotation, open_hand, 90, phase + "_" + label)
                yield from self.wait_pose(arm, label, destination, target_rotation)
            point, rotation = target_pose(np.zeros(3))
            self.precontact_side = None
            self.set_contact_scope(side)
            if closure_mode in {"bounded_power_wrap", "cylindrical_contact_latched"} and not frame.get(
                "stop_on_first_contact", False
            ):
                # An enveloping grasp can touch with a middle finger before the
                # thumb arrives. Preserve the screened cylinder reference while
                # native displacement and forbidden-contact gates stay active.
                yield from self.move(arm, point, rotation, open_hand, 90, "align_" + label)
                yield from self.wait_pose(arm, label, point, rotation)
            else:
                point, rotation = yield from self.align_first_contact(arm, label, point, rotation, open_hand)
            self.arm_mesh_guard.planning_hand_targets.pop(arm.grip_key, None)
            prepare_closure = getattr(self, "prepare_native_closure", None)
            if prepare_closure is not None:
                prepare_closure(arm, label, initial_cap_rotation)
                closed_hand = self.closed_by_side[side]
            self.phase = "close_native_" + label
            cylindrical = closure_mode == "cylindrical_contact_latched"
            closure = ContactClosure(
                arm.robot.gripper_joints_name,
                preload_rad=frame.get("closure_preload_rad", 0.005) if cylindrical else 0,
                preload_by_digit_rad=frame.get("closure_preload_by_digit_rad") if cylindrical else None,
                confirmation_frames=1 if cylindrical else 2,
                recovery_step_rad=frame.get("closure_recovery_step_rad", 0) if cylindrical else 0,
                balance_digits=("thumb", "index") if frame.get("balanced_closure") else (),
                joint_limits=arm.robot.hand_limits(),
            )
            self.grasp_closures[arm.arm_key] = closure
            frames = max(1, round(90 * getattr(self, "motion_time_scale", 1.0)))
            for index in range(frames):
                limit = getattr(self, "bottle_displacement_limit_m", 0.01)
                if limit is not None and np.linalg.norm(self.telemetry.bodies()["bottle"][0] - body_start) > limit:
                    raise GraspFailure("bottle_displaced_during_bimanual_grasp")
                self.check_held()
                row = self.telemetry.sample()[label]
                target = open_hand + (index + 1) / frames * (closed_hand - open_hand)
                hand = (
                    target
                    if closure_mode == "bounded_power_wrap"
                    else closure.update(
                        target,
                        self.hand[arm.grip_key],
                        row.get("contact_fingers", row["fingers"]) if closure.balance_digits else row["fingers"],
                        row["sensor_error"],
                        measured=base.demo.as_np(arm.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)])
                        if cylindrical
                        else None,
                        loaded_fingers=row["fingers"],
                    )
                )
                grasp_command = getattr(self, "grasp_command", self.command)
                yield grasp_command(arm, point, rotation, hand)
            self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
            self.arm_mesh_guard.planning_hand_targets.pop(arm.grip_key, None)
            yield from self.wait_for_grasp(arm, label, rotation, point, "grip")
            if side == "left":
                yield from self.wait_for_bottle_stability(arm, point, rotation)
            if side == "left" and self.case.get("cap_stop_after_bottle_hold"):
                self.phase = "verify_left_bottle_hold_before_right_planning"
                for _ in range(60):
                    self.check_held()
                    yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
                self.phase = "left_bottle_hold_verified_right_trajectory_pending"
                return
        self.phase = "verify_bimanual_body_and_cap_hold"
        for _ in range(60):
            self.check_held()
            rows = self.telemetry.sample()
            if rows["bottle"]["upright_deg"] > 15:
                raise GraspFailure("bottle_tilt_exceeds_15_degrees")
            yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
        self.phase = "bimanual_grasp_verified_unscrewing_trajectory_pending"


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        case = json.loads(os.environ["ROBORSR_CASE_JSON"])
        base.CupPour = BimanualScrewProbe if case.get("cap_bimanual_probe") else PropProbe
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        path = Path(os.environ["ROBORSR_EPISODE_DIR"]) / "result.json"
        if path.exists():
            result = json.loads(path.read_text())
            case = json.loads(os.environ["ROBORSR_CASE_JSON"])
            result.update(
                task=case["task"],
                runtime_task=TASK_ENV.task_name,
                validation_scope="native_bimanual_grasp_probe"
                if case.get("cap_bimanual_probe")
                else "native_grasp_lift_probe",
                native_task_success=False,
                collection_qualified=False,
                standard_qa_passed=False,
            )
            path.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.prop_probe",
    )
