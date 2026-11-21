"""Right-hand phone pick/place through the existing G1-D motor-action interface.

Only motor targets are yielded. The original platform scene, robot reset,
actuator profile and three camera mounts are used without substitution.
"""

import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.datagen.original_phone_geometry import cloud, resting_support, rotation
from scripts.datagen.original_phone_monitor import read_state
from scripts.g1d.scripted_demo import TOP_ROT, Limiter, Robot, as_np


def planning_rates(robot):
    """Allow conservative Aurora planning while retaining existing safety limits."""
    if getattr(robot, "asset_name", "g1d") != "g1d_aurora_lite_ws":
        return 0.6, 2.0
    velocity = float(os.environ.get("AURORA_PHONE_PLANNING_VELOCITY", "0.6"))
    acceleration = float(os.environ.get("AURORA_PHONE_PLANNING_ACCELERATION", "2.0"))
    if not np.isfinite([velocity, acceleration]).all() or not 0 < velocity <= 0.6 or not 0 < acceleration <= 2:
        raise ValueError("Aurora phone planning must stay within existing motor bounds")
    return velocity, acceleration


def preloaded_opening(finger_positions, robot, advance_m=0.0015):
    low, high = robot.gripper_scale
    sign = robot.gripper_move["sign"]
    pressed = float(np.asarray(finger_positions).mean()) - sign * advance_m
    opening = (pressed - low) / (high - low)
    if sign < 0:
        opening = 1 - opening
    return float(np.clip(opening, 0, 1))


def release_controls(start, goal, robot):
    from scripts.g1d.xense_gripper.timing import controls

    if robot.asset_name != "g1d":
        return controls(45, robot)
    stroke = abs(goal - start) * abs(robot.gripper_scale[1] - robot.gripper_scale[0])
    return max(2, int(np.ceil(1.875 * stroke * 30 / 0.064)) + 1)


class Expert:
    def __init__(self, env):
        self.env = env
        self.robot = Robot(env)
        self.arm = next(a for a in self.robot.arms if a.arm_key.startswith("right"))
        self.limit = Limiter(env)
        if self.arm.robot.asset_name == "g1d":
            from scripts.g1d.xense_gripper.timing import speed_scale

            self.limit.dq_max *= speed_scale(self.arm.robot.asset_name)
            if os.environ.get("DEX1_HARDWARE_LIMITS") == "1":
                bounds = as_np(self.arm.key.data.soft_joint_pos_limits[0, self.arm.cols]).reshape(-1, 2)
                self.limit.lim[self.arm.arm_key] = bounds + [0.025, -0.025]
        self.count = 0
        self.phase = "initializing"
        self.grip = 1.0
        self.initial_left = None
        self.root = Path(os.environ.get("ORIGINAL_PHONE_RUN", str(Path(__file__).resolve().parents[3])))
        self.monitor = env.phone_monitor
        from scripts.g1d.bounded_cup_expert import ContinuousArm, Safety

        original_arm = self.arm
        arm_type = ContinuousArm
        if original_arm.robot.asset_name == "g1d_aurora_lite_ws":
            from scripts.g1d.xense_gripper.expert import AuroraArm

            arm_type = AuroraArm
        self.arm = arm_type(env, original_arm.robot)
        self.robot.arms = [self.arm if arm.arm_key == original_arm.arm_key else arm for arm in self.robot.arms]
        self.safety = Safety(
            env,
            self.monitor.contacts,
            labels=("phone", "box", "cradle"),
            assignment={"phone": "right"},
            margin=0.002 if original_arm.robot.asset_name == "g1d_aurora_lite_ws" else 0.003,
        )
        env.original_phone_safety = self.safety
        for arm in self.robot.arms:
            r = arm.robot
            lo, hi = r.gripper_scale
            value = float(as_np(arm.key.data.joint_pos[0, list(r.gripper_joint_indices)]).mean())
            opening = (value - lo) / (hi - lo) if r.gripper_move["sign"] == 1 else (hi - value) / (hi - lo)
            self.robot.grip[arm.grip_key] = [float(np.clip(opening, 0, 1))]
            if arm.arm_key.startswith("left"):
                self.initial_left = self.robot.hold[arm.arm_key].copy()
        self.grip = self.robot.grip[self.arm.grip_key][0]

    def state(self):
        state = read_state(self.env)
        if state.get("sensor_error"):
            raise RuntimeError("Native sensor failed: " + str(state["sensor_error"]))
        if state.get("safety_violation"):
            raise RuntimeError("Measured safety violation: " + str(state["safety_violation"]))
        return state

    def report(self, **values):
        state = self.state()
        report = dict(
            phase=self.phase,
            step=self.count,
            phone_pose=np.asarray(state["phone_pose"]).tolist(),
            box_pose=np.asarray(state["box_pose"]).tolist(),
            held=bool(state["held"]),
            **values,
        )
        self.env.original_phone_expert_phase = self.phase
        p = self.root / "expert_phase.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=2) + "\n")
        tmp.replace(p)
        print("[original phone]", json.dumps(report), flush=True)

    def emit(self, action):
        if self.count >= 1450:
            raise RuntimeError("Expert exhausted the registered action budget")
        self.state()
        # Keep the idle arm and gripper at their original measured reset. Only
        # the right arm is passed through the existing standard joint limiter.
        active = {self.arm.arm_key: action[self.arm.arm_key], self.arm.grip_key: action[self.arm.grip_key]}
        bounded = self.limit(active)
        if self.phase == "initial_joint_margin_entry":
            # The measured reset is inside Safety's unchanged 0.025 rad margin.
            # Do not replace the certified gradual recovery with Limiter's
            # instantaneous 0.05 rad clamp. Normal commands keep that clamp.
            bounded[self.arm.arm_key] = np.asarray(active[self.arm.arm_key]).copy()
            self.limit.q[self.arm.arm_key] = bounded[self.arm.arm_key].copy()
        result = {k: np.asarray(v).copy() for k, v in (self.robot.hold | self.robot.grip).items()}
        result.update(bounded)
        result = self.safety.check(result)
        self.robot.hold[self.arm.arm_key] = np.asarray(result[self.arm.arm_key]).copy()
        self.robot.grip[self.arm.grip_key] = [float(result[self.arm.grip_key][0])]
        self.grip = float(result[self.arm.grip_key][0])
        self.count += 1
        before = int(self.env.take_action_cnt[0])
        try:
            yield result
        finally:
            if int(self.env.take_action_cnt[0]) > before:
                self.safety.observe()

    def hold(self, steps, phase, grip=None):
        from scripts.g1d.xense_gripper.timing import controls

        steps = controls(steps, self.arm.robot)
        self.phase = phase
        if grip is not None:
            self.robot.grip[self.arm.grip_key] = [float(grip)]
        for _ in range(steps):
            yield from self.emit(self.robot.hold | self.robot.grip)
        self.report()

    def move(self, point, hand, steps, phase, grip=None, tolerance=0.004, release_opening=None):
        self.phase = phase
        grip = self.grip if grip is None else float(grip)
        from scripts.g1d.unscrew_runtime.tabletop_planner import TabletopPlanner

        obstacles, carried = self.safety.planning_geometry()
        key = self.arm.key
        planning_velocity, planning_acceleration = planning_rates(self.arm.robot)
        planner = TabletopPlanner(
            self.safety.geometry,
            self.safety.previous,
            self.safety.root_pose(),
            "right",
            obstacles,
            carried=carried,
            wrist_caps=None,
            tool_link=self.arm.robot.ee_link_name,
            tcp_reach=float(self.arm.REACH[0]),
            velocity=planning_velocity,
            acceleration=planning_acceleration,
            native_limits=dict(zip(key.joint_names, as_np(key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist())),
        )
        # Plans must fit the same bounds applied by the final motor dispatcher.
        # Otherwise Limiter clips a certified endpoint after inverse kinematics.
        dispatch_bounds = self.limit.lim[self.arm.arm_key]
        planner.limits[:, 0] = np.maximum(planner.limits[:, 0], dispatch_bounds[:, 0] + 1e-6)
        planner.limits[:, 1] = np.minimum(planner.limits[:, 1], dispatch_bounds[:, 1] - 1e-6)
        planner.prev_velocity = self.safety.guard.prev_velocity[self.arm.arm_key].copy()
        joint_transfer = (
            phase in {"transfer", "align_above_box", "withdraw_clearance", "pinch_hover_shift"}
            and float(os.environ.get("ORIGINAL_PHONE_PINCH_OFFSET_M", "0")) != 0
        )
        if phase == "approach" or joint_transfer:
            from scripts.g1d.unscrew_runtime.tabletop_joint_entry import plan_joint_entry

            seed = np.array([planner.q[name] for name in planner.names])
            target, error = planner.chain.solve(
                seed,
                planner.br.inv().apply(np.asarray(point) - planner.bp),
                planner.br.inv() * hand,
                planner.limits[:, 0],
                planner.limits[:, 1],
                pad=planner.tcp_reach,
                restarts=True,
            )
            endpoint, rotation_goal = planner.tcp(target)
            reachable = (
                error <= 0.002
                and np.linalg.norm(endpoint - point) <= 0.002
                and (rotation_goal * hand.inv()).magnitude() <= np.deg2rad(2)
            )
            endpoint_joints = dict(planner.q)
            endpoint_joints.update(zip(planner.names, target))
            allowed = self.safety.allowed if joint_transfer else ()
            clear, why = planner.geometry.clear(
                endpoint_joints,
                self.safety.root_pose(),
                "right",
                obstacles,
                allowed_pairs=allowed,
                carried=carried,
            )
            if not reachable or not clear:
                from scripts.g1d.folder_runtime.prepare import alternate_entry_endpoint

                alternate = alternate_entry_endpoint(
                    planner,
                    np.asarray(point),
                    hand,
                    planner.q,
                    self.safety.root_pose(),
                    obstacles,
                    planner.tcp_reach,
                    allowed_pairs=allowed,
                )
                if alternate is None:
                    raise RuntimeError(f"Phone {phase} endpoint has no collision-free IK: {why}")
                target = alternate
            prior_path = os.environ.get("ORIGINAL_PHONE_ENTRY_PRIOR") if phase == "approach" else None
            plan = None
            if prior_path:
                import hashlib

                from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, certify_joint_path

                prior = json.loads(Path(prior_path).read_text())
                if (
                    prior["scene"] != self.env.phone_scene["canonical_env_cfg"]
                    or prior["joint_names"] != planner.names
                    or prior["urdf_sha256"] != hashlib.sha256(planner.geometry.urdf.read_bytes()).hexdigest()
                ):
                    raise ValueError("Phone entry prior belongs to another scene or robot")
                waypoints = [np.clip(q, planner.limits[:, 0], planner.limits[:, 1]) for q in prior["waypoints"]]
                try:
                    plan = certify_joint_path(planner, [*waypoints, target], planner.prev_velocity)
                    plan["source_prior"] = prior["source_attempt"]
                except JointEntryFailure as error:
                    self.report(entry_prior_rejection=str(error))
            if plan is None:
                plan = plan_joint_entry(
                    planner,
                    target,
                    previous_velocity=planner.prev_velocity,
                    allow_rrt=True,
                    allowed_pairs=self.safety.allowed if joint_transfer else (),
                )
        else:
            plan = planner.plan([(np.asarray(point), hand, steps)], allowed_pairs=self.safety.allowed)
        if release_opening is not None:
            closed = dict(planner.q)
            closed.update(zip(planner.names, plan["motor"][-1]))
            opened = dict(closed)
            r = self.arm.robot
            lo, hi = r.gripper_scale
            value = (
                lo + release_opening * (hi - lo) if r.gripper_move["sign"] == 1 else hi - release_opening * (hi - lo)
            )
            opened.update(
                zip(
                    [key.joint_names[i] for i in r.gripper_joint_indices],
                    [value, value * r.gripper_move["mimic"][1] + r.gripper_move["mimic"][2]],
                )
            )
            ok, why = self.safety.geometry.certify_segment(
                closed, opened, self.safety.root_pose(), "right", obstacles, self.safety.allowed, carried
            )
            if not ok:
                raise RuntimeError("Release opening geometry rejected: " + str(why))
        self.report(planned_controls=len(plan["motor"]))
        for target in plan["motor"]:
            self.robot.hold[self.arm.arm_key] = np.asarray(target).copy()
            self.robot.grip[self.arm.grip_key] = [grip]
            yield from self.emit(self.robot.hold | self.robot.grip)
        self.arm.previous_goal = np.asarray(plan["motor"][-1]).copy()
        for _ in range(25):
            error = float(np.linalg.norm(self.arm.grasp_point() - point))
            angle = float((self.arm.pose()[1] * hand.inv()).magnitude())
            if error <= tolerance and angle <= np.deg2rad(2):
                break
            yield from self.emit(self.robot.hold | self.robot.grip)
        error = float(np.linalg.norm(self.arm.grasp_point() - point))
        self.report(target=np.asarray(point).tolist(), tcp_error_m=error)
        if error > tolerance:
            raise RuntimeError("Measured waypoint was not reached: " + phase + " " + str(error))

    def vertical_centred(self, point, hand, phase, grip=None, release_opening=None):
        """Follow a rate-constrained continuous vertical leg, then verify centering."""
        steps = max(60, int(np.ceil(np.linalg.norm(self.arm.grasp_point() - point) / 0.001)))
        yield from self.move(point, hand, steps, phase, grip=grip, tolerance=0.0006, release_opening=release_opening)
        xy_error = float(np.linalg.norm(self.arm.grasp_point()[:2] - np.asarray(point)[:2]))
        angle = float((self.arm.pose()[1] * hand.inv()).magnitude())
        if xy_error > 0.0005 or angle > np.deg2rad(0.7):
            raise RuntimeError(f"{phase} final centering rejected: {xy_error=}, {angle=}")

    def clearance_move(self, point, hand, steps, phase, heights, **kwargs):
        """Choose a certified clearance before dispatch; never retry executed motion."""
        proposals = []
        for height in heights:
            before = int(self.env.take_action_cnt[0])
            try:
                yield from self.move(np.asarray(point) + [0, 0, float(height)], hand, steps, phase, **kwargs)
            except Exception as exc:
                if int(self.env.take_action_cnt[0]) != before:
                    raise
                proposals.append(dict(clearance_m=float(height), admitted=False, failure=repr(exc)))
                continue
            proposals.append(dict(clearance_m=float(height), admitted=True))
            self.report(clearance_proposals=proposals)
            return
        self.report(clearance_proposals=proposals)
        raise RuntimeError("No certified phone clearance for " + phase)

    def run(self):
        initial = self.safety.guard.prev[self.arm.arm_key].copy()
        limits = as_np(self.arm.key.data.soft_joint_pos_limits[0, self.arm.cols]).reshape(-1, 2)
        goal = np.clip(initial, *self.limit.lim[self.arm.arm_key].T)
        if np.max(np.abs(goal - initial)) * 30**2 > self.safety.guard.acceleration:
            from scripts.g1d.rate_bounds import margin_entry

            path = margin_entry(initial, limits)
            target = dict(self.safety.previous)
            target.update(zip([self.arm.key.joint_names[i] for i in self.arm.cols], path[-1]))
            obstacles, carried = self.safety.planning_geometry()
            ok, reason = self.safety.geometry.certify_segment(
                self.safety.previous,
                target,
                self.safety.root_pose(),
                "right",
                obstacles,
                self.safety.allowed,
                carried,
            )
            if not ok:
                raise RuntimeError("Initial joint margin entry rejected: " + str(reason))
            self.phase = "initial_joint_margin_entry"
            for joints in path:
                self.robot.hold[self.arm.arm_key] = joints
                yield from self.emit(self.robot.hold | self.robot.grip)
            self.report(initial_joint_margin_entry=True, controls=len(path))
        yield from self.hold(12, "initial_observation")
        state = self.state()
        phone = np.asarray(state["phone_pose"])
        points = cloud(np.asarray(self.monitor.phone["points_local"]), phone)
        bottom, top = float(points[:, 2].min()), float(points[:, 2].max())
        # The registered narrow cradle gives the pads clearance below a thin
        # phone. Compute the pinch height from actual phone geometry after reset.
        # Native Counter/School probes verified a higher real pinch, allowing
        # lower release without finger/rim interference and persistent rocking.
        canonical = self.env.phone_scene["canonical_env_cfg"]
        pinch_height = 0.023 if canonical in ("g1d_counter", "g1d_school") else 0.018
        if self.arm.robot.asset_name == "g1d_aurora_lite_ws":
            pinch_height = 0.027
        grasp = np.array([phone[0], phone[1], bottom + pinch_height])
        hand = rotation(phone[3:]) * TOP_ROT
        self.report(phone_bottom_m=bottom, phone_top_m=top, pinch_height_above_bottom_m=pinch_height)
        yield from self.clearance_move(grasp, hand, 180, "approach", (0.12, 0.10, 0.08, 0.06, 0.04), grip=1.0)
        offset = float(os.environ.get("ORIGINAL_PHONE_PINCH_OFFSET_M", "0"))
        local_points = np.asarray(self.monitor.phone["points_local"])
        if not np.isfinite(offset) or abs(offset) > min(0.05, np.ptp(local_points[:, 1]) / 2 - 0.02):
            raise ValueError("Phone pinch offset lies outside the measured long edge")
        if offset:
            shift = rotation(phone[3:]).apply([0, offset, 0])
            hover = self.arm.grasp_point() + shift
            yield from self.move(hover, hand, 80, "pinch_hover_shift", grip=1.0)
            grasp += shift
            self.report(pinch_long_edge_offset_m=offset)
        pinch_proposals = []
        for height in sorted({pinch_height, 0.023, 0.027, 0.031}):
            if height < pinch_height:
                continue
            candidate = grasp + [0, 0, height - pinch_height]
            before = int(self.env.take_action_cnt[0])
            try:
                yield from self.move(candidate, hand, 110, "descend", grip=1.0, tolerance=0.003)
            except Exception as error:
                if int(self.env.take_action_cnt[0]) != before:
                    raise
                pinch_proposals.append(dict(height_m=height, admitted=False, failure=repr(error)))
                self.report(pinch_height_proposals=pinch_proposals)
                continue
            pinch_proposals.append(dict(height_m=height, admitted=True))
            self.report(pinch_height_proposals=pinch_proposals, selected_pinch_height_m=height)
            break
        else:
            raise RuntimeError("No original-cradle pinch clears the registered finger collision geometry")
        self.phase = "close_grip"
        start = self.grip
        from scripts.g1d.xense_gripper.timing import controls

        for u in np.linspace(0, 1, controls(55, self.arm.robot)):
            s = u**3 * (10 + u * (-15 + 6 * u))
            self.robot.grip[self.arm.grip_key] = [float(start * (1 - s))]
            yield from self.emit(self.robot.hold | self.robot.grip)
            if self.state()["held"]:
                break
        # Small real motor-pressure advance, bounded by the measured jaw width.
        fingers = as_np(self.arm.key.data.joint_pos[0, list(self.arm.robot.gripper_joint_indices)])
        close = preloaded_opening(fingers, self.arm.robot)
        yield from self.hold(15, "pinch_settle", grip=close)
        if not self.state()["held"]:
            raise RuntimeError("No native bilateral phone contact; stop before lifting")
        initial = np.asarray(self.state()["phone_pose"]).copy()
        if offset:
            # First clear the cradle vertically, then remain on the reachable
            # grasp branch. The measured held-lift gate below requires 5 cm.
            lift_origin = self.arm.grasp_point().copy()
            yield from self.move(lift_origin + [0, 0, 0.018], hand, 60, "lift_clear_cradle")
            if canonical == "g1d_school":
                # A slight upward pitch relieves the saturated flat-wrist IK
                # branch and keeps the off-centre phone above the held-lift gate.
                lift_hand = Rotation.from_euler("x", 10, degrees=True) * hand
                yield from self.move(lift_origin + [0, 0, 0.07], lift_hand, 60, "lift")
            else:
                lift_height = 0.07 if canonical == "g1d_counter" else 0.06
                yield from self.move(lift_origin + [0, 0, lift_height], hand, 120, "lift")
        else:
            yield from self.move(self.arm.grasp_point() + [0, 0, 0.10], hand, 120, "lift")
        yield from self.hold(15, "lift_dwell")
        state = self.state()
        if not state["held"] or np.asarray(state["phone_pose"])[2] < initial[2] + 0.05:
            raise RuntimeError("Phone was not actually held and lifted")
        phone = np.asarray(state["phone_pose"])
        box = np.asarray(state["box_pose"])
        actual_hand = self.arm.pose()[1]
        offset = actual_hand.inv().apply(phone[:3] - self.arm.grasp_point())
        relative_rotation = actual_hand.inv() * rotation(phone[3:])
        reference = np.asarray(self.safety.reference["objects"]["phone"])
        inverse = rotation(reference[3:]).inv()
        physical_points = np.concatenate(
            [
                inverse.apply(np.asarray(c["vertices"]) - reference[:3])
                for c in self.safety.world["colliders"]
                if c["label"] == "phone"
            ]
        )
        lm = self.env.scene_manager.layout_manager
        obj = lm.get_scene_object(0, lm.get_instance_name(0, "phone"))
        native_com, _ = obj.get_com()
        native_com = as_np(native_com).reshape(3)
        support, proposal = resting_support(physical_points, center_of_mass=native_com)
        proposal["geometry_source"] = "actual native USD collision vertices"
        desired_phone = rotation(box[3:]) * Rotation.from_euler("z", -90, degrees=True) * support
        self.report(placement_support_proposal=proposal)
        desired_hand = desired_phone * relative_rotation.inv()
        local_points = desired_phone.apply(np.asarray(self.monitor.phone["points_local"]))
        floor = box[2] + float(self.monitor.box["floor_top_m"])
        # The fixed Dex1 fingertips extend below the held phone. Keep their
        # measured convex geometry clear of the floor, release inside the
        # cavity starting at 8 mm above it. The bounded geometry search selects
        # the lowest fully admissible release; final support gap stays <=1 mm.
        desired_centre = np.array([box[0], box[1], floor + 0.008 - local_points[:, 2].min()])
        if float(os.environ.get("ORIGINAL_PHONE_PINCH_OFFSET_M", "0")):
            # Three native releases drifted about 6 mm toward the box's -X wall.
            # Place 1.5 mm toward +X, within the measured complete opening clearance.
            desired_centre += rotation(box[3:]).apply([0.0015, 0, 0])
        place = desired_centre - desired_hand.apply(offset)
        yield from self.clearance_move(place, desired_hand, 150, "transfer", (0.12, 0.10, 0.08, 0.06, 0.04, 0.02))
        if not self.state()["held"]:
            raise RuntimeError("Measured grip lost during transfer")
        # Off-centre native grips can rotate within the jaws during transfer.
        # Correct that measured drift above the rim before planning insertion.
        for _ in range(2):
            state = self.state()
            phone = np.asarray(state["phone_pose"])
            angle = float(np.degrees((desired_phone * rotation(phone[3:]).inv()).magnitude()))
            if angle <= 3.0:
                break
            yield from self.hold(15, "transfer_settle")
            state = self.state()
            if not state["held"]:
                raise RuntimeError("Measured grip lost before above-box alignment")
            phone = np.asarray(state["phone_pose"])
            actual_hand = self.arm.pose()[1]
            offset = actual_hand.inv().apply(phone[:3] - self.arm.grasp_point())
            desired_hand = desired_phone * rotation(phone[3:]).inv() * actual_hand
            aligned_point = phone[:3] - desired_hand.apply(offset)
            # An off-centre grip changes the reachable wrist branch. Search
            # bounded above-rim heights before dispatching any correction.
            yield from self.clearance_move(
                aligned_point,
                desired_hand,
                60,
                "align_above_box",
                (0.0, 0.02, 0.04, 0.06, -0.02),
                tolerance=0.0006,
            )
        state = self.state()
        phone = np.asarray(state["phone_pose"])
        angle = float(np.degrees((desired_phone * rotation(phone[3:]).inv()).magnitude()))
        self.report(above_box_phone_alignment_error_deg=angle)
        if not state["held"]:
            raise RuntimeError("Measured grip lost during above-box alignment")
        actual_hand = self.arm.pose()[1]
        offset = actual_hand.inv().apply(phone[:3] - self.arm.grasp_point())
        desired_hand = desired_phone * rotation(phone[3:]).inv() * actual_hand
        place = desired_centre - desired_hand.apply(offset)
        release_opening = 0.90 if self.arm.robot.asset_name == "g1d" else 0.875
        proposals = []
        for release_height in np.arange(0.008, 0.0641, 0.004):
            candidate = place + [0, 0, float(release_height - 0.008)]
            before = int(self.env.take_action_cnt[0])
            try:
                yield from self.vertical_centred(
                    candidate, desired_hand, "insert_centred", release_opening=release_opening
                )
            except Exception as exc:
                if int(self.env.take_action_cnt[0]) != before:
                    raise  # Never retry an executed trajectory or hide a native failure.
                proposals.append(dict(height_m=float(release_height), admitted=False, failure=repr(exc)))
                self.report(release_height_proposals=proposals)
                continue
            proposals.append(dict(height_m=float(release_height), admitted=True))
            self.report(release_height_proposals=proposals, release_height_m=float(release_height))
            break
        else:
            raise RuntimeError("No bounded insertion and release sweep clears the original box")
        yield from self.hold(12, "insertion_dwell")
        # Preserve the insertion pose whose complete opening sweep was certified.
        # Final acceptance measures native floor contact, cavity margins and
        # released stability. A geometric pre-release support proposal alone
        # cannot decide whether the phone will settle onto its physical face.
        self.report(
            support_proposal_error_before_release_deg=float(
                np.degrees((desired_phone * rotation(np.asarray(self.state()["phone_pose"])[3:]).inv()).magnitude())
            )
        )
        self.phase = "release"
        start = self.grip
        for u in np.linspace(0, 1, release_controls(start, release_opening, self.arm.robot)):
            s = u**3 * (10 + u * (-15 + 6 * u))
            # Release inside the cavity with a smaller opening; fully open
            # above the rim after withdrawing. Actual contact determines release.
            self.robot.grip[self.arm.grip_key] = [float(start + (release_opening - start) * s)]
            yield from self.emit(self.robot.hold | self.robot.grip)
        for _ in range(20):
            if not self.state()["phone_robot_contact"]:
                break
            yield from self.emit(self.robot.hold | self.robot.grip)
        gripper_world, _ = self.safety.geometry.world(self.safety.previous, self.safety.root_pose())
        lowest_gripper_z = min(
            collider["lo"][2] for collider in gripper_world if collider["name"].startswith("right_dex1_")
        )
        rim_z = np.asarray(self.state()["box_pose"])[2] + float(self.monitor.box["rim_top_m"])
        withdraw_height = max(0.04, float(rim_z + 0.02 - lowest_gripper_z))
        self.report(withdraw_height_m=withdraw_height, gripper_bottom_before_withdraw_m=float(lowest_gripper_z))
        if float(os.environ.get("ORIGINAL_PHONE_PINCH_OFFSET_M", "0")):
            target = self.arm.grasp_point() + [0, 0, withdraw_height]
            proposals = []
            for angle in (0, 10, -10, 20, -20):
                before = int(self.env.take_action_cnt[0])
                try:
                    retreat_hand = Rotation.from_euler("x", angle, degrees=True) * desired_hand
                    yield from self.move(target, retreat_hand, 60, "withdraw_clearance", grip=0.875, tolerance=0.002)
                except Exception as error:
                    if int(self.env.take_action_cnt[0]) != before:
                        raise
                    proposals.append(dict(angle_deg=angle, admitted=False, failure=repr(error)))
                    self.report(withdrawal_proposals=proposals)
                    continue
                proposals.append(dict(angle_deg=angle, admitted=True))
                self.report(withdrawal_proposals=proposals)
                break
            else:
                raise RuntimeError("No bounded full-geometry withdrawal clears the box")
        else:
            yield from self.vertical_centred(
                self.arm.grasp_point() + [0, 0, 0.14], desired_hand, "withdraw_centred", grip=0.875
            )
        yield from self.hold(15, "open_above_rim", grip=1.0)
        yield from self.hold(300, "final_stability", grip=1.0)


def actions(env):
    expert = Expert(env)
    try:
        yield from expert.run()
    except Exception as exc:
        env.original_phone_expert_failure = repr(exc)
        print("[original phone failure]", repr(exc), flush=True)
        env.success[0] = False
        env.end_flag[0] = True
