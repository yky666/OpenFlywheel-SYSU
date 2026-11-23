"""Wuji2.2 full cup-pour candidate using an opposed thumb/index pinch.

Only motor targets are sent. Native contact, hold, lift and original particle
reward remain mandatory; no object attachment or state write is performed.
"""

import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.beans_feedback import FeedbackPour
from scripts.dexhands.bench.contact_control import ClosureTrajectory, measured_object_grasp_pose
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.hand_mesh_screen import HandMeshScreen, native_table, object_hull
from scripts.dexhands.bench.joint_segments import JointSegments
from scripts.dexhands.bench.pose_plan import PosePlanner
from scripts.g1d.dexterous_prop_adapter import wrist_target

NATIVE_CUP_LIFT_M = 0.105


def validate_cup_closure_groups(case):
    """Every digit required by the native grip gate must be retargeted."""
    for side, label in [("left", "source_cup"), ("right", "target_cup")]:
        registered = set(case["cup_pinch_proposals"][side]["closed"]["contact_digits"])
        required = set(case.get("required_grasp_digits", case.get("grasp_contact_groups", {})).get(label, registered))
        selected = set(case.get("closure_target_digits", {}).get(label, required))
        if "thumb" not in selected or not required <= selected <= registered:
            raise ValueError("Cup closure must target all required registered grasp digits: " + label)


def exterior_cup_approach(frame, side):
    """Return an explicit side approach in the registered tabletop frame."""
    sign = -1 if side == "left" else 1
    offset = np.asarray(frame["approach_offset_m"], float)
    if offset.shape != (3,) or not np.isfinite(offset).all() or sign * offset[0] < 0.03:
        raise ValueError("Cup entry must begin at least 30 mm toward its own exterior")
    if abs(offset[1]) > 0.01 or not 0 <= offset[2] <= 0.03:
        raise ValueError("Cup entry must approach the sidewall, below the overhead waypoint")
    return offset


def grasp_motion_heights(frame):
    heights = np.asarray([frame.get("hover_m", 0.07), frame.get("lift_m", 0.12)], float)
    if not np.isfinite(heights).all() or heights[0] < 0 or heights[1] <= 0:
        raise ValueError("Finite nonnegative hover and positive lift heights required")
    if heights[1] <= NATIVE_CUP_LIFT_M:
        raise ValueError("Cup lift goal must exceed the existing native 105 mm whole-cup threshold")
    return heights


def set_shoulder_roll_upper(planner, frame):
    upper = frame.get("shoulder_roll_upper_rad")
    if upper is None:
        return
    if not np.isfinite(upper) or not planner.lower[1] < upper <= planner.upper[1]:
        raise ValueError("Shoulder roll planning bound must stay inside native limits")
    planner.upper[1] = float(upper)


def compound_pour_pose(centre, cup_rotation, tcp, hand_rotation, rim, goal_lip, angle_deg, spin_deg):
    """Move the real rigid grasp around the rim; axial spin leaves a round rim invariant."""
    axis = cup_rotation.apply(np.cross([0, 0, 1], np.asarray(rim) * [1, 1, 0]))
    axis /= np.linalg.norm(axis)
    tilt = Rotation.from_rotvec(axis * np.radians(angle_deg))
    spin = Rotation.from_rotvec(cup_rotation.apply([0, 0, 1]) * np.radians(spin_deg))
    turn = tilt * spin
    desired_centre = np.asarray(goal_lip) - tilt.apply(cup_rotation.apply(rim))
    return (
        desired_centre + turn.apply(np.asarray(tcp) - centre),
        turn * hand_rotation,
        desired_centre,
        turn * cup_rotation,
    )


def bounded_cup_pose_target(centre, cup_rotation, tcp, hand_rotation, goal_centre, goal_rotation):
    """Correct the measured cup pose through motor motion about its current centre."""
    centre, tcp, goal_centre = (np.asarray(value, float) for value in (centre, tcp, goal_centre))
    if any(value.shape != (3,) or not np.isfinite(value).all() for value in (centre, tcp, goal_centre)):
        raise ValueError("Finite measured cup/hand/goal positions required")
    translation = goal_centre - centre
    distance = float(np.linalg.norm(translation))
    correction = goal_rotation * cup_rotation.inv()
    angle = float(correction.magnitude())
    turn = Rotation.from_rotvec(correction.as_rotvec() * min(1.0, np.radians(3) / max(angle, 1e-12)))
    translation *= min(1.0, 0.003 / max(distance, 1e-12))
    return (
        centre + translation + turn.apply(tcp - centre),
        turn * hand_rotation,
        dict(position_error_m=distance, rotation_error_deg=float(np.degrees(angle))),
    )


def upright_lift_pose(tcp, hand_rotation, centre, cup_rotation, vertical_lead):
    turn, _ = Rotation.align_vectors(np.array([[0.0, 0.0, 1.0]]), cup_rotation.apply([[0, 0, 1]]))
    angle = turn.magnitude()
    # Stay comfortably inside the unchanged 15-degree gate without winding
    # the hand around a cup that is already stable at a small residual tilt.
    correction = min(np.radians(3), max(0.0, angle - np.radians(10)))
    turn = Rotation.identity() if angle < 1e-12 else Rotation.from_rotvec(turn.as_rotvec() * correction / angle)
    return np.asarray(centre) + turn.apply(np.asarray(tcp) - centre) + [0, 0, vertical_lead], turn * hand_rotation


def serial_cup_route(profile):
    waypoints = np.asarray(profile["joint_waypoints_rad"], float)
    entry = profile["entry_index"]
    if (
        waypoints.ndim != 2
        or waypoints.shape[1] != 14
        or not 3 <= len(waypoints) <= 400
        or not np.isfinite(waypoints).all()
        or type(entry) is not int
        or not 0 < entry < len(waypoints) - 1
    ):
        raise ValueError("Finite serial two-arm cup route and entry index required")
    for delta in np.diff(waypoints, axis=0):
        if np.linalg.norm(delta[:7]) > 1e-8 and np.linalg.norm(delta[7:]) > 1e-8:
            raise ValueError("Each certified route segment must move one arm")
    return waypoints, entry


class OpposedPinchPour(JointSegments, FeedbackPour):
    require_loaded_contacts = True

    def __init__(self, env):
        super().__init__(env)
        self.table = self.telemetry.table
        if self.model != "g1d_wuji_hand2_2":
            raise ValueError("Only Wuji2.2 is currently admitted")
        case = json.loads(os.environ["ROBORSR_CASE_JSON"])
        self.case = case
        validate_cup_closure_groups(case)
        self.gate = GraspGate(
            required_digits=case.get("required_grasp_digits", case.get("grasp_contact_groups")),
            allowed_digits=case.get("grasp_contact_groups"),
        )
        self.proposals = case["cup_pinch_proposals"]
        if case.get("grasp_contact_groups"):
            self.telemetry.intended_pairs = {
                tuple(sorted((self.telemetry.robot_root + "/" + name, self.telemetry.paths[label])))
                for side, label in [("left", "source_cup"), ("right", "target_cup")]
                for name, digit in self.telemetry.mapping[side].items()
                if digit in set(case.get("grasp_contact_groups", {}).get(label, ["thumb", "index"]))
            }
        self.pour_alignment = case.get("pour_alignment", {})
        self.case_frames = case.get("cup_pinch_frames", {})
        self.open_by_arm, self.closed_by_arm = {}, {}
        self.collision_local = {}
        self.hand_screens = {}
        self.closure_paths = {}
        self.preshape_via_by_arm = {}
        self.table_hull, self.table_paths = native_table(self)
        for arm, side in zip(self.arms, ["left", "right"]):
            proposal = self.proposals[side]
            arm.REACH = np.asarray(
                self.case_frames.get("source_cup" if side == "left" else "target_cup", {}).get(
                    "grasp_reference_hand_frame_m", proposal["open"]["pinch_midpoint_hand_frame_m"]
                )
            )
            self.open_by_arm[arm.arm_key] = np.asarray(proposal["open"]["positions_rad"])
            self.closed_by_arm[arm.arm_key] = np.asarray(proposal["closed"]["positions_rad"])
            from pathlib import Path

            root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
            contract = json.loads((root / "model_contract.json").read_text())
            from scripts.g1d.dexterous_prop_adapter import validate_hand_target

            self.preshape_via_by_arm[arm.arm_key] = [
                validate_hand_target(via, contract["hands"][side]) for via in proposal.get("preshape_via_proposals", [])
            ]
            self.hand_screens[arm.arm_key] = HandMeshScreen(root / "robot.urdf", contract["hands"][side])
            if proposal.get("closure_path_rad") is not None:
                self.closure_paths[arm.arm_key] = ClosureTrajectory(
                    proposal["closure_path_rad"],
                    contract["hands"][side],
                    self.open_by_arm[arm.arm_key],
                    self.closed_by_arm[arm.arm_key],
                )
        self.planners = {arm.arm_key: PosePlanner(arm, self.model) for arm in self.arms}
        for arm, label in zip(self.arms, ["source_cup", "target_cup"]):
            set_shoulder_roll_upper(self.planners[arm.arm_key], self.case_frames.get(label, {}))
            self.planners[arm.arm_key].preferred_seeds = [
                np.asarray(goal) for goal in self.case_frames.get(label, {}).get("goals", {}).values()
            ]
        from scripts.dexhands.bench.arm_mesh_guard import ArmMeshGuard

        self.arm_mesh_guard = ArmMeshGuard(self)
        for arm in self.arms:
            self.planners[arm.arm_key].solution_filter = lambda q, a=arm: self.arm_mesh_guard.clear(a, q)

    def lift_ready(self, label, row):
        stable = self.gate.sample(label, int(self.env.take_action_cnt[0]), row, "lift")
        return stable and row["upright_deg"] <= 13

    def lift_pose_target(self, arm, requested, initial_orientation):
        label = self.objects[self.arms.index(arm)]
        row = self.telemetry.sample()[label]
        if row["height"] < 0.02:
            return requested, initial_orientation
        centre, rotation, *_ = self.object(label)
        tcp = arm.grasp_point().copy()
        return upright_lift_pose(tcp, arm.pose()[1], centre, rotation, requested[2] - tcp[2])

    def collision_hulls(self, label):
        """Keep each original convex collision piece; do not fill cup cavities."""
        from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

        if label not in self.collision_local:
            import omni.usd
            from pxr import Gf, Usd, UsdGeom, UsdPhysics

            lm = self.layout
            obj = lm.get_scene_object(0, lm.get_instance_name(0, label))
            stage = omni.usd.get_context().get_stage()
            root = stage.GetPrimAtPath(obj.usd_prim_path)
            transforms = UsdGeom.XformCache()
            root_world = transforms.GetLocalToWorldTransform(root)
            inverse = root_world.GetInverse()
            scale = np.asarray(Gf.Transform(root_world).GetScale(), float)
            pieces = []
            for prim in Usd.PrimRange(root, Usd.TraverseInstanceProxies()):
                if not prim.HasAPI(UsdPhysics.CollisionAPI):
                    continue
                if not UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get():
                    continue
                if not prim.IsA(UsdGeom.Mesh):
                    raise GraspFailure("unsupported_original_cup_collider_" + str(prim.GetPath()))
                transform = transforms.GetLocalToWorldTransform(prim)
                points = [
                    np.asarray(inverse.Transform(transform.Transform(Gf.Vec3d(*point))), float) * scale
                    for point in UsdGeom.Mesh(prim).GetPointsAttr().Get()
                ]
                pieces.append(np.asarray(points))
            if not pieces:
                raise GraspFailure("missing_original_cup_collision_pieces_" + label)
            self.collision_local[label] = pieces
        native_p, native_q = self.layout.get_instance_pose(0, label=label)
        position = base.demo.as_np(native_p).reshape(3)
        rotation = base.demo.from_wxyz(base.demo.as_np(native_q).reshape(4))
        return [RobotGeometry.hull(label, rotation.apply(points) + position) for points in self.collision_local[label]]

    def refresh_scene_guard(self, active_arm):
        guard = self.arm_mesh_guard
        hulls = {label: self.collision_hulls(label) for label in self.objects}
        guard.scene_carried = []
        if active_arm.arm_key in self.grasp_hand:
            label = self.objects[self.arms.index(active_arm)]
            position, rotation = active_arm.pose()
            held_vertices = np.concatenate([piece["vertices"] for piece in hulls.pop(label)])
            local_hull = guard.geometry.hull(label, rotation.inv().apply(held_vertices - position))
            measured_vertices = rotation.apply(local_hull["vertices"]) + position
            # A conservative outer bound is enough for the moving cup. Preserve
            # the stationary cup's separate walls so its empty opening stays free.
            guard.scene_carried = [
                dict(
                    name=label,
                    anchor_link=active_arm.robot.ee_link_name,
                    vertices_local=local_hull["vertices"],
                    _local_hull=local_hull,
                    support_contacts={
                        self.table_hull["name"]: dict(
                            initial_bottom_z=float(measured_vertices[:, 2].min()),
                            until_bottom_z=float(self.table_hull["hi"][2] + 2 * guard.geometry.margin),
                            initial_center_xy=measured_vertices.mean(0)[:2].tolist(),
                        )
                    },
                )
            ]
        guard.additional_bridge_pitches = ()
        if self.case.get("preserve_carried_airborne", False) and guard.scene_carried:
            label = guard.scene_carried[0]["name"]
            if label in self.gate.lifted:
                # Keep the existing 50 mm native gate and reserve two geometry
                # margins for sampling/tracking error; do not move the table.
                guard.scene_carried[0]["minimum_bottom_z"] = self.table + self.gate.min_lift + 2 * guard.geometry.margin
                guard.additional_bridge_pitches = (-1.0, -1.2, -1.4, -1.6)
        guard.scene_obstacles = [self.table_hull] + [piece for pieces in hulls.values() for piece in pieces]
        allowed = []
        for arm, label, prefix in zip(self.arms, self.objects, ["l_", "r_"]):
            precontact = self.case.get("precontact_group_contacts") and label == getattr(self, "precontact_label", None)
            if arm.arm_key not in self.grasp_hand and not precontact:
                continue
            for name, *_ in guard.geometry.colliders:
                side = "left" if prefix == "l_" else "right"
                if self.telemetry.mapping[side].get(name) in set(
                    self.case.get("grasp_contact_groups", {}).get(label, ["thumb", "index"])
                ):
                    allowed.append((name, label))
        guard.scene_allowed_pairs = allowed

    def move(self, *args, **kwargs):
        phase = kwargs.get("phase", args[5] if len(args) > 5 else "")
        if phase == "align_target_cup" or (
            phase == "align_source_cup" and getattr(self, "case", {}).get("require_exterior_cup_approach")
        ):
            arm, goal, rotation, hand = args[:4]
            start = arm.grasp_point().copy()
            count = max(1, int(np.ceil(np.linalg.norm(goal - start) / 0.01)))
            for index, point in enumerate(np.linspace(start, goal, count + 1)[1:]):
                planner = self.planners[arm.arm_key]
                planner.preferred_seeds = [arm.q().copy()]
                planner.previous_goal = arm.q().copy()
                planner.goal_cache.clear()
                self.refresh_scene_guard(arm)
                yield from super().move(arm, point, rotation, hand, 6, phase + "_cartesian_" + str(index))
                yield from self.wait_pose(arm, phase.removeprefix("align_"), point, rotation, frames=120)
            return
        if phase in ["lift_source_cup", "lift_target_cup"]:
            arm, goal, rotation, hand = args[:4]
            yield from self.feedback_lift(
                arm,
                goal,
                hand,
                phase,
                phase[len("lift_") :],
                self.refresh_scene_guard,
                NATIVE_CUP_LIFT_M,
            )
            return
        self.refresh_scene_guard(args[0] if args else kwargs["arm"])
        yield from super().move(*args, **kwargs)

    def wait_pose(self, arm, label, point, rotation, frames=450):
        profile = self.profile
        self.profile = profile._replace(preshape=self.open_by_arm[arm.arm_key])
        try:
            yield from super().wait_pose(arm, label, point, rotation, frames)
        finally:
            self.profile = profile

    def plan(self, index, arm, label):
        if self.case.get("precontact_group_contacts"):
            self.precontact_label = label
        self.refresh_scene_guard(arm)
        self.arm_mesh_guard.planning_hand_targets[arm.grip_key] = self.open_by_arm[arm.arm_key]
        centre, _, _, bottom, _ = self.object(label)
        side = -1 if index == 0 else 1
        proposals = self.proposals["left" if index == 0 else "right"]
        reports = []
        obstacles = [self.table_hull] + [object_hull(self, item) for item in self.objects]
        preferred = self.case_frames.get(label) if hasattr(self, "case_frames") else None
        hover_height, lift_height = grasp_motion_heights(preferred or {})
        heights = [preferred["height_m"]] if preferred else [0.085, 0.065, 0.075, 0.055]
        for height in heights:
            point = np.r_[centre[:2], bottom + height]
            for sign in [preferred["axis_sign"]] if preferred else [1, -1]:
                for yaw in [preferred["yaw_deg"]] if preferred else [0, -30, 30, -60, 60, 90]:
                    axis = Rotation.from_euler("z", yaw, degrees=True).apply([side * sign, 0, 0])
                    for swivel in [preferred["swivel_deg"]] if preferred else [0, -30, 30, -60, 60, -90, 90, 180]:
                        tangent = Rotation.from_rotvec(axis * np.radians(swivel)).apply([0, 0, -1])
                        if preferred and "orientation_xyzw" in preferred:
                            from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

                            rotation = Rotation.from_quat(preferred["orientation_xyzw"])
                            validate_forehand_frame(
                                rotation,
                                arm.REACH,
                                "left" if index == 0 else "right",
                                preferred.get("outward_axis_world"),
                                preferred.get("finger_direction_world", [0, 1, 0]),
                            )
                        else:
                            _, rotation = wrist_target(proposals["open"], point, axis, tangent, [0, 0, -1])
                        approach = point + (
                            preferred.get("approach_offset_m", [side * 0.07, 0, 0])
                            if preferred
                            else [side * 0.07, 0, 0]
                        )
                        if self.case.get("require_exterior_cup_approach"):
                            approach = point + exterior_cup_approach(preferred, "left" if index == 0 else "right")
                        digits = tuple(self.case.get("grasp_contact_groups", {}).get(label, ["thumb", "index"]))
                        screen = self.hand_screens[arm.arm_key]
                        open_clear, why = screen.clear(
                            point,
                            rotation,
                            proposals["open"],
                            obstacles,
                            allowed_label=label if self.case.get("precontact_group_contacts") else None,
                            reach=arm.REACH,
                            allowed_digits=digits,
                        )
                        closed_clear, why_closed = screen.clear(
                            point,
                            rotation,
                            proposals["closed"],
                            obstacles,
                            allowed_label=label,
                            reach=arm.REACH,
                            allowed_digits=digits,
                        )
                        if not open_clear or not closed_clear:
                            reports.append(
                                dict(
                                    height_m=height,
                                    axis_sign=sign,
                                    yaw_deg=yaw,
                                    swivel_deg=swivel,
                                    accepted=False,
                                    mesh_rejection=why or why_closed,
                                    native_validated=False,
                                )
                            )
                            self.planning_reports[label + "_pinch_frame"] = dict(
                                proposals=reports, native_validated=False
                            )
                            continue
                        path_clear = all(
                            screen.clear(
                                a + u * (b - a),
                                rotation,
                                proposals["open"],
                                obstacles,
                                allowed_label=label if self.case.get("precontact_group_contacts") else None,
                                reach=arm.REACH,
                                allowed_digits=digits,
                            )[0]
                            for a, b in [(approach + [0, 0, hover_height], approach), (approach, point)]
                            for u in np.linspace(0, 1, 21)
                        )
                        accepted = path_clear and all(
                            self.planners[arm.arm_key].solve(p, rotation) is not None
                            for p in [point, approach, approach + [0, 0, hover_height], point + [0, 0, lift_height]]
                        )
                        reports.append(
                            dict(
                                height_m=height,
                                axis_sign=sign,
                                yaw_deg=yaw,
                                swivel_deg=swivel,
                                accepted=accepted,
                                **self.planners[arm.arm_key].last_report,
                            )
                        )
                        self.planning_reports[label + "_pinch_frame"] = dict(proposals=reports, native_validated=False)
                        if accepted:
                            self.grip_height[label] = height
                            self.arm_mesh_guard.planning_hand_targets.pop(arm.grip_key, None)
                            return point, rotation, approach
        raise GraspFailure("no_reachable_opposed_cup_pinch_" + label)

    def retarget_cup_closure(self, arm, label, nominal_point, nominal_rotation, centre, rotation):
        from scripts.dexhands.bench.contact_control import certified_contact_closure

        side = "left" if arm.arm_key.startswith("left") else "right"
        source = self.proposals[side]["closed"]
        required = self.gate.required_digits.get(label, set(source["contact_digits"]))
        selected_digits = self.case.get("closure_target_digits", {}).get(label, required)
        if not required <= set(selected_digits) <= set(source["contact_digits"]) or "thumb" not in selected_digits:
            raise ValueError("Registered opposed closure digits required")
        columns = [index for index, digit in enumerate(source["contact_digits"]) if digit in selected_digits]
        selected = dict(source, contact_digits=[source["contact_digits"][index] for index in columns])
        nominal_targets = nominal_point + nominal_rotation.apply(
            np.asarray(source["surface_targets_hand_frame_m"]) - arm.REACH
        )
        current_centre, current_rotation, *_ = self.object(label)
        world_targets, world_rotation = measured_object_grasp_pose(
            nominal_targets, nominal_rotation, centre, rotation, current_centre, current_rotation
        )
        hand_position, hand_rotation = arm.pose()
        points = hand_rotation.inv().apply(world_targets - hand_position)[columns]
        normals = hand_rotation.inv().apply(world_rotation.apply(source["contact_normals_hand_frame"]))[columns]
        self.refresh_scene_guard(arm)
        proposal = certified_contact_closure(
            self,
            arm,
            selected,
            points,
            normals,
            label + "_first_contact_closure",
            float(self.case.get("cup_closure_inset_m", 0.0)),
        )
        target = np.asarray(proposal["positions_rad"], float)
        start = np.asarray(proposal["closure_start_positions_rad"], float)
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
        contract = json.loads((root / "model_contract.json").read_text())["hands"][side]
        self.closed_by_arm[arm.arm_key] = target
        self.closure_paths[arm.arm_key] = ClosureTrajectory(np.linspace(start, target, 21), contract, start, target)

    def close_pinch(self, arm, label, point, rotation):
        self.phase = "close_opposed_pinch_" + label
        start = self.hand[arm.grip_key].copy()
        target = self.closed_by_arm[arm.arm_key]
        anchor = self.object(label)[0].copy()
        from scripts.dexhands.bench.contact_control import BalancedContactClosure

        balanced = (
            BalancedContactClosure(
                arm.robot.gripper_joints_name,
                self.case.get("grasp_contact_groups", {}).get(label, ["thumb", "index"]),
            )
            if self.case.get("balance_contact_close", False)
            else None
        )
        for index in range(90):
            if np.linalg.norm(self.object(label)[0][:2] - anchor[:2]) > 0.01:
                raise GraspFailure("cup_displaced_during_opposed_pinch_" + label)
            rows = self.telemetry.sample()
            self.check_held()
            fraction = (index + 1) / 90
            blend = fraction * fraction * (3 - 2 * fraction)
            if rows[label]["sensor_error"]:
                raise GraspFailure("native_contact_sensor_unavailable_" + label)
            # Keep approaching the bounded opposed target after initial touch.
            # The original vendor drives cap the physical effort; freezing at
            # first contact left the thumb without load during the lift.
            path = self.closure_paths.get(arm.arm_key)
            hand = path.target(blend) if path is not None else start + blend * (target - start)
            if balanced is not None:
                hand = balanced.update(
                    hand, self.hand[arm.grip_key], rows[label]["fingers"], rows[label]["sensor_error"]
                )
            yield self.command(arm, point, rotation, hand)
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()

    def settle_measured_cup_pose(self, arm, goal_centre, goal_rotation):
        """Require actual cup alignment before advancing the next pour waypoint."""
        planner = self.planners[arm.arm_key]
        previous = (planner.position_tolerance_m, planner.angle_tolerance_deg)
        planner.position_tolerance_m, planner.angle_tolerance_deg = 0.0005, 0.5
        try:
            return (yield from self._settle_measured_cup_pose(arm, goal_centre, goal_rotation))
        finally:
            planner.position_tolerance_m, planner.angle_tolerance_deg = previous

    def _settle_measured_cup_pose(self, arm, goal_centre, goal_rotation):
        for attempt in range(24):
            self.gate.require_pour(self.telemetry.sample())
            centre, rotation, *_ = self.object("source_cup")
            point, hand_rotation = arm.grasp_point().copy(), arm.pose()[1]
            target, target_rotation, errors = bounded_cup_pose_target(
                centre, rotation, point, hand_rotation, goal_centre, goal_rotation
            )
            self.planning_reports.setdefault("measured_cup_pose_feedback", []).append(dict(attempt=attempt, **errors))
            if errors["position_error_m"] <= 0.003 and errors["rotation_error_deg"] <= 3:
                return point, hand_rotation
            target, target_rotation = yield from self.move_pour_correction(
                arm, point, hand_rotation, target, target_rotation
            )
            yield from self.wait_pose(arm, "source_cup", target, target_rotation)
        raise GraspFailure("measured_cup_pose_not_converged")

    def move_pour_correction(self, arm, point, rotation, target, target_rotation):
        """Try shorter corrections only when planning failed before emitting a motor command."""
        planner = self.planners[arm.arm_key]
        turn = (target_rotation * rotation.inv()).as_rotvec()
        phase = "pour_measured_pose_feedback"
        for scale in (1.0, 0.5, 0.25):
            corrected = point + scale * (target - point)
            corrected_rotation = Rotation.from_rotvec(scale * turn) * rotation
            planner.preferred_seeds = []
            planner.previous_goal = arm.q().copy()
            planner.goal_cache.clear()
            movement = self.move(arm, corrected, corrected_rotation, self.grasp_hand[arm.arm_key], 8, phase)
            try:
                first = next(movement)
            except RuntimeError as exc:
                if str(exc) not in (f"segment_endpoint_unreachable_{phase}", "No source-mesh-clear arm path"):
                    raise
                self.planning_reports.setdefault("pour_feedback_rejected_candidates", []).append(
                    dict(scale=scale, error=str(exc), endpoint=dict(planner.last_report))
                )
                if scale == 0.25:
                    raise
                continue
            yield first
            yield from movement
            return corrected, corrected_rotation

    def record_bean_transfer(self, stage):
        """Read native particles and original transfer check without changing reward state."""
        layout = self.layout

        def instance(label):
            return layout.get_instance_name(label=label, env_idx=0)

        beans = layout.get_scene_object(inst_name=instance("beans"), env_idx=0)
        positions = np.asarray(beans.get_particle_positions()[0], float)
        # Particle coordinates use the original fluid instance frame, as in FuncParser.
        origin = np.asarray(beans.init_pos, float).reshape(-1)[:3]
        wxyz = np.asarray(beans.init_ori, float).reshape(-1)[:4]
        world = Rotation.from_quat(wxyz[[1, 2, 3, 0]]).apply(positions) + origin
        masks, cups = {}, {}
        for label in ("source_cup", "target_cup"):
            name = instance(label)
            pos, quat = layout.get_instance_pose(inst_name=name, env_idx=0)
            quat = np.asarray(quat, float).reshape(-1)[:4]
            local = Rotation.from_quat(quat[[1, 2, 3, 0]]).inv().apply(world - np.asarray(pos).reshape(-1)[:3])
            bbox = np.asarray(layout.get_instance_bbox_vertices(inst_name=name, env_idx=0), float).reshape(-1, 3)
            cups[label] = dict(
                position=np.asarray(pos).reshape(-1)[:3].tolist(), rotation_wxyz=quat.tolist(), local_bbox=bbox.tolist()
            )
            lower, upper = bbox.min(axis=0), bbox.max(axis=0)
            masks[label] = np.all((local >= lower) & (local <= upper), axis=1)
            if label == "target_cup":
                masks[label] &= local[:, 2] - lower[2] >= 0.001
        source = masks["source_cup"]
        target = masks["target_cup"] & ~source
        # Counts are unfiltered diagnostics. The authoritative Boolean retains the
        # task's existing 12 mm / seven-particle / 2 percent scatter filtering.
        check = self.env.pour_check()
        ready = self.env.reward_manager.check_once(check, 0)
        row = dict(
            stage=stage,
            control_step=int(self.env.take_action_cnt[0]),
            total=len(world),
            source_raw=int(source.sum()),
            target_raw=int(target.sum()),
            outside_raw=int((~(source | target)).sum()),
            native_transfer_ready=bool(ready),
            source_upright_deg=float(self.telemetry.sample()["source_cup"]["upright_deg"]),
        )
        self.planning_reports.setdefault("bean_transfer", []).append(row)
        snapshots = getattr(self, "bean_transfer_evidence", [])
        snapshots.append(
            dict(
                stage=stage,
                control_step=row["control_step"],
                particles_local=positions.tolist(),
                fluid_position=origin.tolist(),
                fluid_rotation_wxyz=wxyz.tolist(),
                cups=cups,
                check=check,
            )
        )
        self.bean_transfer_evidence = snapshots
        evidence = Path(os.environ["ROBORSR_EPISODE_DIR"]) / "bean_transfer_evidence.json"
        temporary = evidence.with_suffix(".tmp.json")
        temporary.write_text(json.dumps(dict(schema=1, snapshots=snapshots)))
        temporary.replace(evidence)
        return bool(ready)

    def plan_complete_pour_suffix(self, arm, profile, pose):
        """Search complete rigid-grasp suffixes before executing any tilt."""
        planner, guard = self.planners[arm.arm_key], self.arm_mesh_guard
        self.refresh_scene_guard(arm)
        attempts = []
        base_clearances = np.asarray(profile["lip_clearances_m"], float)
        base_spins = np.asarray(profile["source_spins_deg"], float)
        for extra_height in (0.0, 0.03, 0.06, 0.09):
            clearances = base_clearances + extra_height
            if np.any(clearances > 0.15 + 1e-9):
                continue
            for spin_offset in profile.get("candidate_spin_offsets_deg", (0.0, -15.0, 15.0, 30.0)):
                candidate = dict(
                    profile, lip_clearances_m=clearances.tolist(), source_spins_deg=(base_spins + spin_offset).tolist()
                )
                planner.preferred_seeds = []
                planner.previous_goal = arm.q().copy()
                planner.goal_cache.clear()
                previous = arm.q().copy()
                goals, route, rejection = [], [], None
                for index in range(len(base_clearances)):
                    point, rotation, _, _ = pose(index, candidate)
                    goal = planner.solve(point, rotation)
                    if goal is None:
                        rejection = dict(node=index, stage="endpoint", detail=dict(planner.last_report))
                        break
                    try:
                        path = guard.path(arm, previous, goal)
                    except RuntimeError as exc:
                        rejection = dict(node=index, stage="sweep", error=str(exc), detail=dict(guard.report))
                        break
                    route.extend(np.asarray(q).tolist() for q in path)
                    goals.append(np.asarray(goal).tolist())
                    previous = goal.copy()
                attempts.append(
                    dict(
                        extra_height_m=extra_height,
                        axial_spin_offset_deg=spin_offset,
                        complete_nodes=len(goals),
                        rejection=rejection,
                    )
                )
                self.planning_reports["complete_pour_suffix_search"] = dict(
                    attempts=attempts,
                    native_validated=False,
                    scope="measured rigid-grasp geometry only; original native gates still required",
                )
                if len(goals) == len(base_clearances):
                    candidate["source_goals"] = goals
                    self.planning_reports["complete_pour_suffix_search"].update(
                        selected_extra_height_m=extra_height,
                        selected_spin_offset_deg=spin_offset,
                        certified_joint_route_rad=route,
                        reverse_route_rad=list(reversed([arm.q().tolist()] + route)),
                    )
                    return candidate
        raise GraspFailure("no_complete_collision_clear_pour_suffix")

    def low_lip_pour(self, replay_basis=None, resume_angle=None):
        source, receiver = self.arms
        profile = self.pour_alignment
        if replay_basis is None:
            receiver_centre = self.object("target_cup")[0]
            destination = np.asarray(profile["receiver_centre_world_m"], float)
            yaw = float(profile["receiver_yaw_deg"])
            if destination.shape != (3,) or not np.isfinite(destination).all() or not np.isfinite(yaw):
                raise GraspFailure("invalid_compound_receiver_pose")
            if self.object("target_cup")[3] + destination[2] - receiver_centre[2] < self.table + 0.06:
                raise GraspFailure("receiver_alignment_would_lose_airborne_clearance")
            turn = Rotation.from_euler("z", yaw, degrees=True)
            goal = destination + turn.apply(receiver.grasp_point() - receiver_centre)
            rotation = turn * receiver.pose()[1]
            if "receiver_goal" in profile:
                self.planners[receiver.arm_key].preferred_seeds = [np.asarray(profile["receiver_goal"], float)]
            yield from self.move(
                receiver, goal, rotation, self.grasp_hand[receiver.arm_key], 100, "align_receiver_for_pour"
            )
            yield from self.wait_pose(receiver, "target_cup", goal, rotation)
            centre, cup_rotation, extent, _, _ = self.object("source_cup")
            target, _, _, _, top = self.object("target_cup")
            tcp, hand_rotation = source.grasp_point().copy(), source.pose()[1]
        else:
            (centre, cup_rotation, extent, _, _), tcp, hand_rotation = replay_basis
            target, _, _, _, top = self.object("target_cup")
        angles = np.asarray(profile.get("angles_deg", [0, 15, 30, 45, 60, 75, 90, 105]), float)
        spins = np.asarray(profile["source_spins_deg"], float)
        clearance = float(profile["lip_clearance_m"])
        clearances = np.asarray(profile.get("lip_clearances_m", [clearance] * len(angles)), float)
        outside_start = float(profile["lip_outside_start_m"])
        outside_end = float(profile["lip_outside_end_m"])
        azimuth = float(profile["azimuth_deg"])
        if (
            angles.shape != (8,)
            or spins.shape != angles.shape
            or clearances.shape != angles.shape
            or not np.isfinite(np.r_[angles, spins, clearances, outside_start, outside_end, azimuth]).all()
            or not np.all(np.diff(angles) > 0)
            or angles[0] != 0
            or not 60 <= angles[-1] <= 110
            or not np.all((0.006 <= clearances) & (clearances <= 0.15))
            or not 0 <= outside_end <= outside_start <= 0.08
        ):
            raise GraspFailure("invalid_compound_lip_profile")
        direction = Rotation.from_euler("z", azimuth, degrees=True)
        rim = direction.apply([extent[0] / 2, 0, extent[2] / 2])
        outward = cup_rotation.apply(direction.apply([1, 0, 0]))
        self.planning_reports["pour_alignment"] = dict(profile, native_validated=False)

        def pose(index, candidate=None):
            selected = profile if candidate is None else candidate
            outside = max(outside_end, outside_start - (outside_start - outside_end) * angles[index] / 45)
            live_target, live_top = target, top
            if profile.get("track_receiver_lip", False):
                live_target, _, _, _, live_top = self.object("target_cup")
            heights = selected.get("lip_clearances_m", clearances)
            turns = selected.get("source_spins_deg", spins)
            lip = np.r_[live_target[:2] - outward[:2] * outside, live_top + heights[index]]
            return compound_pour_pose(centre, cup_rotation, tcp, hand_rotation, rim, lip, angles[index], turns[index])

        first_index = 0
        if replay_basis is not None:
            matches = np.flatnonzero(angles == resume_angle)
            if len(matches) != 1 or matches[0] == 0:
                raise GraspFailure("archived_prefix_resume_angle_not_in_profile")
            first_index = int(matches[0])
            self.phase = "plan_remaining_pour_suffix"
            yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
            remaining = dict(
                profile,
                lip_clearances_m=clearances[first_index:].tolist(),
                source_spins_deg=spins[first_index:].tolist(),
                candidate_spin_offsets_deg=(0.0, -15.0, 15.0, 30.0) if resume_angle < 90 else (-15.0, 15.0, 30.0, 0.0),
            )

            def remaining_pose(index, candidate):
                candidate = dict(
                    candidate,
                    lip_clearances_m=clearances[:first_index].tolist() + candidate["lip_clearances_m"],
                    source_spins_deg=spins[:first_index].tolist() + candidate["source_spins_deg"],
                )
                return pose(index + first_index, candidate)

            selected = self.plan_complete_pour_suffix(source, remaining, remaining_pose)
            profile = dict(
                profile,
                lip_clearances_m=clearances[:first_index].tolist() + selected["lip_clearances_m"],
                source_spins_deg=spins[:first_index].tolist() + selected["source_spins_deg"],
                source_goals=profile["source_goals"][:first_index] + selected["source_goals"],
            )
        elif profile.get("search_complete_pour_suffix", False):
            self.phase = "plan_complete_pour_suffix"
            self.gate.require_pour(self.telemetry.sample())
            yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
            profile = self.plan_complete_pour_suffix(source, profile, pose)
            self.planning_reports["pour_alignment"] = dict(profile, native_validated=False)
        feedback = self.pour_alignment.get("measured_pose_feedback", False)
        transfer_feedback = bool(profile.get("native_transfer_feedback", False))
        last_index = len(angles) - 1
        for index in range(first_index, len(angles)):
            point, rotation, desired_centre, desired_rotation = pose(index)
            if "source_goals" in profile:
                self.planners[source.arm_key].preferred_seeds = [np.asarray(profile["source_goals"][index], float)]
            yield from self.move(
                source, point, rotation, self.grasp_hand[source.arm_key], 30, "lip_pour_" + str(angles[index])
            )
            yield from self.wait_pose(source, "source_cup", point, rotation)
            if feedback:
                point, rotation = yield from self.settle_measured_cup_pose(source, desired_centre, desired_rotation)
            if transfer_feedback:
                ready = self.record_bean_transfer("lip_pour_" + str(angles[index]))
                if ready and angles[index] >= 60:
                    last_index = index
                    break
        self.phase = "pour_hold"
        for hold_index in range(90):
            if feedback and hold_index % 10 == 0:
                point, rotation = yield from self.settle_measured_cup_pose(source, desired_centre, desired_rotation)
            self.gate.require_pour(self.telemetry.sample())
            if transfer_feedback and hold_index % 15 == 0:
                if self.record_bean_transfer("pour_hold"):
                    break
            yield self.command(source, point, rotation, self.grasp_hand[source.arm_key])
        for index in reversed(range(last_index)):
            point, rotation, desired_centre, desired_rotation = pose(index)
            if replay_basis is not None:
                self.planners[source.arm_key].preferred_seeds = [np.asarray(profile["source_goals"][index], float)]
            yield from self.move(
                source, point, rotation, self.grasp_hand[source.arm_key], 30, "return_upright_" + str(angles[index])
            )
            yield from self.wait_pose(source, "source_cup", point, rotation)
            if feedback:
                point, rotation = yield from self.settle_measured_cup_pose(source, desired_centre, desired_rotation)
        if transfer_feedback:
            self.record_bean_transfer("returned_upright")
        self.phase = "final_hold"
        for _ in range(30):
            self.gate.require_pour(self.telemetry.sample())
            yield self.command(source, point, rotation, self.grasp_hand[source.arm_key])

    def execute_serial_cup_route(self):
        waypoints, entry = serial_cup_route(self.pour_alignment)
        frames = []
        for arm in self.arms:
            position, rotation = arm.pose()
            pose = np.eye(4)
            pose[:3, :3], pose[:3, 3] = rotation.as_matrix(), position
            frames.append(pose @ np.linalg.inv(self.planners[arm.arm_key].chain.fk(arm.q())))

        def target_pose(index, joints):
            arm = self.arms[index]
            pose = frames[index] @ self.planners[arm.arm_key].chain.fk(joints)
            rotation = Rotation.from_matrix(pose[:3, :3])
            return pose[:3, 3] + rotation.apply(arm.REACH), rotation

        def move_target(target, previous, label):
            for index, arm in enumerate(self.arms):
                joints = target[index * 7 : (index + 1) * 7]
                if previous is not None and np.linalg.norm(joints - previous[index * 7 : (index + 1) * 7]) <= 1e-8:
                    continue
                self.gate.require_pour(self.telemetry.sample())
                point, rotation = target_pose(index, joints)
                planner = self.planners[arm.arm_key]
                planner.preferred_seeds = [joints.copy(), arm.q().copy()]
                planner.previous_goal = arm.q().copy()
                planner.goal_cache.clear()
                # Recompute source-mesh sweeps against the current measured
                # passive hand and cups before executing each admitted segment.
                yield from self.move(
                    arm, point, rotation, self.grasp_hand[arm.arm_key], 1, label + ("_left" if index == 0 else "_right")
                )

        def settle(target):
            for index, arm in enumerate(self.arms):
                point, rotation = target_pose(index, target[index * 7 : (index + 1) * 7])
                yield from self.wait_pose(arm, self.objects[index], point, rotation)

        def hold_target(target, phase, frames):
            self.phase = phase
            for _ in range(frames):
                self.check_held()
                self.gate.require_pour(self.telemetry.sample())
                for index, arm in enumerate(self.arms):
                    joints = target[index * 7 : (index + 1) * 7]
                    point, rotation = target_pose(index, joints)
                    action = self.command(arm, point, rotation, self.grasp_hand[arm.arm_key], joint_target=joints)
                yield action

        previous = None
        for index, target in enumerate(waypoints):
            yield from move_target(target, previous, "serial_cup_route_" + str(index))
            if index == entry:
                yield from settle(target)
            previous = target
        yield from settle(waypoints[-1])
        yield from hold_target(waypoints[-1], "pour_hold", 120)
        for index in range(len(waypoints) - 2, entry - 1, -1):
            target = waypoints[index]
            yield from move_target(target, previous, "return_upright_serial_" + str(index))
            previous = target
        yield from settle(waypoints[entry])
        yield from hold_target(waypoints[entry], "final_hold", 90)

    def replay_verified_prefix(self, receipt):
        """Re-execute saved commands and rebuild grasp gates from live contact."""
        import hashlib

        import h5py

        archive = Path(receipt["directory"])
        source = archive / "episode_000000.hdf5"
        with source.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != receipt["sha256"]:
                raise GraspFailure("archived_prefix_digest_mismatch")
        phases = json.loads((archive / "phases.json").read_text())
        resume_angle = float(receipt.get("resume_angle_deg", 90.0))
        phase = f"lip_pour_{resume_angle}"
        boundary = receipt["steps"]
        if not isinstance(boundary, int) or not 0 < boundary < len(phases) or phases[boundary] != phase:
            raise GraspFailure("archived_prefix_boundary_mismatch")
        centre_tolerance = float(receipt.get("cup_centre_tolerance_m", 0.005))
        if not np.isfinite(centre_tolerance) or centre_tolerance <= 0:
            raise GraspFailure("invalid_archived_cup_centre_tolerance")
        keys = base.state_keys(self.env)
        reference = None
        with h5py.File(source, "r") as data:
            old_case = json.loads(data["additional_info/case"][()])
            prefix_fields = (
                "embodiment",
                "task",
                "env_cfg",
                "seed",
                "layout_sha256",
                "asset_urdf_sha256",
                "scene_sha256",
                "camera_config_sha256",
                "cup_pinch_frames",
                "cup_pinch_proposals",
                "required_grasp_digits",
                "closure_target_digits",
                "cup_closure_inset_m",
                "retarget_cup_at_first_contact",
                "balance_contact_close",
            )
            if any(old_case.get(key) != self.case.get(key) for key in prefix_fields):
                raise GraspFailure("archived_prefix_configuration_mismatch")
            commands = {key: data["action"][key + "s"][:boundary] for key in keys}
            states = {key: data["state"][key + "s"][: boundary + 1] for key in keys}
            centres = data["privileged/cup_centres"][: boundary + 1]
        for step in range(boundary + 1):
            # The recorder already sampled this physics step, including its camera frame.
            measured = self.replay_observed_state
            rows = self.telemetry.sample()
            if any(
                np.max(np.abs(np.asarray(measured[key]).reshape(-1) - states[key][step])) > 0.025 for key in keys
            ) or any(
                np.linalg.norm(self.object(label)[0] - centres[step, index]) > centre_tolerance
                for index, label in enumerate(self.objects)
            ):
                raise GraspFailure(f"archived_prefix_live_state_diverged_{step}")
            for arm, label in zip(self.arms, self.objects):
                grip = "verify_grip_" + label
                if label not in self.gate.acquired and (phases[step] == grip or (step and phases[step - 1] == grip)):
                    if self.gate.sample(label, step, rows[label], "grip"):
                        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
                if label in self.gate.acquired and label not in self.gate.lifted:
                    if rows[label]["height"] >= NATIVE_CUP_LIFT_M:
                        self.lift_ready(label, rows[label])
            self.check_held()
            if phases[step] == "plan_complete_pour_suffix":
                arm = self.arms[0]
                reference = (self.object("source_cup"), arm.grasp_point().copy(), arm.pose()[1])
            if step == boundary:
                break
            self.phase = "prefix_replay_" + phases[step]
            action = {key: values[step].copy() for key, values in commands.items()}
            for arm in self.arms:
                self.velocity[arm.arm_key] = (action[arm.arm_key] - self.hold[arm.arm_key]) * 30
                self.hold[arm.arm_key] = action[arm.arm_key].copy()
                self.hand[arm.grip_key] = action[arm.grip_key].copy()
            yield action
        self.gate.require_pour(self.telemetry.sample())
        if reference is None:
            raise GraspFailure("archived_prefix_missing_pour_basis")
        for arm in self.arms:
            self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        self.planning_reports["prefix_reexecution"] = dict(
            steps=boundary,
            sha256=receipt["sha256"],
            cup_centre_tolerance_m=centre_tolerance,
            native_grasp_reverified=True,
        )
        return reference

    def actions(self):
        if getattr(self, "case", {}).get("archived_pour_prefix"):
            if self.case.get("require_exterior_cup_approach"):
                raise GraspFailure("archived_overhead_prefix_cannot_verify_exterior_entry")
            reference = yield from self.replay_verified_prefix(self.case["archived_pour_prefix"])
            resume_angle = float(self.case["archived_pour_prefix"].get("resume_angle_deg", 90.0))
            yield from self.low_lip_pour(reference, resume_angle)
            return
        for index, (arm, label) in enumerate(zip(self.arms, self.objects)):
            self.phase = "plan_opposed_pinch_" + label
            yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
            point, rotation, approach = self.plan(index, arm, label)
            nominal_point, nominal_rotation = point.copy(), rotation
            reference_centre, reference_rotation, *_ = self.object(label)
            hover_height, lift_height = grasp_motion_heights(self.case_frames.get(label, {}))
            self.rotations[index] = rotation
            hand = self.open_by_arm[arm.arm_key]
            self.phase = "preshape_opposed_pinch_" + label
            orders = self.case_frames.get(label, {}).get("preshape_orders")
            if orders:
                from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

                for stage, via in enumerate(self.preshape_via_by_arm.get(arm.arm_key, [])):
                    yield from BimanualScrewProbe.preshape_hand(
                        self, arm, via, orders, label + "_staging_" + str(stage)
                    )
                yield from BimanualScrewProbe.preshape_hand(self, arm, hand, orders, label)
            else:
                hand_start = self.hand[arm.grip_key].copy()
                home_q = arm.q().copy()
                for step in range(60):
                    self.check_held()
                    yield self.command(
                        arm,
                        arm.grasp_point(),
                        arm.pose()[1],
                        hand_start + (step + 1) / 60 * (hand - hand_start),
                        joint_target=home_q,
                    )
            contact_aligned = False
            for goal, phase, frames in [
                (approach + [0, 0, hover_height], "hover_", 120),
                (approach, "approach_", 90),
                (point, "align_", 90),
            ]:
                exterior_contact_stop = self.case.get("require_exterior_cup_approach") and phase == "align_"
                if exterior_contact_stop or self.case_frames.get(label, {}).get("stop_on_first_contact", False):
                    from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

                    contact_point, contact_rotation = yield from BimanualScrewProbe.align_first_contact(
                        self, arm, label, goal, rotation, hand
                    )
                    contact_aligned = bool(self.telemetry.sample()[label]["fingers"])
                    if contact_aligned:
                        point, rotation = contact_point, contact_rotation
                        self.rotations[index] = rotation
                        self.planning_reports[label + "_first_contact"]["approach_stage"] = phase.rstrip("_")
                        break
                else:
                    yield from self.move(arm, goal, rotation, hand, frames, phase + label)
                    yield from self.wait_pose(arm, label, goal, rotation)
            current, current_rotation, *_ = self.object(label)
            correction = current[:2] - reference_centre[:2]
            if np.linalg.norm(correction) > 0.02:
                raise GraspFailure("cup_displaced_before_close_" + label)
            if not contact_aligned and self.case.get("follow_cup_pose_before_close", False):
                point, rotation = measured_object_grasp_pose(
                    point, rotation, reference_centre, reference_rotation, current, current_rotation
                )
                self.rotations[index] = rotation
                yield from self.move(arm, point, rotation, hand, 45, "recenter_native_cup_pose_" + label)
                yield from self.wait_pose(arm, label, point, rotation)
            elif not contact_aligned and np.linalg.norm(correction) > 0.003:
                point = np.r_[current[:2], point[2]]
                yield from self.move(arm, point, rotation, hand, 45, "recenter_native_cup_" + label)
                yield from self.wait_pose(arm, label, point, rotation)
            if self.case.get("require_exterior_cup_approach"):
                side = "left" if index == 0 else "right"
                sign = -1 if index == 0 else 1
                wrist, measured_rotation = arm.pose()
                cup = self.object(label)[0]
                wrist_outside = float(sign * (wrist[0] - cup[0]))
                palm_inward = float(-sign * measured_rotation.apply([0, sign, 0])[0])
                self.planning_reports[label + "_exterior_entry"] = dict(
                    wrist_outside_m=wrist_outside, palm_inward_cosine=palm_inward, side=side
                )
                if not np.isfinite([wrist_outside, palm_inward]).all() or wrist_outside < 0.015 or palm_inward < 0.5:
                    raise GraspFailure("measured_wrist_not_exterior_forehand_" + label)
            # A normal collision-free approach need not touch the cup early.
            # Still fit all required finger pads to its measured pose before closing.
            if self.case.get("retarget_cup_at_first_contact", False):
                self.planning_reports[label + "_closure_retarget_trigger"] = dict(
                    early_contact=contact_aligned, stage="before_close"
                )
                self.retarget_cup_closure(
                    arm, label, nominal_point, nominal_rotation, reference_centre, reference_rotation
                )
            yield from self.close_pinch(arm, label, point, rotation)
            yield from self.wait_for_grasp(arm, label, rotation, point, "grip")
            lift = point + [0, 0, lift_height]
            yield from self.move(arm, lift, rotation, hand, 120, "lift_" + label)
            yield from self.wait_for_grasp(arm, label, rotation, lift, "lift")
        self.gate.require_pour(self.telemetry.sample())
        if self.pour_alignment.get("profile") == "serial_native_cup_route_v1":
            yield from self.execute_serial_cup_route()
            return
        if self.pour_alignment.get("profile") == "compound_low_lip_v1":
            yield from self.low_lip_pour()
            return
        source, receiver = self.arms
        offset = np.asarray(self.pour_alignment.get("receiver_offset_m", [0, 0, 0]), float)
        if offset.shape != (3,) or not np.isfinite(offset).all():
            raise GraspFailure("invalid_receiver_alignment")
        if np.linalg.norm(offset) > 1e-6:
            if self.object("target_cup")[3] + offset[2] < self.table + 0.06:
                raise GraspFailure("receiver_alignment_would_lose_airborne_clearance")
            receiver_goal = receiver.grasp_point() + offset
            receiver_rotation = receiver.pose()[1]
            yield from self.move(
                receiver,
                receiver_goal,
                receiver_rotation,
                self.grasp_hand[receiver.arm_key],
                100,
                "align_receiver_for_pour",
            )
            yield from self.wait_pose(receiver, "target_cup", receiver_goal, receiver_rotation)
        source_centre, source_rotation, extent, _, _ = self.object("source_cup")
        target_centre, _, _, _, target_top = self.object("target_cup")
        azimuth = float(self.pour_alignment.get("azimuth_deg", 0))
        hand_yaw = float(self.pour_alignment.get("hand_yaw_deg", 0))
        clearance = float(self.pour_alignment.get("lip_clearance_m", 0.12))
        if not np.isfinite([azimuth, hand_yaw, clearance]).all() or clearance < extent[2] + 0.003:
            raise GraspFailure("invalid_pour_alignment_clearance")
        rim_direction = Rotation.from_euler("z", azimuth, degrees=True)
        upright_turn = Rotation.from_euler("z", hand_yaw, degrees=True)
        lip_vector = rim_direction.apply([extent[0] / 2, 0, extent[2] / 2])
        lip = source_centre + source_rotation.apply(lip_vector)
        lip_offset = upright_turn.apply(lip - source.grasp_point())
        hand_rotation = upright_turn * source.pose()[1]
        pour_axis = upright_turn.apply(source_rotation.apply(rim_direction.apply([0, 1, 0])))
        goal_lip = np.r_[target_centre[:2], target_top + clearance]
        self.planning_reports["pour_alignment"] = dict(self.pour_alignment, native_validated=False)
        for angle in [0, 15, 30, 45, 60, 75, 90, 105]:
            tilt = Rotation.from_rotvec(pour_axis * np.radians(angle))
            point, rotation = goal_lip - tilt.apply(lip_offset), tilt * hand_rotation
            yield from self.move(source, point, rotation, self.grasp_hand[source.arm_key], 30, "lip_pour_" + str(angle))
            yield from self.wait_pose(source, "source_cup", point, rotation)
        self.phase = "pour_hold"
        for _ in range(90):
            self.gate.require_pour(self.telemetry.sample())
            yield self.command(source, point, rotation, self.grasp_hand[source.arm_key])
        for angle in [90, 60, 30, 0]:
            tilt = Rotation.from_rotvec(pour_axis * np.radians(angle))
            point, rotation = goal_lip - tilt.apply(lip_offset), tilt * hand_rotation
            yield from self.move(
                source, point, rotation, self.grasp_hand[source.arm_key], 30, "return_upright_" + str(angle)
            )
            yield from self.wait_pose(source, "source_cup", point, rotation)
        self.phase = "final_hold"
        for _ in range(30):
            self.gate.require_pour(self.telemetry.sample())
            yield self.command(source, point, rotation, self.grasp_hand[source.arm_key])


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = OpposedPinchPour
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=(
            "--/app/extensions/fsWatcherEnabled=false --/app/settings/persistent=false "
            f"--/app/userConfigPath={os.environ['ROBORSR_KIT_USER_CONFIG']} "
            f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}"
        ),
        policy_module="scripts.dexhands.bench.wuji22_pinch_pour",
    )
