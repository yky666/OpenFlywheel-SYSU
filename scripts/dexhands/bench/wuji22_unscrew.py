"""Native Wuji 2.2 screw-task continuation using the original screw judge."""

import copy
import hashlib
import json
import os
from pathlib import Path

import numpy as np

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.grasp_gate import GraspFailure
from scripts.dexhands.bench.prop_probe import SCREW_GRASP_DIGITS, BimanualScrewProbe, screw_contact_groups
from scripts.g1d.dexterous_contacts import build_finger_links


def cap_closure_targets(proposal, frame, rotation_delta, cap_position, hand_position, hand_rotation):
    """Retarget the registered cap surfaces to the measured first-contact wrist."""
    nominal_rotation = rotation_delta * base.demo.Rotation.from_quat(frame["orientation_xyzw"])
    reference = np.asarray(frame["grasp_reference_hand_frame_m"], float)
    points = np.asarray(cap_position) + nominal_rotation.apply(
        np.asarray(proposal["surface_targets_hand_frame_m"]) - reference
    )
    normals = nominal_rotation.apply(proposal["contact_normals_hand_frame"])
    return hand_rotation.inv().apply(points - hand_position), hand_rotation.inv().apply(normals)


def bottle_closure_targets(
    colliders, proposal, bottle_position, bottle_rotation, hand_position, hand_rotation, *, body_label="bottle"
):
    """Project each pad radially onto the actual native convex bottle wall."""
    from scipy.spatial import ConvexHull

    walls = [
        ConvexHull(np.asarray(item["vertices_body_local"], float)).equations
        for item in colliders
        if item.get("native_body") == body_label
    ]
    points = hand_position + hand_rotation.apply(proposal["contact_points_hand_frame_m"])
    local = bottle_rotation.inv().apply(points - bottle_position)
    targets, normals = [], []
    for point in local:
        radius = np.linalg.norm(point[:2])
        if not np.isfinite(point).all() or radius < 1e-8:
            raise ValueError("Finite off-axis bottle pad target required")
        direction = point[:2] / radius
        exits = []
        for planes in walls:
            coefficient = planes[:, :2] @ direction
            bound = -(planes[:, 2] * point[2] + planes[:, 3])
            if np.any((np.abs(coefficient) <= 1e-10) & (bound < -1e-10)):
                continue
            positive, negative = coefficient > 1e-10, coefficient < -1e-10
            if not np.any(positive):
                continue
            lower = max(0.0, float(np.max(bound[negative] / coefficient[negative], initial=0.0)))
            indices = np.flatnonzero(positive)
            distances = bound[positive] / coefficient[positive]
            selected = int(np.argmin(distances))
            upper = float(distances[selected])
            if upper >= lower and upper > 0:
                exits.append((upper, planes[indices[selected], :3]))
        if not exits:
            raise ValueError("Bottle pad height misses the original native collision geometry")
        distance, outward = max(exits, key=lambda item: item[0])
        targets.append(np.r_[direction * distance, point[2]])
        normals.append(-outward)
    world = bottle_position + bottle_rotation.apply(targets)
    return hand_rotation.inv().apply(world - hand_position), hand_rotation.inv().apply(bottle_rotation.apply(normals))


def moving_arm_sides(targets, previous, arm_keys):
    return {
        key.split("_")[0]
        for key in arm_keys
        if key in targets and key in previous and np.max(np.abs(np.asarray(targets[key]) - previous[key])) > 1e-7
    }


def assigned_contacts(pairs, mapping, required_groups=None):
    result = {}
    for side, body in [("left", "bottle"), ("right", "cap")]:
        digits = {mapping[side].get(link.split("/")[-1]) for link, target in pairs if target == body}
        required = (required_groups or {}).get("bottle" if body == "bottle" else "target")
        digits &= set(required or SCREW_GRASP_DIGITS[side])
        result[body] = set(required) <= digits if required else "thumb" in digits and len(digits) >= 2
    return result


def registered_metrics(raw, geometry):
    from scripts.g1d.unscrew_runtime.tabletop_screw import reconstruct

    if raw["hand_model"] != "g1d_wuji_hand2_2":
        raise ValueError("Wuji 2.2 measured binding required")
    result = reconstruct(raw, geometry)
    held = assigned_contacts(raw["gripper_pairs"], raw["finger_link_mapping"], raw.get("grasp_contact_groups"))
    for body in ["bottle", "cap"]:
        result[body]["held"] = held[body]
    result["mechanism"]["different_hands"] = held["bottle"] and held["cap"]
    actual = np.asarray(raw["finger_joint_positions"]["right"], float)
    tips = np.asarray(raw["right_fingertip_positions_world_m"], float)
    if actual.shape != (20,) or tips.shape != (2, 3) or not np.isfinite(np.r_[actual, tips.ravel()]).all():
        raise ValueError("Complete native right-hand state and fingertip poses required")
    from scripts.g1d.unscrew_runtime.screw_profiles import profile

    cap_diameter = 2 * profile(raw["mechanism_profile"])["cap_half_xy"]
    result["cap"]["released"] = bool(
        not any(body == "cap" for _, body in raw["gripper_pairs"]) and np.linalg.norm(tips[1] - tips[0]) > cap_diameter
    )
    result["safety"]["robot_collision"] = bool(raw["max_forbidden_impulse"] > 1e-6)
    return result


def create_telemetry(env, world):
    from scripts.datagen.original_phone_contacts import NativeContacts
    from scripts.dexhands.bench.grasp_telemetry import cup_forbidden_impulse
    from scripts.g1d.unscrew_runtime.tabletop_unscrew import DesktopScrewTelemetry

    class WujiScrewTelemetry(DesktopScrewTelemetry):
        def __init__(self, environment, measured_world):
            super().__init__(environment, measured_world)
            self.contacts = NativeContacts(
                environment, self.obj.usd_prim_path + "/bottle", self.obj.usd_prim_path + "/cap", "/no_cradle"
            )
            self.case = json.loads(os.environ["ROBORSR_CASE_JSON"])
            self.grasp_groups = screw_contact_groups(self.case)
            self.model = next(r.asset_name for r in environment.robot_manager.robot_list if r.type == "target")
            if self.model != "g1d_wuji_hand2_2":
                raise ValueError("Wuji 2.2 native task binding required")
            root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
            urdf = (root / "robot.urdf").read_text()
            dynamics = json.loads((root / "vendor_dynamics.json").read_text())
            self.mapping = build_finger_links(urdf, {side: value["rigid_bodies"] for side, value in dynamics.items()})
            self.urdf_sha256 = hashlib.sha256(urdf.encode()).hexdigest()
            robot_root = str(Path(self.contacts.robot_paths[0]).parent)
            self.intended = {
                tuple(sorted((robot_root + "/" + link, self.obj.usd_prim_path + "/" + body)))
                for side, body in [("left", "bottle"), ("right", "cap")]
                for link, digit in self.mapping[side].items()
                if digit in self.grasp_groups[side]
            }
            from scripts.g1d.unscrew_runtime.tabletop_screw import allowed_contact_pairs

            by_name = {collider["name"]: collider for collider in measured_world["colliders"]}
            pairs = allowed_contact_pairs(list(self.mapping["right"]), measured_world, self.mapping)
            self.intended_colliders = {
                (robot_root + "/" + name, by_name[collider]["name"][len("bottle") :])
                for name, collider in pairs
                if by_name[collider]["label"] == "bottle"
            }
            self.baseline = None
            self.right_tip_names = [
                next(
                    name
                    for name, group in self.mapping["right"].items()
                    if group == digit and name.endswith("_tip_sensor_frame")
                )
                for digit in ["thumb", "index"]
            ]
            self.previous_targets = {key: np.asarray(value).copy() for key, value in self.robot.hold.items()}

        def measure(self):
            frame = super().measure()
            raw = frame["raw"]
            raw["grasp_contact_groups"] = self.case.get("grasp_contact_groups", {})
            payload = self.contacts.sample()
            if self.baseline is None:
                self.baseline = copy.deepcopy(self.contacts.active)
            impulse, pair = cup_forbidden_impulse(
                payload["batches"],
                self.contacts.robot_paths,
                self.baseline,
                self.intended,
                intended_colliders=self.intended_colliders,
            )
            pairs = []
            body_paths = {self.obj.usd_prim_path + "/" + body: body for body in ["bottle", "cap"]}
            for row in self.contacts.active.values():
                values = np.asarray(row["impulses"], float).reshape(-1, 3)
                if np.linalg.norm(values, axis=1).sum() <= 1e-6:
                    continue
                for link, body in [(row["actor0"], row["actor1"]), (row["actor1"], row["actor0"])]:
                    if link in self.contacts.robot_paths and body in body_paths:
                        pairs.append((link, body_paths[body]))
            targets = self.previous_targets | self.robot.hold | raw["requested_action"]
            moving = moving_arm_sides(targets, self.previous_targets, {arm.arm_key for arm in self.robot.arms})
            if len(moving) > 1:
                raise ValueError("Screw phases must move one arm at a time")
            if moving:
                self.moving_side = next(iter(moving))
            self.previous_targets = {key: np.asarray(value).copy() for key, value in targets.items()}
            raw.update(
                hand_model=self.model,
                finger_link_mapping=self.mapping,
                robot_urdf_sha256=self.urdf_sha256,
                right_fingertip_positions_world_m=[raw["native_link_poses"][name][:3] for name in self.right_tip_names],
                gripper_pairs=pairs,
                max_forbidden_impulse=impulse,
                forbidden_link=pair,
                contact_sensor_error=payload["sensor_error"] or self.ledger.error,
                contact_reporting_seen=self.contacts.counter > 0
                and len(raw["substep_contacts"]) == round(1 / (30 * float(self.env.dt))),
                native_intended_collider_pairs=sorted(self.intended_colliders),
                native_contact_callback_count=len(payload["batches"]),
                native_contact_callbacks=payload,
                moving_side=self.moving_side,
                expected_physics_steps=round(1 / (30 * float(self.env.dt))),
            )
            if not raw["contact_reporting_seen"]:
                raw["contact_sensor_error"] = "No native contact callback coverage"
            return dict(**registered_metrics(raw, self.world["body_geometry"]), raw=raw)

        def close(self):
            self.contacts.close()
            self.ledger.close()

    return WujiScrewTelemetry(env, world)


class ScrewTask(BimanualScrewProbe):
    prop_label = "bottle"
    # Full-task motion is judged by the original native specification.
    # The separate contact probe has an extra 10 mm debugging cutoff.
    bottle_displacement_limit_m = None

    def __init__(self, env):
        if env.task_name != "g1d_bimanual_unscrew":
            raise ValueError("Original native screw TaskEnv required")
        super().__init__(env)
        # Preserve loaded acquisition, then require actual contact-event
        # continuity during stationary holds. The original screw judge retains
        # its independent positive-impulse hand and mechanism measurements.
        self.gate.held_contact_field = "contact_fingers"
        if self.model != "g1d_wuji_hand2_2" or self.case.get("cap_stop_after_bottle_hold"):
            raise ValueError("Complete Wuji 2.2 bilateral trajectory required")
        self.thread_position_gain = float(self.case.get("thread_position_gain", 1.5))
        self.thread_lead_rad = np.radians(float(self.case.get("thread_lead_deg", 10)))
        if (
            not np.isfinite([self.thread_position_gain, self.thread_lead_rad]).all()
            or min(self.thread_position_gain, self.thread_lead_rad) <= 0
        ):
            raise ValueError("Positive finite thread position gain and angular lead required")
        self.motion_time_scale = float(self.case.get("motion_time_scale", 1.0))
        self.thread_velocity_limit = float(self.case.get("thread_arm_velocity_limit", 0.8))
        self.thread_acceleration_limit = float(self.case.get("thread_arm_acceleration_limit", 1.5))
        self.command_velocity_limit = float(self.case.get("initial_arm_velocity_limit", 0.4))
        self.command_acceleration_limit = float(self.case.get("initial_arm_acceleration_limit", 0.6))
        if (
            not np.isfinite(
                [
                    self.motion_time_scale,
                    self.command_velocity_limit,
                    self.command_acceleration_limit,
                    self.thread_velocity_limit,
                    self.thread_acceleration_limit,
                ]
            ).all()
            or self.motion_time_scale <= 0
            or not 0 < self.command_velocity_limit <= 1.2
            or not 0 < self.command_acceleration_limit <= 4
            or not 0 < self.thread_velocity_limit <= 1.2
            or not 0 < self.thread_acceleration_limit <= 4
        ):
            raise ValueError("Reference timing must fit the frozen native motion QA bounds")
        self.native = env.ensure_measurements()
        if self.case.get("control_step_limit") == "unlimited":
            frozen_limit = self.native.judge.spec["max_steps"]
            self.native.judge.spec = dict(self.native.judge.spec, max_steps=int(env.step_lim))
            self.planning_reports["native_horizon"] = dict(
                mode="unlimited_debug",
                frozen_protocol_max_steps=frozen_limit,
                configured_max_steps=int(env.step_lim),
            )
        self.telemetry.intended_colliders = self.native.intended_colliders
        self.empty_cap_reset = False
        self.cap_carried = False
        self.cap_grasp_servo = None
        self.screw_new_side = None
        geometry = self.arm_mesh_guard.geometry
        table = self.arm_mesh_guard.scene_obstacles[0]
        self.screw_static_obstacles = [table] + [
            geometry.hull(collider["name"], collider["vertices"])
            for collider in env.unscrew_world["colliders"]
            if collider["label"] == "room"
        ]
        self.refresh_screw_geometry()

    def set_contact_scope(self, new_side=None):
        super().set_contact_scope(new_side)
        if hasattr(self, "screw_static_obstacles"):
            self.screw_new_side = new_side
            self.refresh_screw_geometry()

    def refresh_screw_geometry(self):
        from scripts.g1d.unscrew_runtime.tabletop_screw import allowed_contact_pairs

        guard, bodies = self.arm_mesh_guard, self.telemetry.bodies()
        geometry = guard.geometry
        pieces = []
        for collider in self.env.unscrew_world["colliders"]:
            name = collider.get("native_body")
            if name not in {"bottle", "cap"}:
                continue
            position, rotation = bodies[name]
            hull = geometry.hull(collider["name"], rotation.apply(collider["vertices_body_local"]) + position)
            hull["label"] = collider["label"]
            pieces.append(hull)
        # The cap wall sits only about 1.6 mm outside its mating bottle neck.
        # Check these assigned digits against the actual neighbouring bottle
        # hulls. Native bottle contacts remain forbidden by the original judge.
        geometry.pair_margins = getattr(geometry, "pair_margins", {}) | {
            frozenset((name, hull["name"])): 0.0
            for name, digit in self.telemetry.mapping["right"].items()
            if digit in self.grasp_groups["right"]
            for hull in pieces
            if hull["label"] == "bottle"
        }
        self.planning_reports["thread_assembly_clearance"] = dict(
            scope="planning_only_exact_nonpenetration",
            pairs="assigned_right_cap_digits_vs_original_bottle_hulls",
            native_forbidden_contacts_required=True,
        )
        eligible = [
            name
            for side, label in [("left", "bottle"), ("right", "target")]
            if label in self.gate.acquired or (side == self.screw_new_side and not self.empty_cap_reset)
            for name, digit in self.telemetry.mapping[side].items()
            if digit in self.grasp_groups[side]
        ]
        allowed = allowed_contact_pairs(eligible, self.env.unscrew_world, self.telemetry.mapping)
        # The native cap-contact scope follows the configured grasp digits.
        # Keep the original neck-contact rules from allowed_contact_pairs.
        allowed += [
            (name, hull["name"])
            for name in eligible
            if self.telemetry.mapping["right"].get(name) in self.grasp_groups["right"]
            for hull in pieces
            if hull["label"] == "cap"
        ]
        guard.scene_obstacles = tuple(
            self.screw_static_obstacles + [hull for hull in pieces if not self.cap_carried or hull["label"] != "cap"]
        )
        guard.scene_carried = ()
        if self.cap_carried:
            arm = self.arm_by_side["right"]
            point, hand_rotation = arm.pose()
            position, rotation = bodies["cap"]
            vertices = rotation.apply(self.env.unscrew_world["body_geometry"]["cap"]["points_body_local"]) + position
            cap = geometry.hull("cap", vertices)
            carried = dict(
                name="cap",
                anchor_link=arm.robot.ee_link_name,
                vertices_local=hand_rotation.inv().apply(cap["vertices"] - point).tolist(),
            )
            carried["support_contacts"] = {
                hull["name"]: dict(
                    initial_bottom_z=float(cap["lo"][2]),
                    until_bottom_z=float(hull["hi"][2] + 2 * geometry.margin + 1e-6),
                    initial_center_xy=cap["vertices"].mean(0)[:2].tolist(),
                )
                for hull in pieces
                if hull["label"] == "bottle" and geometry.overlap(cap, hull, 0.006)
            }
            guard.scene_carried = (carried,)
            allowed += [
                (name, "cap")
                for name, digit in self.telemetry.mapping["right"].items()
                if digit in self.grasp_groups["right"]
            ]
        guard.scene_allowed_pairs = tuple(allowed)

    def move(self, arm, point, rotation, hand, frames, phase):
        self.refresh_screw_geometry()
        frames = max(1, round(frames * self.motion_time_scale))
        yield from super().move(arm, point, rotation, hand, frames, phase)

    def check_held(self):
        super().check_held()
        if getattr(self, "empty_cap_reset", False) and self.telemetry.sample()["target"]["fingers"]:
            raise GraspFailure("right_cap_contact_during_empty_reset")
        self.maintain_grip_force()
        self.maintain_grip_force("right", "target", "cap_force_target_n")

    def maintain_grip_force(self, side="left", label="bottle", force_key="bottle_force_target_n"):
        body_name = "bottle" if side == "left" else "cap"
        target_force = float(self.case.get(force_key, 0.0))
        if not np.isfinite(target_force) or target_force < 0:
            raise ValueError("Finite nonnegative grip force target required")
        if target_force == 0 or label not in self.gate.acquired:
            return
        step = int(self.env.take_action_cnt[0])
        if getattr(self, side + "_grip_force_feedback_step", -1) == step:
            return
        self.telemetry.sample()
        payload = self.telemetry.native_payload
        expected = round(1 / (30 * float(self.env.dt)))
        if payload["sensor_error"] or len(payload["batches"]) != expected:
            raise GraspFailure(body_name + "_force_feedback_missing_native_samples")
        arm = self.arm_by_side[side]
        indices = self.grasp_closures[arm.arm_key].indices
        forces = dict.fromkeys(indices, 0.0)
        for batch in payload["batches"]:
            for contact in batch["contacts"]:
                for link, body in [(contact["actor0"], contact["actor1"]), (contact["actor1"], contact["actor0"])]:
                    if body != self.telemetry.paths[label] or not link.startswith(self.telemetry.robot_root + "/"):
                        continue
                    digit = self.telemetry.mapping[side].get(link.rsplit("/", 1)[-1])
                    if digit not in forces:
                        continue
                    impulses = np.asarray(contact["impulses"], float).reshape(-1, 3)
                    if not np.isfinite(impulses).all():
                        raise GraspFailure("nonfinite_native_" + body_name + "_grip_force")
                    forces[digit] += float(np.linalg.norm(impulses, axis=1).sum()) * 30
        target = self.grasp_hand[arm.arm_key].copy()
        closed = self.closed_by_side[side]
        override = self.case.get(body_name + "_force_closed_positions_rad")
        if override is not None:
            closed = np.asarray(override, float)
            limits = base.demo.as_np(
                arm.key.data.soft_joint_pos_limits[0, list(arm.robot.gripper_joint_indices)]
            ).reshape(-1, 2)
            if (
                closed.shape != target.shape
                or not np.isfinite(closed).all()
                or limits.shape != (len(target), 2)
                or np.any(closed < limits[:, 0])
                or np.any(closed > limits[:, 1])
            ):
                raise ValueError("Grip-force target must fit registered native finger joint bounds")
        balance = self.case.get("balance_grip_force", False)
        active_digits = set(self.case.get("grasp_contact_groups", {}).get(label, indices))
        if not active_digits or not active_digits <= set(indices):
            raise ValueError("Registered opposed digits required for grip-force balance")
        weakest_force = min(forces[digit] for digit in active_digits)
        advancing = []
        for digit, columns in indices.items():
            if balance and (digit not in active_digits or forces[digit] > weakest_force):
                continue
            if forces[digit] < target_force:
                target[columns] += np.clip(closed[columns] - target[columns], -0.001, 0.001)
                advancing.append(digit)
        self.grasp_hand[arm.arm_key] = target.copy()
        self.hand[arm.grip_key] = target.copy()
        setattr(self, side + "_grip_force_feedback_step", step)
        self.planning_reports[body_name + "_grip_force_feedback"] = dict(
            control_step=step,
            measured_force_n=forces,
            minimum_force_target_n=target_force,
            max_joint_increment_rad=0.001,
            balanced_force_feedback=bool(balance),
            advancing_digits=advancing,
            feedback_closed_positions_rad=closed.tolist(),
            native_substeps=len(payload["batches"]),
        )

    @property
    def grasp_validated(self):
        return bool(self.native.judge.success)

    def finish_check(self):
        self.native.update()
        if not self.native.judge.success:
            raise GraspFailure(
                "original_native_screw_judge_"
                + str(self.native.judge.result().get("failure_reason") or "not_successful")
            )

    def prepare_native_closure(self, arm, label, initial_cap_rotation):
        from scripts.dexhands.bench.contact_control import certified_contact_closure

        hand_position, hand_rotation = arm.pose()
        if label == "bottle" and self.case.get("retarget_bottle_at_contact", False):
            side = "left"
            source = self.proposals[side]["closed"]
            bottle_position, bottle_rotation = self.telemetry.bodies()["bottle"]
            points, normals = bottle_closure_targets(
                self.env.unscrew_world["colliders"],
                source,
                bottle_position,
                bottle_rotation,
                hand_position,
                hand_rotation,
            )
            report_key = "native_bottle_wall_closure"
            inset = float(self.case.get("bottle_closure_inset_m", 0.0))
        elif label == "target" and self.case.get("retarget_cap_at_first_contact", False):
            side = "right"
            source = self.proposals[side]["closed"]
            cap_position, cap_rotation = self.telemetry.bodies()["cap"]
            delta = (
                cap_rotation * initial_cap_rotation.inv()
                if initial_cap_rotation is not None
                else base.demo.Rotation.identity()
            )
            if self.case.get("retarget_cap_native_wall", False):
                points, normals = bottle_closure_targets(
                    self.env.unscrew_world["colliders"],
                    source,
                    cap_position,
                    cap_rotation,
                    hand_position,
                    hand_rotation,
                    body_label="cap",
                )
            else:
                points, normals = cap_closure_targets(
                    source, self.case["cap_grasp_frames"]["right"], delta, cap_position, hand_position, hand_rotation
                )
            report_key = "first_contact_cap_closure"
            inset = float(self.case.get("cap_closure_inset_m", 0.0))
        else:
            return
        self.refresh_screw_geometry()
        proposal = certified_contact_closure(self, arm, source, points, normals, report_key, inset)
        target = np.asarray(proposal["positions_rad"], float)
        self.closed_by_side[side] = target
        self.profile = self.profile._replace(closed=target)

    def grasp_command(self, arm, point, rotation, hand):
        if not arm.arm_key.startswith("right"):
            return self.command(arm, point, rotation, hand)
        from scripts.dexhands.bench.joint_segments import preview_motor_command

        cap_point, cap_rotation = self.telemetry.bodies()["cap"]
        if self.cap_grasp_servo is None:
            frame = getattr(self, "case", {}).get("cap_grasp_frames", {}).get("right", {})
            independent = frame.get("stop_on_first_contact", False) or frame.get("independent_contact_reference", False)
            contact_offset = cap_rotation.inv().apply(np.asarray(point) - cap_point) if independent else np.zeros(3)
            self.cap_grasp_servo = (np.asarray(point).copy(), rotation, cap_rotation.inv() * rotation, contact_offset)
        previous_point, previous_rotation, offset, contact_offset = self.cap_grasp_servo
        desired_point = np.asarray(cap_point) + cap_rotation.apply(contact_offset)
        delta = desired_point - previous_point
        distance = float(np.linalg.norm(delta))
        target_point = previous_point + delta * min(1.0, 0.001 / max(distance, 1e-12))
        desired_rotation = cap_rotation * offset
        turn = (desired_rotation * previous_rotation.inv()).as_rotvec()
        angle = float(np.linalg.norm(turn))
        target_rotation = base.demo.Rotation.from_rotvec(turn * min(1.0, 0.005 / max(angle, 1e-12))) * previous_rotation
        self.refresh_screw_geometry()
        planner = self.planners[arm.arm_key]
        # Re-solve the measured contact reference at its actual small lead.
        # General cached goals permit4mm/4degrees of error around a small cap.
        planner.preferred_seeds = []
        planner.previous_goal = arm.q().copy()
        planner.goal_cache.clear()
        target = arm.ik(target_point, target_rotation)
        action, trial = preview_motor_command(self, arm, target_point, target_rotation, hand, target)
        clear = self.arm_mesh_guard.certify_direct(arm, arm.q().copy(), action[arm.arm_key])
        self.planning_reports["measured_cap_grasp_servo"] = dict(
            measured_cap_world_m=np.asarray(cap_point).tolist(),
            target_world_m=target_point.tolist(),
            max_translation_per_control_m=0.001,
            max_rotation_per_control_rad=0.005,
            source_motor_sweep=self.arm_mesh_guard.report,
        )
        if not clear:
            raise GraspFailure("no_source_clear_cap_grasp_servo")
        for name in ["hold", "hand", "bias", "velocity"]:
            setattr(self, name, getattr(trial, name))
        self.cap_grasp_servo = (target_point, target_rotation, offset, contact_offset)
        return action

    def wait_for_grasp(self, arm, label, rotation, point, stage, frames=90):
        if stage != "grip":
            yield from super().wait_for_grasp(arm, label, rotation, point, stage, frames)
            return
        self.phase = "verify_grip_" + label
        side = "left" if arm.arm_key.startswith("left") else "right"
        closure = self.grasp_closures[arm.arm_key]
        for _ in range(frames):
            rows = self.telemetry.sample()
            if self.gate.sample(label, int(self.env.take_action_cnt[0]), rows[label], stage):
                return
            self.check_held()
            hand = closure.update(
                self.closed_by_side[side],
                self.hand[arm.grip_key],
                rows[label].get("contact_fingers", rows[label]["fingers"])
                if closure.balance_digits
                else rows[label]["fingers"],
                rows[label]["sensor_error"],
                measured=base.demo.as_np(arm.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)]),
                loaded_fingers=rows[label]["fingers"],
            )
            self.grasp_hand[arm.arm_key] = hand.copy()
            yield self.grasp_command(arm, point, rotation, hand)
        raise GraspFailure("native_grasp_not_confirmed_" + stage + "_" + label)

    def hold_native(self, frames, phase):
        self.phase = phase
        for _ in range(frames):
            self.check_held()
            if "target" in self.gate.acquired and not self.empty_cap_reset:
                arm = self.arm_by_side["right"]
                yield self.grasp_command(arm, arm.grasp_point(), arm.pose()[1], self.grasp_hand[arm.arm_key])
            else:
                yield {key: value.copy() for key, value in (self.hold | self.hand).items()}

    def open_cap(self, phase):
        self.cap_grasp_servo = None
        arm = self.arm_by_side["right"]
        self.gate.acquired.discard("target")
        self.gate.lifted.discard("target")
        self.gate.reference.pop("target", None)
        for stage in ["grip", "lift"]:
            self.gate.history.pop(("target", stage), None)
            self.gate.last_step.pop(("target", stage), None)
        self.grasp_hand.pop(arm.arm_key, None)
        self.phase = phase
        start = self.hand[arm.grip_key].copy()
        frames = max(1, round(30 * self.motion_time_scale))
        for index in range(frames):
            self.check_held()
            blend = (index + 1) / frames
            yield self.command(
                arm, arm.grasp_point(), arm.pose()[1], start + blend * (self.open_by_side["right"] - start)
            )
        yield from self.hold_native(5, phase + "_settle")
        if self.telemetry.sample()["target"]["fingers"]:
            raise GraspFailure("right_cap_contact_persists_after_open")
        self.empty_cap_reset = True
        self.cap_carried = False
        self.set_contact_scope()

    def close_cap(self, point, rotation):
        self.empty_cap_reset = False
        self.set_contact_scope("right")
        arm = self.arm_by_side["right"]
        self.phase = "right_cap_regrasp"
        self.prepare_native_closure(arm, "target", getattr(self, "initial_cap_reference_rotation", None))
        start = self.hand[arm.grip_key].copy()
        from scripts.dexhands.bench.contact_control import ContactClosure

        frame = self.case["cap_grasp_frames"]["right"]
        closure = ContactClosure(
            arm.robot.gripper_joints_name,
            preload_rad=frame.get("closure_preload_rad", 0.005),
            preload_by_digit_rad=frame.get("closure_preload_by_digit_rad"),
            confirmation_frames=1,
            recovery_step_rad=frame.get("closure_recovery_step_rad", 0.003),
            balance_digits=("thumb", "index"),
        )
        self.grasp_closures[arm.arm_key] = closure
        frames = max(1, round(60 * self.motion_time_scale))
        for index in range(frames):
            self.check_held()
            row = self.telemetry.sample()["target"]
            target = start + (index + 1) / frames * (self.closed_by_side["right"] - start)
            hand = closure.update(
                target,
                self.hand[arm.grip_key],
                row.get("contact_fingers", row["fingers"]),
                row["sensor_error"],
                measured=base.demo.as_np(arm.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)]),
                loaded_fingers=row["fingers"],
            )
            yield self.grasp_command(arm, point, rotation, hand)
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        yield from self.wait_for_grasp(arm, "target", rotation, point, "grip")

    def brake_thread_arm(self, arm, phase):
        from scripts.dexhands.bench.contact_control import tracking_bias
        from scripts.dexhands.bench.joint_segments import preview_motor_command

        self.phase = phase
        while np.max(np.abs(self.velocity[arm.arm_key])) > 1e-8:
            self.check_held()
            measured = arm.q().copy()
            next_bias = tracking_bias(self.bias[arm.arm_key], self.hold[arm.arm_key], measured)
            # FeedbackPour adds the updated bias. Cancel it here to request
            # zero reference velocity while retaining its acceleration ramp.
            target = self.hold[arm.arm_key] - next_bias
            action, trial = preview_motor_command(
                self, arm, arm.grasp_point(), arm.pose()[1], self.grasp_hand[arm.arm_key], target
            )
            self.refresh_screw_geometry()
            clear = self.arm_mesh_guard.certify_direct(arm, measured, action[arm.arm_key])
            self.planning_reports[phase] = dict(
                command_velocity_rad_s=trial.velocity[arm.arm_key].tolist(),
                acceleration_limit_rad_s2=self.command_acceleration_limit,
                source_motor_sweep=self.arm_mesh_guard.report,
            )
            if not clear:
                raise GraspFailure("no_source_clear_thread_braking_step")
            for name in ["hold", "hand", "bias", "velocity"]:
                setattr(self, name, getattr(trial, name))
            yield action

    def thread_stroke(self, arm, angle_rad, phase):
        """Lead the measured cap along its screw axis without joint-space chords."""
        from scripts.dexhands.bench.joint_segments import preview_motor_command
        from scripts.g1d.unscrew_runtime.tabletop_planner import axial_orbit

        self.phase = phase
        obj = self.telemetry.obj
        before = float(obj.angle)
        bodies = self.telemetry.bodies()
        cap_point, cap_rotation = bodies["cap"]
        point_offset = cap_rotation.inv().apply(arm.grasp_point() - cap_point)
        rotation_offset = cap_rotation.inv() * arm.pose()[1]
        planner = self.planners[arm.arm_key]
        progress = []
        budget = max(0, int(self.env.step_lim) - int(self.env.take_action_cnt[0]))
        for index in range(budget):
            advanced = float(obj.angle) - before
            if (
                obj.release_events
                or float(obj.angle) + 1e-5 >= 4 * np.pi
                or advanced >= angle_rad - min(np.radians(0.25), angle_rad / 10)
            ):
                return
            self.check_held()
            progress.append(advanced)
            if len(progress) > 90 and progress[-1] - progress[-91] < np.radians(1):
                raise GraspFailure("native_thread_did_not_advance")
            bodies = self.telemetry.bodies()
            cap_point, cap_rotation = bodies["cap"]
            axis = bodies["bottle"][1].apply([0, 0, 1])
            maximum_lead = getattr(self, "thread_lead_rad", np.radians(10))
            # Maintain the bounded drive lead through the stroke. Completion
            # comes from measured cap rotation, including motor tracking lag.
            lead = maximum_lead * min(1, (index + 1) / 20)
            self.refresh_screw_geometry()
            measured = arm.q().copy()
            lower, upper, endpoint_filter = planner.lower.copy(), planner.upper.copy(), planner.solution_filter
            planner.lower, planner.upper = np.maximum(lower, measured - 0.35), np.minimum(upper, measured + 0.35)
            planner.solution_filter = None
            admitted = None
            try:
                for scale in [1, 0.5, 0.25, 0.125]:
                    turn = lead * scale
                    point, rotation = axial_orbit(
                        cap_point + cap_rotation.apply(point_offset),
                        cap_rotation * rotation_offset,
                        cap_point,
                        axis,
                        turn,
                        0.0027 * turn / (2 * np.pi),
                        1.0,
                    )
                    # A cached pose can differ by 4 mm / 4 degrees, enough to lose a cap.
                    planner.preferred_seeds = []
                    planner.previous_goal = measured.copy()
                    planner.goal_cache.clear()
                    target = planner.solve(point, rotation)
                    if target is None:
                        continue
                    action, trial = preview_motor_command(
                        self, arm, point, rotation, self.grasp_hand[arm.arm_key], target
                    )
                    if self.arm_mesh_guard.certify_direct(arm, measured, action[arm.arm_key]):
                        admitted = action, trial
                        break
            finally:
                planner.lower, planner.upper, planner.solution_filter = lower, upper, endpoint_filter
            self.planning_reports[phase + "_feedback"] = dict(
                frame=index,
                measured_thread_advance_rad=advanced,
                measured_cap_world_m=np.asarray(cap_point).tolist(),
                desired_world_m=point.tolist(),
                desired_lead_rad=turn,
                pose=planner.last_report,
                mesh=self.arm_mesh_guard.report,
            )
            if admitted is None:
                raise GraspFailure("no_certified_native_thread_step")
            action, trial = admitted
            for name in ["hold", "hand", "bias", "velocity"]:
                setattr(self, name, getattr(trial, name))
            yield action
        raise GraspFailure("native_control_budget_exhausted")

    def regrasp_cap(self, right, reset_rotation):
        cap = self.contact_centre("right")
        if self.case.get("in_place_reset", False):
            before = int(self.env.take_action_cnt[0])
            try:
                yield from self.move(
                    right, cap, reset_rotation, self.open_by_side["right"], 60, "right_empty_reset_in_place"
                )
            except RuntimeError as error:
                planning_failure = "segment_endpoint_unreachable_" in str(
                    error
                ) or "No source-mesh-clear arm path" in str(error)
                if int(self.env.take_action_cnt[0]) != before or not planning_failure:
                    raise
                self.planning_reports["empty_reset_strategy"] = dict(
                    strategy="raised_clearance", rejected_in_place_plan=str(error)
                )
            else:
                self.planning_reports["empty_reset_strategy"] = dict(strategy="in_place")
                yield from self.wait_pose(right, "target", cap, reset_rotation)
                yield from self.close_cap(self.contact_centre("right"), reset_rotation)
                return
        axis = self.telemetry.bodies()["bottle"][1].apply([0, 0, 1])
        yield from self.move(
            right,
            right.grasp_point() + axis * 0.04,
            right.pose()[1],
            self.open_by_side["right"],
            30,
            "right_empty_reset_clearance",
        )
        cap = self.contact_centre("right")
        yield from self.move(
            right,
            cap + axis * 0.04,
            reset_rotation,
            self.open_by_side["right"],
            60,
            "right_empty_reset_orientation",
        )
        yield from self.wait_pose(right, "target", cap + axis * 0.04, reset_rotation)
        yield from self.move(right, cap, reset_rotation, self.open_by_side["right"], 30, "right_return_to_cap")
        yield from self.wait_pose(right, "target", cap, reset_rotation)
        yield from self.close_cap(self.contact_centre("right"), reset_rotation)

    def replay_saved_actions(self, receipt):
        """Rerun a complete, independently audited source in the native task."""
        import h5py

        from scripts.dexhands.bench.native_trace_audit import audit

        directory = Path(receipt["directory"])
        result = json.loads((directory / "result.json").read_text())
        qa = json.loads((directory / "qa.json").read_text())
        frames = result.get("frames")
        if (
            result.get("native_task_success") is not True
            or qa.get("recording_integrity_passed") is not True
            or result.get("task") != self.env.task_name
            or result.get("embodiment") != self.model
            or type(frames) is not int
            or not 0 < frames <= self.native.judge.spec["max_steps"]
            or self.case.get("control_step_limit") == "unlimited"
            or result.get("action_dimension") != 54
        ):
            raise GraspFailure("exact_screw_replay_source_not_admitted")

        raw = directory / "episode_000000.hdf5"
        with raw.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != receipt["sha256"]:
            raise GraspFailure("exact_screw_replay_source_digest_mismatch")
        keys = base.state_keys(self.env)
        fields = (
            "task",
            "runtime_task",
            "embodiment",
            "scene",
            "env_cfg",
            "seed",
            "layout_sha256",
            "camera_config_sha256",
            "asset_urdf_sha256",
            "grasp_contact_groups",
            "auxiliary_action_keys",
        )
        with h5py.File(raw, "r") as data:
            case = json.loads(data["additional_info/case"][()])
            if any(case.get(field) != self.case.get(field) for field in fields):
                raise GraspFailure("exact_screw_replay_configuration_mismatch")
            commands = {key: data["action"][key + "s"][:] for key in keys}
            states = {key: data["state"][key + "s"][:] for key in keys}
        if sum(rows.shape[-1] for rows in commands.values()) != 54 or any(
            a.ndim != 2
            or a.shape[0] != frames
            or a.shape != states[key].shape
            or not np.isfinite(a).all()
            or not np.isfinite(states[key]).all()
            for key, a in commands.items()
        ):
            raise GraspFailure("exact_screw_replay_incomplete_motor_recording")

        source_audit = audit(directory, result)
        if source_audit.get("passed") is not True:
            raise GraspFailure("exact_screw_replay_source_contact_audit_failed: " + str(source_audit))
        self.phase = "exact_native_screw_action_replay"
        report = dict(source_hdf_sha256=digest, source_frames=frames, state_tolerance_rad=0.001)
        self.planning_reports["exact_screw_replay"] = report
        max_error = {key: 0.0 for key in keys}
        for step in range(frames):
            for key in keys:
                actual = np.asarray(self.replay_observed_state[key]).reshape(-1)
                if actual.shape != states[key][step].shape or not np.isfinite(actual).all():
                    raise GraspFailure("exact_screw_replay_invalid_live_state_" + key)
                error = float(np.max(np.abs(actual - states[key][step])))
                max_error[key] = max(max_error[key], error)
                report["max_state_error_rad"] = max_error
                if error > 0.001:
                    raise GraspFailure(f"exact_screw_replay_state_diverged_{step}_{key}")
            yield {key: values[step].copy() for key, values in commands.items()}
        self.finish_check()

    def actions(self):
        receipt = self.case.get("exact_screw_replay")
        if receipt:
            yield from self.replay_saved_actions(receipt)
            return
        maximum_stroke = float(self.case.get("thread_stroke_deg", 60))
        if not np.isfinite(maximum_stroke) or not 2 <= maximum_stroke <= 60:
            raise ValueError("Thread stroke must be finite and within 2 to 60 degrees")
        relative = self.case.get("cap_grasp_frames", {}).get("right", {}).get("object_relative_grasp_frame", False)
        self.initial_cap_reference_rotation = self.telemetry.bodies()["cap"][1] if relative else None
        yield from super().actions()
        right = self.arm_by_side["right"]
        reset_rotation = right.pose()[1]
        self.phase = "native_bimanual_hold_before_twist"
        yield from self.hold_native(15, self.phase)
        self.command_velocity_limit = self.thread_velocity_limit
        self.command_acceleration_limit = self.thread_acceleration_limit
        self.command_position_gain = self.thread_position_gain
        self.planning_reports["post_bimanual_motion_profile"] = dict(
            activated_at_control_step=int(self.env.take_action_cnt[0]),
            velocity_limit_rad_s=self.command_velocity_limit,
            acceleration_limit_rad_s2=self.command_acceleration_limit,
            position_gain=self.command_position_gain,
            angular_lead_deg=float(np.degrees(self.thread_lead_rad)),
        )
        for cycle in range(self.env.step_lim):
            obj = self.telemetry.obj
            if obj.release_events:
                break
            before = float(obj.angle)
            if before + 1e-5 >= 4 * np.pi:
                for _ in range(3):
                    axis = self.telemetry.bodies()["bottle"][1].apply([0, 0, 1])
                    yield from self.move(
                        right,
                        right.grasp_point() + axis * 0.001,
                        right.pose()[1],
                        self.grasp_hand[right.arm_key],
                        30,
                        "finish_native_thread_lift",
                    )
                    yield from self.hold_native(10, "measure_native_thread_end")
                    if obj.release_events:
                        break
                if not obj.release_events:
                    raise GraspFailure("native_thread_end_not_released_after_bounded_pull")
                break
            requested = min(maximum_stroke, max(2, 720 - np.degrees(before) + 2))
            before_controls = int(self.env.take_action_cnt[0])
            candidates = sorted({min(requested, stroke) for stroke in [60, 45, 30, 15, 5, 2]}, reverse=True)
            for degrees in candidates:
                try:
                    yield from self.thread_stroke(right, np.radians(degrees), "counterclockwise_thread_" + str(cycle))
                except RuntimeError as error:
                    planning_failure = "segment_endpoint_unreachable_" in str(
                        error
                    ) or "No source-mesh-clear arm path" in str(error)
                    if (
                        not planning_failure
                        or int(self.env.take_action_cnt[0]) != before_controls
                        or degrees == candidates[-1]
                    ):
                        raise
                    continue
                break
            yield from self.brake_thread_arm(right, "brake_thread_motion_" + str(cycle))
            yield from self.hold_native(5, "measure_thread_progress")
            if obj.release_events:
                break
            if float(obj.angle) + 1e-5 >= 4 * np.pi:
                continue
            if obj.angle - before < np.radians(1):
                raise GraspFailure("native_thread_did_not_advance")
            yield from self.open_cap("right_open_for_regrasp")
            yield from self.regrasp_cap(right, reset_rotation)
        if not self.telemetry.obj.release_events:
            raise GraspFailure("native_thread_end_not_reached")
        self.cap_carried = True
        yield from self.move(
            right,
            right.grasp_point() + [0, 0, 0.06],
            right.pose()[1],
            self.grasp_hand[right.arm_key],
            60,
            "separate_native_cap",
        )
        yield from self.hold_native(30, "verify_native_separation_and_body_stability")
        if np.linalg.norm(self.telemetry.bodies()["cap"][0] - self.telemetry.bodies()["rotor"][0]) < 0.03:
            raise GraspFailure("native_cap_separation_not_reached")
        zone, _ = self.layout.get_instance_pose(0, label="cap_zone")
        cap = self.telemetry.bodies()["cap"][0]
        destination = right.grasp_point() + base.demo.as_np(zone) + [0, 0, 0.035] - cap
        yield from self.move(
            right,
            destination + [0, 0, 0.04],
            right.pose()[1],
            self.grasp_hand[right.arm_key],
            90,
            "transfer_cap_above_zone",
        )
        yield from self.wait_pose(right, "target", destination + [0, 0, 0.04], right.pose()[1])
        yield from self.move(
            right, destination, right.pose()[1], self.grasp_hand[right.arm_key], 45, "lower_cap_into_zone"
        )
        yield from self.wait_pose(right, "target", destination, right.pose()[1])
        yield from self.open_cap("release_cap_in_zone")
        yield from self.move(
            right,
            right.grasp_point() + [0, 0, 0.06],
            right.pose()[1],
            self.open_by_side["right"],
            45,
            "right_retract_after_release",
        )
        yield from self.hold_native(90, "final_native_cap_settle")
        self.finish_check()


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = ScrewTask
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        output = Path(os.environ["ROBORSR_EPISODE_DIR"])
        telemetry = TASK_ENV.rsr_telemetry
        result_path = output / "result.json"
        if result_path.exists() and telemetry is not None:
            import shutil

            from scripts.g1d.unscrew_runtime.motion_quality import initial_cap_grasp_quality

            shutil.copyfile(telemetry.stream, output / "native_screw_measurements.jsonl")
            (output / "native_screw_world.json").write_text(json.dumps(TASK_ENV.unscrew_world))
            quality_frames = [
                dict(
                    step=frame["step"],
                    metrics=frame["metrics"],
                    native_link_poses=frame["metrics"]["raw"]["native_link_poses"],
                )
                for frame in telemetry.frames
            ]
            result = json.loads(result_path.read_text())
            result.update(
                validation_scope="original_native_complete_task_candidate",
                native_judgement=telemetry.judge.result(),
                native_cap_grasp_quality=initial_cap_grasp_quality(quality_frames),
                guarded_expert="wuji22_original_native_screw_judge",
                standard_qa_passed=False,
                collection_qualified=False,
            )
            replay = result.get("planning_reports", {}).get("exact_screw_replay")
            if replay:
                result.update(
                    validation_scope="exact_action_native_replay",
                    replay_source_sha256=replay["source_hdf_sha256"],
                )
            result_path.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.wuji22_unscrew",
    )
