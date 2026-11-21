"""Expose the measured-world expert as a standard, post-step checked iterator."""

import ast
import json
from pathlib import Path
import types

from .motion_quality import initial_cap_grasp_quality

METHODS = {"emit", "hold", "move", "free_approach", "grip", "close", "run", "run_side_grip", "dex1_startup_clearance"}


class SuspendActions(ast.NodeTransformer):
    def __init__(self, methods=None):
        self.count = 0
        self.methods = frozenset(METHODS if methods is None else methods)

    def visit_Expr(self, node):
        # The standard evaluator/recorder captures the post-action observation.
        # Legacy synchronous experts also call get_obs; retaining that call would
        # duplicate camera frames for one control action and distort video time.
        if (
            isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and isinstance(node.value.func.value, ast.Attribute)
            and isinstance(node.value.func.value.value, ast.Name)
            and node.value.func.value.value.id == "self"
            and node.value.func.value.attr == "env"
            and node.value.func.attr == "get_obs"
        ):
            return None
        return self.generic_visit(node)

    def visit_Call(self, node):
        node = self.generic_visit(node)
        f = node.func
        if (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Attribute)
            and isinstance(f.value.value, ast.Name)
            and f.value.value.id == "self"
            and f.value.attr == "env"
            and f.attr == "take_action"
        ):
            if len(node.args) != 1 or node.keywords:
                raise ValueError("Unexpected expert action signature")
            self.count += 1
            return ast.copy_location(ast.Yield(value=node.args[0]), node)
        if (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Name)
            and f.value.id == "self"
            and f.attr in self.methods
        ):
            return ast.copy_location(ast.YieldFrom(value=node), node)
        return node


def adapted():
    path = Path(__file__).with_name("tabletop_unscrew.py")
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DesktopScrew")
    found = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)} & METHODS
    if found != METHODS:
        raise ValueError("Expert structure changed")
    transform = SuspendActions()
    for i, method in enumerate(cls.body):
        if isinstance(method, ast.FunctionDef) and method.name in METHODS:
            cls.body[i] = transform.visit(method)
    if transform.count != 1:
        raise ValueError("Expected one native-action suspension point")
    module = types.ModuleType("scripts.g1d.unscrew_runtime._iterator")
    module.__file__ = str(path)
    module.__package__ = "scripts.g1d.unscrew_runtime"
    exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), module.__dict__)
    return module


class Episode:
    def __init__(self, env):
        env.ensure_measurements()
        env.rsr_telemetry.ledger.close()
        out = Path(env.unscrew_output) / "expert"
        out.mkdir()
        env.unscrew_output = out
        (out / "input_world.json").write_text(json.dumps(env.unscrew_world))
        import hashlib

        source = Path(__file__).with_name("priors") / (env.unscrew_scene + ".json")
        profile = json.loads(source.read_text())
        profile.update(
            env_cfg_type=env.unscrew_world["env_cfg_type"],
            world_sha256=hashlib.sha256((out / "input_world.json").read_bytes()).hexdigest(),
            prior_file_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        )
        (out / "motion_profile.json").write_text(json.dumps(profile))
        self.module = adapted()
        self.controller = self.module.DesktopScrew(env, out)
        self.generator = self.controller.run()
        self.env = env
        self.reject = None
        self.failure = None
        self.done = False
        self.pending = None

    def _advance(self):
        try:
            self.pending = next(self.generator)
        except (StopIteration, self.module.Finished):
            self.done = True
        except Exception as exc:
            self.failure = repr(exc)
            self.done = True
        if self.done:
            if not self.controller.t.judge.terminal:
                self.controller.t.judge.fail(self.failure or "expert_exhausted")
            self.env.success[0] = bool(self.controller.t.judge.success and self.failure is None)
            report = dict(self.summary(), judgement=self.controller.t.judge.result(), phase=self.controller.phase)
            (Path(self.env.unscrew_output) / "expert_frames.json").write_text(json.dumps(self.controller.frames))
            (Path(self.env.unscrew_output) / "expert_actions.json").write_text(json.dumps(self.controller.actions))
            (Path(self.env.unscrew_output) / "expert_result.json").write_text(json.dumps(report, indent=2))
            print("[unscrew expert]", json.dumps(report), flush=True)

    def actions(self):
        self._advance()
        while not self.done:
            yield self.pending

    def step(self):
        self._advance()
        return bool(
            self.done
            and not self.failure
            and self.controller.t.judge.success
            and initial_cap_grasp_quality(self.controller.frames)["passed"]
        )

    def privileged(self):
        import hashlib

        import numpy as np

        urdf = self.controller.g.urdf
        payload = dict(
            frames=self.controller.frames,
            geometry=self.env.unscrew_world["body_geometry"],
            room_colliders=[c for c in self.env.unscrew_world["colliders"] if c["label"] == "room"],
            robot_asset_name=self.controller.arms["right"].robot.asset_name,
            robot_urdf_sha256=hashlib.sha256(urdf.read_bytes()).hexdigest(),
            planning_wrist_clearance_m=getattr(self.controller.g, "wrist_margin", 0.003),
        )
        return dict(native_trace_json=np.frombuffer(json.dumps(payload).encode(), dtype=np.uint8))

    def summary(self):
        return dict(
            robot_asset_name=self.controller.arms["right"].robot.asset_name,
            expert_failure=self.failure,
            executed_steps=len(self.controller.frames),
            controller_step_budget=int(self.module.task_spec()["max_steps"]),
            controller_steps_remaining=max(0, int(self.module.task_spec()["max_steps"]) - len(self.controller.frames)),
            stopped_by_controller_budget=bool(self.failure and "controller_step_budget" in self.failure),
            last_phase=self.controller.phase,
            control_hz=30,
            control_time_origin="first motor command after reset",
            action_semantics="absolute arm joint targets in radians; each gripper opening normalized 0..1",
            native_link_pose_semantics="world position in metres; quaternion wxyz",
            mechanism_profile="nongfu_original_pitch_v1",
            source_asset="Articulation/plastic_bottle/00000",
            native_physical_success=bool(self.controller.t.judge.success and self.failure is None),
            native_cap_grasp_quality=initial_cap_grasp_quality(self.controller.frames),
            motion_quality="native safety and initial cap-grasp 5+/-1deg; replay qualification recorded separately",
        )


class ReplayEpisode(Episode):
    """Observe logged motor commands without ever advancing the expert generator."""

    def before_action(self, action):
        import numpy as np

        c = self.controller
        changed = []
        for side, arm in c.arms.items():
            if (
                np.max(np.abs(np.asarray(action[arm.arm_key]) - c.robot.hold[arm.arm_key])) > 1e-6
                or np.max(np.abs(np.asarray(action[arm.grip_key]) - c.robot.grip[arm.grip_key])) > 1e-6
            ):
                changed.append(side)
        if len(changed) > 1:
            raise ValueError("Recorded action moves both arms during a single-arm expert phase")
        if changed:
            c.t.moving_side = changed[0]
        # Validate the complete motor-target segment against the measured scene.
        before = c.joints()
        after = dict(before)
        for arm in c.robot.arms:
            after.update(zip(arm.robot.arm_joints_name, map(float, action[arm.arm_key])))
            r = arm.robot
            lo, hi = r.gripper_scale
            opening = float(np.asarray(action[arm.grip_key]).reshape(-1)[0])
            value = lo + opening * (hi - lo) if r.gripper_move["sign"] == 1 else hi - opening * (hi - lo)
            after.update(
                zip(
                    [c.key.joint_names[i] for i in r.gripper_joint_indices],
                    [value, value * r.gripper_move["mimic"][1] + r.gripper_move["mimic"][2]],
                )
            )
        ok, why = c.g.certify_segment(before, after, c.base(), c.t.moving_side, c.obstacles(), c.allowed())
        if not ok:
            raise ValueError("Replay geometry rejected: " + str(why))
        c.guard.check(action, {a.arm_key: a.q() for a in c.robot.arms}, c.base(), geometry_clear=True)
        for arm in c.robot.arms:
            c.robot.hold[arm.arm_key] = np.asarray(action[arm.arm_key], float)
            c.robot.grip[arm.grip_key] = np.asarray(action[arm.grip_key], float).tolist()

    def step(self):
        import numpy as np

        from scripts.g1d import scripted_demo as demo
        from scripts.g1d.unscrew_runtime.kinematics import Chain
        from scripts.g1d.unscrew_runtime.tabletop_room_clearance import measured_robot_meshes

        c = self.controller
        c.t.update()
        m = c.t.frames[-1]["metrics"]
        poses = {n: demo.as_np(c.key.data.body_link_pose_w[0, i]).tolist() for i, n in enumerate(c.key.body_names)}
        torso = np.asarray(poses["torso_link"])
        br = demo.from_wxyz(torso[3:])
        tracking = {}
        for side, arm in c.arms.items():
            chain = Chain(c.g.urdf, "torso_link", arm.robot.ee_link_name, arm.robot.arm_joints_name)
            fk = chain.fk(c.robot.hold[arm.arm_key])
            point = torso[:3] + br.apply(fk[:3, 3] + fk[:3, :3] @ arm.REACH)
            from scipy.spatial.transform import Rotation

            rotation = br * Rotation.from_matrix(fk[:3, :3])
            tracking[side] = dict(
                position_error_m=float(np.linalg.norm(arm.grasp_point() - point)),
                orientation_error_deg=float((arm.pose()[1] * rotation.inv()).magnitude() * 180 / np.pi),
            )
        clearance = c.room.check(measured_robot_meshes(c.g, poses))
        c.frames.append(
            dict(
                step=len(c.frames),
                control_time_s=(len(c.frames) + 1) / 30,
                phase="recorded_replay",
                moving_side=c.t.moving_side,
                native_link_poses=poses,
                base_pose=c.base(),
                joint_names=c.key.joint_names,
                joint_positions=demo.as_np(c.key.data.joint_pos[0]).tolist(),
                judgement=c.t.judge.result(),
                metrics=m,
                tracking=tracking,
            )
        )
        if (
            (c.t.judge.terminal and not c.t.judge.success)
            or not clearance["passed"]
            or any(m["safety"].values())
            or any(t["position_error_m"] > 0.002 or t["orientation_error_deg"] > 2 for t in tracking.values())
        ):
            self.failure = "replay_native_geometry_tracking_or_safety"
            self.env.success[0], self.env.end_flag[0] = False, True
        self.done = c.t.judge.terminal
        return bool(c.t.judge.success and self.failure is None and initial_cap_grasp_quality(c.frames)["passed"])

    def summary(self):
        return dict(super().summary(), replay_mode="logged actions only; expert generator never advanced")


def actions(env):
    episode = Episode(env)
    before = int(env.take_action_cnt[0])
    try:
        for action in episode.actions():
            before = int(env.take_action_cnt[0])
            yield action
            episode.step()
    finally:
        # The evaluator may break immediately on the post-action reward. Resume
        # that executed action once so final native checks and reports are kept.
        if not episode.done and int(env.take_action_cnt[0]) > before:
            episode.step()
        if not episode.controller.t.judge.success:
            env.success[0] = False
            env.end_flag[0] = True
