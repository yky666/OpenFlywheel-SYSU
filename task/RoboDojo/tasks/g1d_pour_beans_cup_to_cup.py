from env.environment.task_env import TaskEnv
from env.reward_manager.reward_manager import RewardManager

# The source cup is a sixth full of red beans (~55 ml); as in the real G1D-PourBeansPlus clips most of them go over:
POURED = 0.6  # at least 60% of the beans leave the source cup ...
IN_CUP = 0.9  # ... and 90% of what left it is in the target cup


class G1dPourBeansCupToCupCommon:
    """Unitree G1-D, both arms: each hand picks a clear plastic cup from the side, lifts it and the source cup's beans
    are poured into the target cup in mid-air (the real G1D-PourBeansPlus clips).

    Eval layouts come from scripts/g1d/build_asset.py (two_cups).
    """

    def __init__(self, config, app, **kwargs):
        self.cup_hold = None
        super().__init__(config, app, **kwargs)
        self.reward_manager = RewardManager(self.num_envs)
        self.step_lim = 600  # ~200 actions to pick and lift both cups, the rest to pour and come back upright

    def _setup_scene(self, sim):
        import carb

        super()._setup_scene(sim)
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)

    def _post_setup_scene(self, sim):
        super()._post_setup_scene(sim)
        self.reward_manager.initialize(self)

    def reset(self, seed=None, options=None):
        if self.cup_hold is not None:
            self.cup_hold.close()
        self.cup_hold = None
        super().reset(seed=seed, options=options)
        from scripts.g1d.cup_hold import NativeCupHold

        self.cup_hold = NativeCupHold(self, float(self.scene_manager.layout_manager.table_info[0]["height"]))
        self.reward_manager.reset()

    def pour_check(self):
        return self.reward_manager.is_A_fluid_in_B(
            "beans",
            "target_cup",
            percentage_threshold=IN_CUP,
            label_C="source_cup",
            B_buffer=0.0,
            C_buffer=0.0,
            B_z_threshold=0.001,
            C_residual_threshold=1 - POURED,
            ignore_scattered=True,
            scatter_connect_radius=0.012,  # ~2 bean spacings (5.6 mm)
            scatter_min_component_size=7,
            max_ignore_ratio=0.02,
        )

    def run_reward(self):
        self.reward_manager.func_parser.native_cup_hold = lambda args: bool(self.cup_hold and self.cup_hold.update())
        # checked each time the source cup comes back upright
        self.reward_manager.trigger_check(
            [("native_cup_hold", {}), self.reward_manager.is_axis_up(label="source_cup", axis=[0, 0, 1], threshold=30)],
            [self.pour_check()],
            trigger_mode="rising_edge",
        )

    def close(self):
        if self.cup_hold is not None:
            self.cup_hold.close()
            self.cup_hold = None
        super().close()

    def gen_instruction(self, env_idx):
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parents[3] / "real2sim/tasks/g1d_pour_beans_cup_to_cup/instructions.json"
        instructions = json.loads(path.read_text())
        return [sentence for language in ("zh", "en") for sentence in instructions.get(language, [])]


class g1d_pour_beans_cup_to_cup(G1dPourBeansCupToCupCommon, TaskEnv):
    pass
