"""G1-D folder insertion into the measured blue rack's middle slot."""

from pathlib import Path
import tempfile

from env.environment.task_env import TaskEnv
from task.RoboDojo.tasks.g1d_folder_return import G1dFolderReturnCommon


class g1d_folder_return_to_rack(G1dFolderReturnCommon, TaskEnv):
    folder_task = "g1d_folder_return_to_rack"
    auxiliary_action_keys = ("lift_joint_state",)

    def __init__(self, config, app, **kwargs):
        from scripts.g1d.rack_native import motion_profile

        parameters = motion_profile()
        if parameters.get("entry_waist_joint_state") is not None:
            self.auxiliary_action_keys = ("lift_joint_state", "waist_joint_state")
        if parameters.get("lift_assist_m", 0):
            from omegaconf import open_dict

            with open_dict(config.eval_cfg.observation.robot):
                config.eval_cfg.observation.robot.body_states = True
        super().__init__(config, app, **kwargs)

    def _post_setup_scene(self, sim):
        import carb

        # Isaac Sim 5.1's camera constructor checks this process-global setting.
        # The Core default of 125 Hz can outlive the registered 300/30 Hz clock.
        rendering_hz = round(1 / (sim.cfg.sim.dt * sim.cfg.sim.render_interval))
        carb.settings.get_settings().set_int("/app/runLoops/main/rateLimitFrequency", rendering_hz)
        super()._post_setup_scene(sim)

    def ensure_folder_measurements(self):
        if self.rsr_telemetry is None:
            from scripts.g1d.rack_native import RackTelemetry

            cache = Path.cwd() / ".cache"
            cache.mkdir(exist_ok=True)
            self.folder_output = tempfile.mkdtemp(prefix="folder_rack_", dir=cache)
            self.rsr_telemetry = RackTelemetry(self, self.folder_scene["table_top_m"])
        return self.rsr_telemetry
