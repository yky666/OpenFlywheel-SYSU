"""Keep the registered cup expert's phases; solve continuous IK and gate every command.

No object/robot state writes. Source and receiver remain the registered assets;
the task's original 60%/90% reward and particle physics remain unchanged.
"""

import ast
import hashlib
import inspect
import json
import os
from pathlib import Path
import tempfile

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.five_scene_tasks import cup_air_goal_y, scene_spec
from scripts.g1d.folder_runtime.world import capture
from scripts.g1d.rate_bounds import float32_interior, interval
from scripts.g1d.unscrew_runtime.kinematics import Chain
from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry
from scripts.g1d.unscrew_runtime.tabletop_motion import TabletopMotionGuard
from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes


class ContinuousArm(demo.Arm):
    def ik(self, point, rotation):
        torso = demo.as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index("torso_link")])
        br = demo.from_wxyz(torso[3:])
        if not hasattr(self, "continuous_chain"):
            names = [self.key.joint_names[i] for i in self.cols]
            self.continuous_chain = Chain(
                Path(__file__).resolve().parents[2] / "Assets/Robots/g1d/g1d_dex1.urdf",
                "torso_link",
                self.robot.ee_link_name,
                names,
            )
            self.previous_goal = self.q().copy()
            self.previous_velocity = np.zeros_like(self.previous_goal)
        limits = demo.as_np(self.key.data.soft_joint_pos_limits[0, self.cols]).reshape(-1, 2) + [0.025, -0.025]
        caps = getattr(self, "wrist_caps", None)
        if caps is not None:
            for index, cap in zip((5, 6), caps):
                limits[index] = max(limits[index, 0], -cap), min(limits[index, 1], cap)
        # The delivered action is float32. Keep its rounded value inside the
        # original guard margin rather than relaxing that margin's comparison.
        limits = float32_interior(limits)
        dt = 1 / 30
        from scripts.g1d.xense_gripper.timing import speed_scale

        scale = speed_scale(self.robot.asset_name)
        lower, upper = interval(
            self.previous_goal, self.previous_velocity, limits, velocity=0.6 * scale, acceleration=2.0 * scale**2
        )
        if np.any(upper - lower <= 2e-7):
            raise RuntimeError("Continuous IK has no rate-constrained native joint interval")
        seed = self.previous_goal.copy()
        if getattr(self, "neutral_wrist", False):
            # URDF arm indices 4:7 are roll, pitch and yaw.
            seed[4:] = 0.0
        target, error = self.continuous_chain.solve(
            seed,
            br.inv().apply(np.asarray(point) - torso[:3] + self.origin),
            br.inv() * rotation,
            lower,
            upper,
            restarts=False,
        )
        fk = self.continuous_chain.fk(target)
        world = torso[:3] - self.origin + br.apply(fk[:3, 3] + fk[:3, :3] @ [0.12, 0, 0])
        angle = (br * Rotation.from_matrix(fk[:3, :3]) * rotation.inv()).magnitude()
        self.requested_point, self.requested_rotation = np.asarray(point).copy(), rotation
        self.endpoint_reached = bool(
            error <= 0.002 and np.linalg.norm(world - point) <= 0.002 and angle <= np.deg2rad(2)
        )
        if not self.endpoint_reached and not getattr(self, "rate_intermediate", False):
            raise RuntimeError("Continuous cup IK endpoint rejected")
        self.previous_velocity = (np.asarray(target) - self.previous_goal) / dt
        self.previous_goal = np.asarray(target).copy()
        return target


class Safety:
    def __init__(self, env, contacts, labels=("source_cup", "target_cup"), assignment=None, margin=0.003):
        self.env = env
        self.contacts = contacts
        self.robot = demo.Robot(env)
        self.key = self.robot.arms[0].key
        self.tool_links = {arm.arm_key.split("_")[0]: arm.robot.ee_link_name for arm in self.robot.arms}
        self.finger_prefixes = {
            side: tuple(f"{side}_dex1_finger_link_{index}" for index in (1, 2)) for side in ("left", "right")
        }
        urdf = Path(__file__).resolve().parents[2] / "Assets/Robots/g1d/g1d_dex1.urdf"
        contract = None
        if self.robot.arms[0].robot.asset_name == "g1d_aurora_lite_ws":
            from env.robot_manager.aurora_contract import planning_collision_contract, registered_tcp_offset

            urdf = urdf.parents[1] / "g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"
            contract = planning_collision_contract(urdf)
            self.finger_prefixes = {
                side: tuple(f"{side}_aurora_{pad}_gel_link" for pad in ("positive", "negative"))
                for side in ("left", "right")
            }
            for arm in self.robot.arms:
                arm.REACH = registered_tcp_offset(urdf, arm.arm_key.split("_")[0])
        self.geometry = RobotGeometry(urdf, margin=margin, physics_contract=contract)
        self.tracking_tolerance_m = float(os.environ.get("DEX1_DYNAMIC_TRACKING_M", "0.002"))
        if not np.isfinite(self.tracking_tolerance_m) or not 0 < self.tracking_tolerance_m <= 0.004:
            raise ValueError("Invalid dynamic TCP tracking tolerance")
        spec = scene_spec(str(env.eval_cfg.get("config_name", "")))
        self.world, self.reference = capture(env, labels, scene=spec)
        cache = Path.cwd() / ".cache"
        cache.mkdir(exist_ok=True)
        self.snapshot = Path(tempfile.mkdtemp(prefix="native_motion_", dir=cache))
        (self.snapshot / "input_world.json").write_text(json.dumps(self.world))
        (self.snapshot / "reference_reset.json").write_text(json.dumps(self.reference))
        self.lm = env.scene_manager.layout_manager
        q = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        self.previous = q
        self.initial_joints = {name: float(value) for name, value in q.items()}
        self.initial_velocity = demo.as_np(self.key.data.joint_vel[0]).tolist()
        self.initial_time = float(env.sim.sim.current_time)
        self.initial_control = int(env.take_action_cnt[0])
        self.last_observed_control = self.initial_control
        self.labels = tuple(labels)
        self.history = []
        self.pending_action = None
        self.failure = None
        self.native_limits = demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist()
        self.base = self.root_pose()
        home = {a.arm_key: a.q().copy() for a in self.robot.arms}
        limits = {
            a.arm_key: demo.as_np(self.key.data.soft_joint_pos_limits[0, a.cols]).reshape(-1, 2)
            for a in self.robot.arms
        }
        from scripts.g1d.xense_gripper.timing import speed_scale

        self.guard = TabletopMotionGuard(
            home, limits, tuple(home), self.base, speed_scale=speed_scale(self.robot.arms[0].robot.asset_name)
        )
        self.room = RoomClearance(self.geometry, self.world["colliders"])
        self.native_velocity = {a.arm_key: demo.as_np(self.key.data.joint_vel[0, a.cols]) for a in self.robot.arms}
        self.both_airborne_seen = False
        self.assignment = assignment or {
            label: ("left" if pose[0] < 0 else "right") for label, pose in self.reference["objects"].items()
        }
        if len(set(self.assignment.values())) != len(self.assignment):
            raise ValueError("Carried roles must use distinct arms")
        self.contact_paths = {
            label: self.lm.get_scene_object(0, self.lm.get_instance_name(0, label)).usd_prim_path
            for label in self.assignment
        }
        if assignment is not None:
            self.guard.active_arms = tuple(
                a.arm_key
                for a in self.robot.arms
                if any(a.arm_key.startswith(side) for side in self.assignment.values())
            )
        self.allowed = [
            (name, c["name"])
            for name, _, _, _ in self.geometry.colliders
            for c in self.world["colliders"]
            if c["label"] in self.assignment
            and any(name.startswith(prefix) for prefix in self.finger_prefixes[self.assignment[c["label"]]])
        ]

    def root_pose(self):
        return demo.as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index("AGV_link")])

    def pose(self, label):
        p, q = self.lm.get_instance_pose(0, label=label)
        return np.r_[demo.as_np(p), demo.as_np(q)]

    def held(self, label):
        path = self.contact_paths[label]
        side = self.assignment[label]
        links = set()
        for row in self.contacts.active.values():
            if path in (row["actor0"], row["actor1"]):
                links.update(x.split("/")[-1] for x in (row["actor0"], row["actor1"]))
        return all(any(name.startswith(prefix) for name in links) for prefix in self.finger_prefixes[side])

    def obstacles(self):
        result = []
        for c in self.world["colliders"]:
            v = np.asarray(c["vertices"])
            if c["label"] != "room":
                old = np.asarray(self.reference["objects"][c["label"]])
                new = self.pose(c["label"])
                v = demo.from_wxyz(new[3:]).apply(demo.from_wxyz(old[3:]).inv().apply(v - old[:3])) + new[:3]
            item = self.geometry.hull(c["name"], v)
            item["label"] = c["label"]
            result.append(item)
        return result

    def planning_geometry(self):
        obstacles = self.obstacles()
        carried = []
        held = {label for label in self.assignment if self.held(label)}
        for body in obstacles:
            if body["label"] not in held:
                continue
            side = self.assignment[body["label"]]
            if self.robot.arms[0].robot.asset_name == "g1d_aurora_lite_ws":
                arm = next(arm for arm in self.robot.arms if arm.arm_key.startswith(side))
                hp, hr = arm.pose()
            else:
                anchor = self.geometry.poses(self.previous, self.root_pose())[self.tool_links[side]]
                hp, hr = anchor[:3, 3], Rotation.from_matrix(anchor[:3, :3])
            support = {}
            phone_floor = None
            if self.env.task_name == "g1d_put_phone_into_the_box" and body["label"] == "phone":
                from scripts.datagen.original_phone_geometry import geometry_metrics, profiles

                _, box_profile = profiles()
                metrics = geometry_metrics(self.pose("phone"), self.pose("box"))
                if metrics["inside"] and metrics["box_tilt_degrees"] < 0.5 and metrics["floor_gap_m"] >= -0.0005:
                    phone_floor = box_profile["floor_collider"].removeprefix("/root")
            for c in obstacles:
                floor_contact = c["label"] == "box" and phone_floor and c["name"].endswith(phone_floor)
                if (c["label"] not in ("room", "cradle") and not floor_contact) or abs(
                    c["hi"][2] - body["lo"][2]
                ) > 0.006:
                    continue
                if self.geometry.overlap(body, c, 0.006):
                    support[c["name"]] = dict(
                        initial_bottom_z=float(body["lo"][2]),
                        until_bottom_z=float(c["hi"][2] + 2 * self.geometry.margin + 1e-6),
                        initial_center_xy=body["vertices"].mean(0)[:2].tolist(),
                    )
            carried.append(
                dict(
                    name=body["name"],
                    anchor_link=self.tool_links[side],
                    vertices_local=hr.inv().apply(body["vertices"] - hp).tolist(),
                    support_contacts=support,
                )
            )
        obstacles = [c for c in obstacles if c["label"] not in held]
        return obstacles, carried

    def check(self, action):
        if self.failure is not None:
            raise self.failure
        action = {k: np.asarray(v, dtype=np.float32) for k, v in action.items()}
        target = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        for arm in self.robot.arms:
            target.update(zip([self.key.joint_names[i] for i in arm.cols], map(float, action[arm.arm_key])))
            r = arm.robot
            g = float(action[arm.grip_key][0])
            from scripts.g1d.unscrew_runtime.robot import force_grasp_opening, planned_finger_positions

            if not np.isfinite(g) or not 0 <= g <= 1:
                raise RuntimeError("Invalid normalized cup gripper target")
            fingers = demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)])
            if self.env.task_name == "g1d_put_phone_into_the_box":
                g = force_grasp_opening(r, fingers, g)
                action[arm.grip_key] = np.asarray([g], dtype=np.float32)
            names = [self.key.joint_names[i] for i in r.gripper_joint_indices]
            positions = planned_finger_positions(r, fingers, g, compliant=True)
            fingers = demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)])
            coupling = getattr(r, "finger_coupling", None)
            if coupling:
                lag = float(fingers.min())
                positions = np.where(positions > lag, np.minimum(positions, lag + coupling), positions)
            target.update(zip(names, positions))
            self.previous.update(zip(names, fingers))
        obstacles, carried = self.planning_geometry()
        for side in ("left", "right"):
            ok, why = self.geometry.certify_segment(
                self.previous, target, self.root_pose(), side, obstacles, self.allowed, carried
            )
            if not ok:
                (self.snapshot / "rejected_geometry.json").write_text(
                    json.dumps(
                        dict(
                            reason=why,
                            dispatched=False,
                            control_step=int(self.env.take_action_cnt[0]),
                            object_poses={label: self.pose(label).tolist() for label in self.reference["objects"]},
                        ),
                        indent=2,
                    )
                )
                raise RuntimeError("Cup full sweep rejected: " + str(why))
        try:
            self.guard.check(action, {a.arm_key: a.q() for a in self.robot.arms}, self.root_pose(), geometry_clear=True)
        except Exception as exc:
            # Diagnostic only: reject before native dispatch, with the original
            # guard and its unchanged limits still authoritative.
            (self.snapshot / "rejected_action.json").write_text(
                json.dumps(
                    dict(
                        error=repr(exc),
                        dispatched=False,
                        control_step=int(self.env.take_action_cnt[0]),
                        requested={key: value.tolist() for key, value in action.items()},
                        guard_margin_rad=self.guard.margin,
                        guard_limits={key: np.asarray(value).tolist() for key, value in self.guard.limits.items()},
                        previous={key: value.tolist() for key, value in self.guard.prev.items()},
                    ),
                    indent=2,
                )
            )
            raise
        self.previous = target
        self.pending_action = {key: np.asarray(value, dtype=np.float32).tolist() for key, value in action.items()}
        return action

    def observe(self):
        if self.failure is not None:
            raise self.failure
        try:
            return self._observe()
        except Exception as exc:
            self.failure = exc
            self.env.success[0], self.env.end_flag[0] = False, True
            # Preserve the rejected native sample even when collect.py cannot
            # finalize a qualified HDF episode after an observer exception.
            (self.snapshot / "native_observation_failure.json").write_text(
                json.dumps(
                    dict(
                        failure=repr(exc),
                        control_step=int(self.env.take_action_cnt[0]),
                        motor_targets=self.pending_action,
                        actual_joints=demo.as_np(self.key.data.joint_pos[0]).tolist(),
                        joint_names=list(self.key.joint_names),
                        base_pose=self.root_pose().tolist(),
                        poses={label: self.pose(label).tolist() for label in self.labels},
                    ),
                    indent=2,
                )
            )
            raise

    def _observe(self):
        step = int(self.env.take_action_cnt[0])
        if step == self.last_observed_control:
            return
        if step != self.last_observed_control + 1 or self.pending_action is None:
            raise RuntimeError("Native motor observer missed a control action")
        self.contacts.sample()
        if self.contacts.error:
            raise RuntimeError(self.contacts.error)
        actual = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        obstacles = self.obstacles()
        base = self.root_pose()
        for side in ("left", "right"):
            ok, why = self.geometry.clear(actual, base, side, obstacles, self.allowed)
            if not ok:
                raise RuntimeError("Native cup geometry rejected: " + str(why))
        poses = {
            n: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist() for i, n in enumerate(self.key.body_names)
        }
        room = self.room.check(measured_robot_meshes(self.geometry, poses))
        if not room["passed"]:
            raise RuntimeError("Native whole-robot room clearance rejected")
        command_poses = self.geometry.poses(self.previous, base)
        for arm in self.robot.arms:
            velocity = demo.as_np(self.key.data.joint_vel[0, arm.cols])
            acceleration = (velocity - self.native_velocity[arm.arm_key]) * 30
            self.native_velocity[arm.arm_key] = velocity.copy()
            if abs(velocity).max() > self.guard.velocity or abs(acceleration).max() > self.guard.acceleration + 0.001:
                raise RuntimeError("Native cup joint motion limit violation")
            expected = command_poses[arm.robot.ee_link_name]
            goal = expected[:3, 3] + expected[:3, :3] @ arm.REACH
            hp, hr = arm.pose()
            position_error = float(np.linalg.norm(goal - arm.grasp_point()))
            angle_error = float((Rotation.from_matrix(expected[:3, :3]) * hr.inv()).magnitude())
            if position_error > self.tracking_tolerance_m or angle_error > np.deg2rad(2):
                raise RuntimeError(
                    "Native cup TCP tracking rejected: "
                    + str(
                        dict(
                            arm=arm.arm_key,
                            position_error_m=position_error,
                            angle_error_rad=angle_error,
                            position_limit_m=self.tracking_tolerance_m,
                        )
                    )
                )
        airborne = all(
            min(c["lo"][2] for c in obstacles if c["label"] == label) > self.world["table_top_m"] + 0.01
            for label in self.assignment
        )
        held = all(self.held(label) for label in self.assignment)
        self.both_airborne_seen |= airborne and held
        if len(self.assignment) == 2 and self.both_airborne_seen and not (airborne and held):
            raise RuntimeError("Both cups must remain genuinely held airborne")
        self.history.append(
            dict(
                control_step=step,
                physics_time_s=float(self.env.sim.sim.current_time),
                motor_targets=self.pending_action,
                command_joints={name: float(value) for name, value in self.previous.items()},
                joint_positions=demo.as_np(self.key.data.joint_pos[0]).tolist(),
                joint_velocities=demo.as_np(self.key.data.joint_vel[0]).tolist(),
                base_pose=base.tolist(),
                native_link_poses=poses,
                poses={label: self.pose(label).tolist() for label in self.labels},
            )
        )
        if len(self.history) % 30 == 0:
            (self.snapshot / "latest_native_state.json").write_text(json.dumps(self.history[-1]))
        self.last_observed_control = step
        self.pending_action = None

    def privileged(self):
        payload = dict(
            world=self.world,
            reference=self.reference,
            assignment=self.assignment,
            initial_joints=self.initial_joints,
            initial_velocity=self.initial_velocity,
            initial_time=self.initial_time,
            initial_control=self.initial_control,
            native_limits=self.native_limits,
            joint_names=list(self.key.joint_names),
            frames=self.history,
            robot_urdf_sha256=hashlib.sha256(self.geometry.urdf.read_bytes()).hexdigest(),
            planning_wrist_clearance_m=self.geometry.wrist_margin,
            requested_physical_speed_scale=self.guard.speed_scale,
            dynamic_tracking_tolerance_m=self.tracking_tolerance_m,
        )
        return dict(native_motion_trace_json=np.frombuffer(json.dumps(payload).encode(), dtype=np.uint8))


def retimed_expert(namespace):
    """Retain source phases and reward while reserving return time in actual controls."""
    tree = ast.parse(inspect.getsource(demo.cup_to_cup_actions))
    changed = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and ast.unparse(node) == "step < env.step_lim - returning":
            node.left = ast.parse("int(env.take_action_cnt[0])", mode="eval").body
            changed += 1
    if changed != 1:
        raise RuntimeError("Source cup control-budget contract changed")
    exec(compile(ast.fix_missing_locations(tree), "<retimed_registered_cup_expert>", "exec"), namespace)
    return namespace["cup_to_cup_actions"]


def unheld_waypoint_plan(arm, safety):
    """Recover a stalled local IK branch before either cup is grasped."""
    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import plan_joint_entry
    from scripts.g1d.unscrew_runtime.tabletop_planner import TabletopPlanner

    if any(safety.held(label) for label in safety.assignment):
        raise RuntimeError("Joint waypoint recovery requires both cups to be unheld")
    planner = TabletopPlanner(
        safety.geometry,
        safety.previous,
        safety.root_pose(),
        arm.arm_key.split("_")[0],
        safety.obstacles(),
        tool_link=arm.robot.ee_link_name,
        tcp_reach=float(arm.REACH[0]),
        wrist_caps=arm.wrist_caps,
        native_limits=dict(zip(arm.key.joint_names, safety.native_limits)),
        velocity=0.6,
        acceleration=2.0,
    )
    if hasattr(safety, "snapshot"):
        (safety.snapshot / "unheld_waypoint.json").write_text(
            json.dumps(
                dict(
                    arm=arm.arm_key,
                    target_m=arm.requested_point.tolist(),
                    target_rotation_xyzw=arm.requested_rotation.as_quat().tolist(),
                    wrist_caps=arm.wrist_caps,
                ),
                indent=2,
            )
        )
    seed = np.array([planner.q[name] for name in planner.names])
    target, error = planner.chain.solve(
        seed,
        planner.br.inv().apply(arm.requested_point - planner.bp),
        planner.br.inv() * arm.requested_rotation,
        planner.limits[:, 0],
        planner.limits[:, 1],
        pad=planner.tcp_reach,
    )
    position, rotation = planner.tcp(target)
    if (
        error > 0.002
        or np.linalg.norm(position - arm.requested_point) > 0.002
        or (rotation * arm.requested_rotation.inv()).magnitude() > np.deg2rad(2)
    ):
        from scripts.g1d.folder_runtime.prepare import alternate_entry_endpoint

        target = alternate_entry_endpoint(
            planner,
            arm.requested_point,
            arm.requested_rotation,
            safety.previous,
            safety.root_pose(),
            safety.obstacles(),
            planner.tcp_reach,
            safety.allowed,
            active_side=arm.arm_key.split("_")[0],
        )
        if target is None:
            raise RuntimeError("Global cup waypoint endpoint is unreachable")
    return plan_joint_entry(
        planner,
        target,
        previous_velocity=safety.guard.prev_velocity[arm.arm_key],
        allow_rrt=True,
        allowed_pairs=safety.allowed,
        require_nonsingular=False,
    )


def actions(env):
    import carb

    from scripts.datagen.original_phone_contacts import NativeContacts

    carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
    lm = env.scene_manager.layout_manager
    paths = [
        lm.get_scene_object(0, lm.get_instance_name(0, label)).usd_prim_path for label in ("source_cup", "target_cup")
    ]
    contacts = getattr(env, "cup_contacts", None)
    own = contacts is None
    if own:
        contacts = NativeContacts(env, *paths, "/no_cradle")
    cache = Path.cwd() / ".cache"
    cache.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="bounded_cup_", dir=cache))
    count = 0
    failure = None
    try:
        safety = env.bounded_cup_safety = Safety(env, contacts)

        def clear_palm_grasp(*args, **kwargs):
            point, hand, rim, radius, opening = demo.cup_grasp(*args, **kwargs)
            # Pinch a nearer chord of the cup, keeping the palm behind its rim.
            # Actual bilateral contact and carried geometry must still pass.
            label = kwargs.get("label", args[2] if len(args) > 2 else "cup")
            depth = (
                0.030 if safety.world["platform_scene"] == "real_scene2_counter" and label == "target_cup" else 0.020
            )
            retreat = hand.apply([depth, 0, 0])
            if (
                safety.world["platform_scene"] == "real_scene4_school"
                and safety.robot.arms[0].robot.asset_name == "g1d"
            ):
                # Backing off along the tilted tool also raised the pinch onto
                # the cup rim. Keep the original side-wall grip height here.
                retreat[2] = 0.0
            return point - retreat, hand, rim, radius, opening

        from scripts.g1d.xense_gripper.timing import speed_scale

        scale = speed_scale(safety.robot.arms[0].robot.asset_name)

        def slower_waypoints(start, rotation, keys):
            retimed = [(*key[:-1], max(1, int(np.ceil(int(key[-1]) * 2 / scale)))) for key in keys]
            return demo.waypoints(start, rotation, retimed)

        driving_arms = []

        class DrivingArm(ContinuousArm):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.rate_intermediate = True
                self.neutral_wrist = True
                hardware = self.robot.asset_name == "g1d" and os.environ.get("DEX1_HARDWARE_LIMITS") == "1"
                self.wrist_caps = None if hardware else (1.2, 1.1)
                driving_arms.append(self)

        namespace = dict(demo.cup_to_cup_actions.__globals__)
        namespace.update(
            Arm=DrivingArm,
            cup_grasp=clear_palm_grasp,
            waypoints=slower_waypoints,
            CUP_SPEED=0.002 * scale,
            C2C_MEET_Y=cup_air_goal_y(safety.base[1], demo.C2C_MEET_Y),
            C2C_DRY_RATE=np.deg2rad(1) * scale,
            C2C_TILT_RATE=np.deg2rad(0.5) * scale,
            RETURN_RATE=np.deg2rad(0.5) * scale,
            C2C_TILT=demo.C2C_TILT,
        )
        if safety.world["platform_scene"] == "real_scene2_counter":
            # Raise the source's planned pouring arc above the receiving palm.
            # These are motor waypoints, not changes to the 3 mm collision gate.
            namespace.update(BODY_CLEAR=demo.BODY_CLEAR + 0.020, LIP_CLEAR=demo.LIP_CLEAR + 0.020)
        expert = retimed_expert(namespace)
        before = int(env.take_action_cnt[0])
        pending = False

        def emit_checked(action):
            nonlocal before, pending, count
            action = safety.check(action)
            before = int(env.take_action_cnt[0])
            pending = True
            yield action
            safety.observe()
            pending = False
            count += 1

        for action in expert(env, pour_share=0.65):
            yield from emit_checked(action)
            for _ in range(60):
                if all(arm.endpoint_reached for arm in driving_arms):
                    break
                action = dict(action)
                for arm in driving_arms:
                    action[arm.arm_key] = arm.ik(arm.requested_point, arm.requested_rotation)
                yield from emit_checked(action)
            if not all(arm.endpoint_reached for arm in driving_arms) and not any(
                safety.held(label) for label in safety.assignment
            ):
                for arm in driving_arms:
                    if arm.endpoint_reached:
                        continue
                    recovery = unheld_waypoint_plan(arm, safety)
                    for target in recovery["motor"]:
                        action = dict(action)
                        action[arm.arm_key] = np.asarray(target)
                        yield from emit_checked(action)
                    arm.previous_goal = np.asarray(recovery["motor"][-1]).copy()
                    arm.previous_velocity = safety.guard.prev_velocity[arm.arm_key].copy()
                    arm.endpoint_reached = True
            if not all(arm.endpoint_reached for arm in driving_arms):
                raise RuntimeError(
                    "Cup reference waypoint cannot be reached within bounded retiming: "
                    + str(
                        [
                            dict(
                                arm=arm.arm_key,
                                target_m=arm.requested_point.tolist(),
                                target_rotation_xyzw=arm.requested_rotation.as_quat().tolist(),
                                measured_joints=arm.q().tolist(),
                                commanded_joints=arm.previous_goal.tolist(),
                            )
                            for arm in driving_arms
                            if not arm.endpoint_reached
                        ]
                    )
                )
    except Exception as exc:
        failure = repr(exc)
        env.success[0] = False
        env.end_flag[0] = True
        return
    finally:
        if "safety" in locals() and locals().get("pending", False) and int(env.take_action_cnt[0]) > before:
            try:
                safety.observe()
                count += 1
            except Exception as exc:
                failure = repr(exc)
                env.success[0] = False
                env.end_flag[0] = True
        env.cup_expert_failure = failure
        if own:
            contacts.close()
        (out / "expert_report.json").write_text(
            json.dumps(
                dict(
                    executed_controls=count,
                    expert_failure=failure,
                    physics_changed=os.environ.get("DEX1_HARDWARE_LIMITS") == "1",
                    requested_physical_speed_scale=scale if "scale" in locals() else 1.0,
                    original_fluid_thresholds_changed=False,
                    native_bimanual_hold_required=True,
                    control_budget=int(env.step_lim),
                    scope="continuous IK and full command sweeps; native task acceptance remains separate",
                ),
                indent=2,
            )
        )
