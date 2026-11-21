"""Suspend the source folder controller at each native motor command."""

import ast
import json
import os
from pathlib import Path
import types

from scripts.g1d.unscrew_runtime.expert import SuspendActions
from scripts.g1d.xense_gripper.timing import speed_scale

from .prepare import prepare, prepare_observer


def native_json(value):
    import numpy as np

    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def adapted():
    path = Path(__file__).with_name("controller.py")
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DesktopFolder")
    methods = {"emit", "hold", "move", "run", "align_before_close", "wait_for_stable_pinch", "transfer_to_goal"}
    transform = SuspendActions(methods)
    for i, method in enumerate(cls.body):
        if isinstance(method, ast.FunctionDef) and method.name in methods:
            cls.body[i] = transform.visit(method)
    if transform.count != 1:
        raise ValueError("Folder motor suspension count changed")
    module = types.ModuleType("scripts.g1d.folder_runtime._iterator")
    module.__file__ = str(path)
    module.__package__ = "scripts.g1d.folder_runtime"
    exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), module.__dict__)
    return module


class Episode:
    task = "g1d_folder_return"
    goal_label = "folder_home"

    def controller_module(self):
        return adapted()

    def __init__(self, env):
        env.ensure_folder_measurements()
        self.env = env
        self.out = Path(env.folder_output)
        self.module = self.controller_module()
        self.failure = None
        self.done = False
        self.reject = None
        try:
            prepare(env, self.out, goal_label=self.goal_label, top_edge_grasp=self.goal_label == "file_rack")
            self.controller = self.module.DesktopFolder(env, self.out)
            self.generator = self.controller.run()
        except Exception as exc:
            self.reject = repr(exc)
            (self.out / "expert_init_failure.json").write_text(
                json.dumps(dict(failure=self.reject, native_physical_success=False))
            )
            raise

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
            for name, value in [
                ("expert_frames.json", self.controller.frames),
                ("expert_actions.json", self.controller.actions),
                ("expert_result.json", self.summary()),
            ]:
                (self.out / name).write_text(json.dumps(value, indent=2) + "\n")

    def actions(self):
        self._advance()
        while not self.done:
            yield self.pending

    def step(self):
        self._advance()
        return bool(self.done and not self.failure and self.controller.t.judge.success)

    def privileged(self):
        import hashlib

        import numpy as np

        payload = dict(
            physical_speed_scale=speed_scale(self.controller.arm.robot.asset_name),
            frames=self.controller.frames,
            world=self.controller.world,
            profile=self.env.rsr_telemetry.profile,
            reset=self.controller.reset,
            robot_asset_name=self.controller.arm.robot.asset_name,
            robot_urdf_sha256=hashlib.sha256(self.controller.g.urdf.read_bytes()).hexdigest(),
            planning_wrist_clearance_m=getattr(self.controller.g, "wrist_margin", 0.003),
        )
        return dict(
            native_trace_json=np.frombuffer(json.dumps(payload, default=native_json).encode(), dtype=np.uint8),
            timestamps=np.arange(len(self.controller.frames)) / 30,
            measurement_timestamps=np.arange(1, len(self.controller.frames) + 1) / 30,
        )

    def summary(self):
        return dict(
            task=self.task,
            robot_asset_name=self.controller.arm.robot.asset_name,
            geometry_profile_id=self.env.rsr_telemetry.profile["id"],
            platform_scene=self.env.folder_scene["scene"],
            env_cfg=self.env.folder_scene["env_cfg"],
            executed_steps=len(self.controller.frames),
            control_hz=30,
            requested_physical_speed_scale=speed_scale(self.controller.arm.robot.asset_name),
            hardware_limits_profile=os.environ.get("DEX1_HARDWARE_LIMITS") == "1",
            control_time_origin="first recorded motor command after final reset",
            action_semantics="absolute arm joint targets in radians; gripper opening normalized0..1",
            state_semantics="measured arm joints and measured normalized gripper opening",
            expert_failure=self.failure,
            native_physical_success=bool(self.controller.t.judge.success),
            judgement=self.controller.t.judge.result(),
            dataset_qualified=False,
            model_closed_loop_evaluated=False,
        )


class ReplayEpisode(Episode):
    """Validate saved actions with the motor observer; never advance the expert run."""

    def __init__(self, env):
        env.ensure_folder_measurements()
        self.env = env
        self.out = Path(env.folder_output)
        self.module = self.controller_module()
        self.failure, self.reject, self.done = None, None, False
        if self.goal_label == "folder_home":
            prepare_observer(env, self.out)
        else:
            prepare_observer(env, self.out, goal_label=self.goal_label)
        self.controller = self.module.DesktopFolder(env, self.out)
        self.generator = None

    def before_action(self, action):
        import numpy as np

        c = self.controller
        if self.done:
            raise RuntimeError("Replay contains actions after terminal native judgement")
        for arm in c.robot.arms:
            if arm.arm_key != c.arm.arm_key and (
                np.max(np.abs(np.asarray(action[arm.arm_key]) - c.robot.hold[arm.arm_key])) > 1e-6
                or np.max(np.abs(np.asarray(action[arm.grip_key]) - c.robot.grip[arm.grip_key])) > 1e-6
            ):
                raise RuntimeError("Replay moved the non-task arm or gripper")
        held = bool(c.t.measure()["folder"]["held"])
        target = np.asarray(action[c.arm.arm_key], dtype=float)
        grip = float(np.asarray(action[c.arm.grip_key]).reshape(-1)[0])
        ok, why = c.g.certify_segment(
            c.joints(),
            c.command_joints(target, grip),
            c.base(),
            "right",
            c.obstacles(exclude=("folder",) if held else ()),
            c.allowed,
            c.carried(support=True) if held else (),
        )
        if not ok:
            raise RuntimeError("Recorded folder sweep rejected: " + str(why))
        self.observer = c.emit(target, grip, "recorded_replay", certified=True, carry=held)
        expected = next(self.observer)
        for key in expected:
            if not np.allclose(expected[key], action[key], rtol=0, atol=1e-6):
                raise RuntimeError("Saved action differs from the validated motor command")

    def step(self):
        try:
            next(self.observer)
            raise RuntimeError("Replay observer requested another motor command")
        except (StopIteration, self.module.Finished):
            pass
        except Exception as exc:
            self.failure = repr(exc)
            self.controller.t.judge.fail(self.failure)
            self.env.success[0], self.env.end_flag[0] = False, True
        self.done = self.controller.t.judge.terminal
        return bool(self.controller.t.judge.success and self.failure is None)

    def summary(self):
        return dict(super().summary(), replay_mode="logged actions only; no expert planning or run generator created")


def actions(env):
    episode = Episode(env)
    before = int(env.take_action_cnt[0])
    try:
        for action in episode.actions():
            before = int(env.take_action_cnt[0])
            yield action
            episode.step()
    finally:
        if not episode.done and int(env.take_action_cnt[0]) > before:
            episode.step()
        if not episode.controller.t.judge.success:
            env.success[0] = False
            env.end_flag[0] = True
