"""Right-hand folder return in each original fixed-base G1-D scene."""

import json
from pathlib import Path
import tempfile

from env.environment.task_env import TaskEnv
from env.reward_manager.reward_manager import RewardManager
from scripts.g1d.five_scene_tasks import scene_spec


class G1dFolderReturnCommon:
    folder_task = "g1d_folder_return"
    auxiliary_action_keys = ()

    def __init__(self, config, app, **kwargs):
        self.folder_scene = scene_spec(str(config.eval_cfg.get("config_name", "")))
        if str(config.eval_cfg.get("config_name", "")).startswith("aurora30_"):
            config.sim.dt = 1 / 300
            config.sim.render_interval = 10
            prior = json.loads(
                (Path(__file__).resolve().parents[3] / "scripts/g1d/folder_runtime/grasp_prior.json").read_text()
            )["embodiment_startup"]["g1d_aurora_lite_ws"]
            reference = scene_spec(prior["reference_scene"])
            robot = config.robot.robots[0]
            robot.default_root_pos[1] = (
                prior["root_y_m"] + self.folder_scene["object_shift"][1] - reference["object_shift"][1]
            )
            robot.init_joint_pos["Yaw_Joint"] = prior["waist_pitch_rad"]
        if int(config.sim.scene.num_envs) != 1:
            raise ValueError("Native folder contact audit requires one environment")
        self.rsr_telemetry = None
        self.folder_output = None
        super().__init__(config, app, **kwargs)
        self.step_lim = 3000
        self.reward_manager = RewardManager(self.num_envs)

    def _setup_scene(self, sim):
        import carb
        import omni.usd

        from scripts.g1d.folder_runtime.contacts import ContactReports

        super()._setup_scene(sim)
        carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
        self.rsr_contacts = ContactReports(omni.usd.get_context().get_stage())

    def _post_setup_scene(self, sim):
        super()._post_setup_scene(sim)
        self.reward_manager.initialize(self)
        self.reward_manager.func_parser.native_folder_success = lambda args: self.ensure_folder_measurements().update()
        original = self.take_action_batch

        def canonical(actions, env_idx_list=None):
            import numpy as np

            for action in actions:
                if any(
                    k in action and k not in self.auxiliary_action_keys
                    for k in ("base_velocity", "waist_joint_state", "lift_joint_state")
                ):
                    raise ValueError("Fixed-base folder task allows only sixteen arm/gripper commands")
            return original(
                [{k: np.asarray(v, dtype=np.float32).copy() for k, v in action.items()} for action in actions],
                env_idx_list=env_idx_list,
            )

        self.take_action_batch = canonical

    def ensure_folder_measurements(self):
        if self.rsr_telemetry is None:
            from scripts.g1d.folder_runtime.telemetry import FolderTelemetry

            cache = Path.cwd() / ".cache"
            cache.mkdir(exist_ok=True)
            self.folder_output = tempfile.mkdtemp(prefix="folder_", dir=cache)
            self.rsr_telemetry = FolderTelemetry(self, self.folder_scene["table_top_m"])
        return self.rsr_telemetry

    def reset(self, seed=None, options=None):
        if self.rsr_telemetry is not None:
            self.rsr_telemetry.contact.close()
        self.rsr_telemetry = None
        super().reset(seed=seed, options=options)
        self.reward_manager.reset()

    def soft_reset(self, seed=None, options=None):
        return self.reset(seed=seed, options=options)

    def run_reward(self):
        self.reward_manager.check([("native_folder_success", {})])

    def gen_instruction(self, env_idx):
        path = Path(__file__).resolve().parents[3] / "real2sim/tasks" / self.folder_task / "instructions.json"
        data = json.loads(path.read_text())
        return data["zh"] + data["en"]

    def close(self):
        if self.rsr_telemetry is not None:
            self.rsr_telemetry.contact.close()
        super().close()


class g1d_folder_return(G1dFolderReturnCommon, TaskEnv):
    pass
