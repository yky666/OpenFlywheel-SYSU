"""Registered right-hand phone-box task in the five original platform scenes."""

import json
from pathlib import Path

from env.environment.task_env import TaskEnv
from env.reward_manager.reward_manager import RewardManager
from scripts.datagen.original_phone_monitor import Monitor
from scripts.g1d.five_scene_tasks import scene_spec
from scripts.g1d.fixed_base import install


class PutPhoneIntoTheBoxCommon:
    def __init__(self, config, app, **kwargs):
        self.phone_scene = scene_spec(str(config.eval_cfg.get("config_name", "")))
        super().__init__(config, app, **kwargs)
        self.reward_manager = RewardManager(self.num_envs)
        self.step_lim = 1500
        self.phone_monitor = None

    def _setup_scene(self, sim):
        import carb

        # IsaacLab disables CPU contact processing when its context is created.
        # Restore native callback delivery after that creation; physics stays unchanged.
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
        super()._setup_scene(sim)

    def _post_setup_scene(self, sim):
        super()._post_setup_scene(sim)
        self.reward_manager.initialize(self)
        install(self)

    def reset(self, seed=None, options=None):
        import carb

        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
        if self.phone_monitor is not None:
            self.phone_monitor.close()
            self.phone_monitor = None
        if hasattr(self, "original_phone_safety"):
            del self.original_phone_safety
        super().reset(seed=seed, options=options)
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
        self.reward_manager.reset()
        if self.num_envs != 1:
            raise ValueError("Phone-box native-contact task requires exactly one environment")
        self.phone_monitor = Monitor(self)

    def soft_reset(self, seed=None, options=None):
        return self.reset(seed=seed, options=options)

    def run_reward(self):
        self.reward_manager.func_parser.original_phone_success = lambda args: float(
            self.phone_monitor is not None and self.phone_monitor.update()
        )
        self.reward_manager.check([("original_phone_success", {})])

    def gen_instruction(self, env_idx):
        path = Path(__file__).resolve().parents[3] / "real2sim/tasks/g1d_put_phone_into_the_box/instructions.json"
        data = json.loads(path.read_text())
        return list(data["zh"]) + list(data["en"])

    def close(self):
        if self.phone_monitor is not None:
            self.phone_monitor.close()
        super().close()


class g1d_put_phone_into_the_box(PutPhoneIntoTheBoxCommon, TaskEnv):
    pass
