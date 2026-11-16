"""Fixed-base, native-contact Nongfu bottle unscrewing and cap placement."""

import json
from pathlib import Path
import tempfile

import numpy as np

from env.environment.task_env import TaskEnv
from env.reward_manager.reward_manager import RewardManager

ROOT = Path(__file__).resolve().parents[3]
INSTRUCTIONS = json.loads((ROOT / "real2sim/tasks/g1d_bimanual_unscrew/instructions.json").read_text())


class G1dBimanualUnscrewCommon:
    def __init__(self, config, app, **kwargs):
        if int(config.sim.scene.num_envs) != 1:
            raise ValueError("Native screw task currently supports one fixed-base environment")
        self.step_lim = 5400  # 90 s estimate plus 90 s margin for repeated low-angle regrasping
        self.rsr_telemetry = None
        self.unscrew_world = None
        self.unscrew_action = {}
        self.unscrew_output = None
        from scripts.g1d.five_scene_tasks import scene_spec

        name = str(config.eval_cfg.get("config_name", ""))
        spec = scene_spec(name)
        self.unscrew_config = name
        self.unscrew_scene_id = spec["scene"]
        self.unscrew_scene = "counter" if spec["scene"] == "real_scene2_counter" else "office"
        self.unscrew_table_top = spec["table_top_m"]
        super().__init__(config, app, **kwargs)
        self.reward_manager = RewardManager(self.num_envs)

    def _setup_scene(self, sim):
        import carb
        import omni.usd
        from pxr import PhysxSchema, UsdPhysics

        super()._setup_scene(sim)
        self.physics_interface.overwrite_gpu_setting(0)
        stage = omni.usd.get_context().get_stage()
        for prim in stage.Traverse():
            if prim.IsA(UsdPhysics.Scene):
                PhysxSchema.PhysxSceneAPI.Apply(prim).CreateEnableGPUDynamicsAttr(False)
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
        from scripts.g1d.unscrew_runtime.contact import KeyContacts

        self.rsr_contacts = KeyContacts(stage)

    def _post_setup_scene(self, sim):
        super()._post_setup_scene(sim)
        self.reward_manager.initialize(self)
        self.reward_manager.func_parser.g1d_unscrew_success = lambda args: self._success()
        self.reward_manager.func_parser.g1d_unscrew_stage = lambda args: bool(
            self.rsr_telemetry and self.rsr_telemetry.judge.stage >= args["index"]
        )
        original_reset = self.robot_manager.set_robot_init_pose

        def restore_reset_pose(init_joints=None):
            original_reset(init_joints)
            # Reset-only state initialization avoids sweeping the arms through
            # the counter while they drive from the USD's imported zero pose.
            # The ordinary motor targets and all native dynamics remain intact.
            seen = set()
            for key in self.robot_manager.robot_key:
                if id(key) in seen:
                    continue
                seen.add(id(key))
                key.write_joint_state_to_sim(key.data.joint_pos_target.clone(), key.data.default_joint_vel.clone())
            if getattr(self, "unscrew_reset_contact_sampling", False):
                from scripts.g1d.unscrew_runtime.telemetry import configure_screw_contacts

                configure_screw_contacts(self, reset=True)

        self.robot_manager.set_robot_init_pose = restore_reset_pose
        original = self.take_action_batch

        def record(actions, env_idx_list=None):
            if actions:
                self.ensure_measurements()  # Subscribe before the first policy physics step.
            for action in actions:
                if any(k in action for k in ("base_velocity", "waist_joint_state", "lift_joint_state")):
                    raise ValueError("Fixed-base screw actions contain only the 16 arm/gripper channels")
            # Dispatch exactly the float32 commands stored by the standard recorder.
            # Rounding normalized gripper values after actuator conversion does not
            # commute with replaying a saved float32 normalized command.
            actions = [{k: np.asarray(v, dtype=np.float32).copy() for k, v in action.items()} for action in actions]
            if actions:
                self.unscrew_action = {k: v.copy() for k, v in actions[0].items()}
            return original(actions, env_idx_list=env_idx_list)

        self.take_action_batch = record

    def _clear_measurements(self):
        if self.rsr_telemetry is not None and hasattr(self.rsr_telemetry, "ledger"):
            self.rsr_telemetry.ledger.close()
        self.rsr_telemetry = None
        self.unscrew_world = None
        self.unscrew_action = {}
        self.unscrew_output = None

    def reset(self, seed=None, options=None):
        self._clear_measurements()
        if hasattr(self, "rsr_contacts"):
            self.rsr_contacts.view = None
        self.unscrew_reset_contact_sampling = True
        reset_samples = 0
        original_step = self.sim_step

        def sample_reset(*args, **kwargs):
            nonlocal reset_samples
            result = original_step(*args, **kwargs)
            contacts = getattr(self, "rsr_contacts", None)
            if contacts is not None:
                contacts.sample()
                reset_samples += int(contacts.view is not None)
            return result

        self.sim_step = sample_reset
        try:
            super().reset(seed=seed, options=options)
        finally:
            self.sim_step = original_step
            self.unscrew_reset_contact_sampling = False
        self.unscrew_contact_calibration = dict(
            physics_samples=reset_samples,
            reporting_seen=self.rsr_contacts.seen,
            sensor_error=self.rsr_contacts.error,
            max_target_impulse=self.rsr_contacts.target_max_impulse,
        )
        self.reward_manager.reset()

    def soft_reset(self, *args, **kwargs):
        self._clear_measurements()
        method = getattr(super(), "soft_reset", None)
        if method is not None:
            return method(*args, **kwargs)
        return self.reset(*args, **kwargs)

    def ensure_measurements(self):
        if self.rsr_telemetry is not None:
            return self.rsr_telemetry
        from scripts.g1d.unscrew_runtime.tabletop_unscrew import DesktopScrewTelemetry
        from scripts.g1d.unscrew_runtime.world import capture

        if self.unscrew_world is None:
            self.unscrew_world = capture(self)
        base = ROOT / ".cache/unscrew_episodes"
        base.mkdir(parents=True, exist_ok=True)
        self.unscrew_output = Path(tempfile.mkdtemp(dir=base))
        (self.unscrew_output / "input_world.json").write_text(json.dumps(self.unscrew_world))
        self.rsr_telemetry = DesktopScrewTelemetry(self, self.unscrew_world)
        return self.rsr_telemetry

    def _success(self):
        if not hasattr(self, "take_action_cnt"):
            return False
        telemetry = self.ensure_measurements()
        for key, values in self.unscrew_action.items():
            if key in telemetry.robot.hold:
                telemetry.robot.hold[key] = values
        # The task judge is native-measurement based even when no expert is running.
        success = bool(telemetry.update())
        if telemetry.judge.terminal and not success:
            self.end_flag[0] = True
        return success

    def run_reward(self):
        self.reward_manager.check([("g1d_unscrew_success", {})])

    def get_score(self):
        self.reward_manager.score(
            [[("g1d_unscrew_stage", {"index": i})] for i in range(1, 5)],
            [25, 50, 75, 100],
            score_mode="transition",
        )

    def gen_instruction(self, env_idx):
        return INSTRUCTIONS["zh"] + INSTRUCTIONS["en"]

    def close(self):
        self._clear_measurements()
        if hasattr(self, "rsr_contacts"):
            self.rsr_contacts.close_native()
        super().close()


class g1d_bimanual_unscrew(G1dBimanualUnscrewCommon, TaskEnv):
    pass
