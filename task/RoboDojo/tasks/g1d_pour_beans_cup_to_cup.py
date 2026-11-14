import json
from pathlib import Path

from env.environment.task_env import TaskEnv
from env.reward_manager.reward_manager import RewardManager
from scripts.g1d.five_scene_tasks import scene_spec
from scripts.g1d.fixed_base import install

# The source cup is a sixth full of red beans (~55 ml); as in the real G1D-PourBeansPlus clips most of them go over:
POURED = 0.6  # at least 60% of the beans leave the source cup ...
IN_CUP = 0.9  # ... and 90% of what left it is in the target cup


class G1dPourBeansCupToCupCommon:
    """Unitree G1-D, both arms: each hand picks a clear plastic cup from the side, lifts it and the source cup's beans
    are poured into the target cup in mid-air (the real G1D-PourBeansPlus clips).

    Eval layouts come from scripts/g1d/build_asset.py (two_cups).
    """

    def __init__(self, config, app, **kwargs):
        self.cup_scene = scene_spec(str(config.eval_cfg.get("config_name", "")))
        self.cup_hold = None
        if abs(float(config.sim.dt) - 1 / 600) > 1e-9:
            raise ValueError("Granular cup task requires its scene's 600 Hz beans_collect profile")
        super().__init__(config, app, **kwargs)
        self.reward_manager = RewardManager(self.num_envs)
        self.step_lim = 1500  # 20 s estimate plus 30 s margin for guarded entry, flow and upright return

    def _post_setup_scene(self, sim):
        super()._post_setup_scene(sim)
        self.reward_manager.initialize(self)
        install(self)

    def _setup_scene(self, sim):
        import carb

        super()._setup_scene(sim)
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)

    def reset(self, seed=None, options=None):
        if self.cup_hold is not None:
            self.cup_hold.close()
            self.cup_hold = None
        if hasattr(self, "bounded_cup_safety"):
            del self.bounded_cup_safety
        self.cup_expert_failure = None
        super().reset(seed=seed, options=options)
        from scripts.g1d.cup_hold import NativeCupHold

        self.cup_hold = NativeCupHold(self, self.cup_scene["table_top_m"])
        self.cup_contacts = self.cup_hold.contacts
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
        # The original 60%/90% check is eligible only while both cups are
        # actually held airborne, including during the upright return.
        # run_reward registers checks once, before control starts. Sample at
        # evaluation time, and sample first even while the source is tilted.
        self.reward_manager.func_parser.native_cup_hold = lambda args: bool(self.cup_hold and self.cup_hold.update())
        self.reward_manager.trigger_check(
            [("native_cup_hold", {}), self.reward_manager.is_axis_up(label="source_cup", axis=[0, 0, 1], threshold=30)],
            [self.pour_check()],
            trigger_mode="rising_edge",
        )

    def close(self):
        if self.cup_hold is not None:
            self.cup_hold.close()
        super().close()

    def gen_instruction(self, env_idx):
        path = Path(__file__).resolve().parents[3] / "real2sim/tasks/g1d_pour_beans_cup_to_cup/instructions.json"
        instructions = json.loads(path.read_text())
        return instructions["zh"] + instructions["en"]


class g1d_pour_beans_cup_to_cup(G1dPourBeansCupToCupCommon, TaskEnv):
    pass
