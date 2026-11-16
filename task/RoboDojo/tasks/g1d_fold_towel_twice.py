"""The registered two-corner, two-fold task with native particle-cloth state."""

import os
from pathlib import Path

import numpy as np

from env.environment.task_env import TaskEnv
from env.reward_manager.reward_manager import RewardManager
from scripts.g1d.xense_gripper.cloth_runtime.access import ClothAccess
from scripts.objects.towel_twofold import measure


class g1d_fold_towel_twice(TaskEnv):
    def __init__(self, config, app, **kwargs):
        self.grasp = None
        self.fold_phase, self.fold_hold, self._last_fold_step = "initial", 0, None
        super().__init__(config, app, **kwargs)
        self.reward_manager = RewardManager(self.num_envs)
        self.step_lim = 3600

    def _setup_scene(self, sim):
        import carb
        from isaacsim.core.utils.stage import get_current_stage

        from scripts.g1d.xense_gripper.cloth_runtime.native_proxy_boundary import prepare_fixtures

        super()._setup_scene(sim)
        assets = {robot.asset_name for robot in self.robot_manager.robot_list if robot.type == "target"}
        if len(assets) != 1:
            raise ValueError("The cloth task requires two arms from one registered body")
        os.environ["CLOTH_ROBOT_ASSET"] = assets.pop()
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
        prepare_fixtures(get_current_stage())

    def _post_setup_scene(self, sim):
        import omni.physx

        omni.physx.get_physx_interface().overwrite_gpu_setting(-1)
        super()._post_setup_scene(sim)
        self.reward_manager.initialize(self)
        self.reward_manager.func_parser.native_twofold_success = lambda args: self.evaluate_fold()

    def sim_step(self, render=True):
        if self.grasp is not None:
            self.grasp.update()
        super().sim_step(render=render)
        if self.grasp is not None:
            controller = getattr(self.grasp.update, "__self__", None)
            if hasattr(controller, "check_retention"):
                controller.check_retention()

    def reset(self, seed=None, options=None):
        self.fold_phase, self.fold_hold, self._last_fold_step = "initial", 0, None
        if self.grasp is not None:
            self.grasp.reset()
        super().reset(seed=seed, options=options)
        self.reward_manager.reset()
        self.grasp = ClothAccess(self)
        garment = self.grasp.view(0)[1]
        self.fold_rest = np.load(Path(garment.usd_path).parent / "mesh.npz")["points"]

    def evaluate_fold(self):
        step = (int(self.take_action_cnt[0]), self.fold_phase)
        if step == self._last_fold_step:
            return self.fold_hold >= 30
        self._last_fold_step = step
        nodes = self.grasp.nodes(0).detach().cpu().numpy()
        self.fold_metrics, valid = measure(self.fold_rest, nodes, getattr(self, "fold_target_signs", (1, 1)))
        valid = valid and self.fold_phase == "released" and not any(self.grasp.held_nodes(0))
        self.fold_hold = self.fold_hold + 1 if valid else 0
        return self.fold_hold >= 30

    def run_reward(self):
        self.reward_manager.check_single_env(
            0,
            [
                ("native_twofold_success", {}),
                self.reward_manager.is_all_gripper_open(open_threshold=0.8),
            ],
        )

    def gen_instruction(self, env_idx):
        return [
            "双臂分别抓住抹布近侧两角，先横向对折，再抓折后侧边两角纵向对折成四层，松手撤离。",
            "Grasp both near corners, fold the towel across once, grasp both corners of the folded side, fold it orthogonally into four layers, and release.",
        ]
