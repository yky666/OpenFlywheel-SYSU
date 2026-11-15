"""Read native contact tensors after every physical step; never change dynamics.

The control-frame ledger retains all ten measurements, including transient
support or forbidden impacts that a sample at the end of a frame could miss.
"""

import copy

import numpy as np


class FolderSubstepContacts:
    def __init__(self, env):
        self.env = env
        self.source = env.rsr_contacts
        self.original_step = env.sim_step
        self.pending = []
        self.frozen_step = -2
        self.substeps = []
        self.local_error = None
        self.target_net_impulse = [0.0, 0.0, 0.0]
        self.robot_target_impulse = [0.0, 0.0, 0.0]
        self.expected = int(env.obs_manager.collect_interval)
        self.dt = float(env.dt)
        if self.expected != 10 or not np.isclose(self.dt, 1 / 300):
            raise ValueError("Unexpected tabletop physics/control clock")

    def __getattr__(self, name):
        return getattr(self.source, name)

    @property
    def error(self):
        return self.local_error or self.source.error

    def configure(self, env, label="folder"):
        import carb

        if carb.settings.get_settings().get_as_bool("/physics/disableContactProcessing"):
            raise RuntimeError("Native contact processing is disabled")
        self.source.configure(env, label)

        def step(*args, **kwargs):
            result = self.original_step(*args, **kwargs)
            self.source.sample()
            c = self.source
            self.pending.append(
                dict(
                    control_step=int(env.take_action_cnt[0]) - 1,
                    target_net_impulse=list(c.target_net_impulse),
                    robot_target_impulse=list(c.robot_target_impulse),
                    active_gripper_contacts=copy.deepcopy(c.phone_contacts()),
                    max_forbidden_impulse=c.max_forbidden_impulse,
                    target_max_impulse=c.phone_max_impulse,
                    contact_sensor_error=c.error,
                )
            )
            return result

        env.sim_step = step
        env.rsr_contacts = self
        env._rsr_folder_substeps = self

    def sample(self):
        step = int(self.env.take_action_cnt[0]) - 1
        if step < 0:
            return
        if step == self.frozen_step:
            if self.pending:
                self.local_error = "Contact substeps arrived after the control frame was frozen"
            return
        rows = self.pending
        self.pending = []
        self.frozen_step = step
        if len(rows) != self.expected or any(r["control_step"] != step for r in rows):
            self.local_error = "Missing, duplicated or cross-frame native contact substeps"
        self.substeps = [dict(physics_index=i, **r) for i, r in enumerate(rows)]
        self.target_net_impulse = (
            np.sum([r["target_net_impulse"] for r in rows], axis=0).tolist() if rows else [0.0, 0.0, 0.0]
        )
        self.robot_target_impulse = (
            np.sum([r["robot_target_impulse"] for r in rows], axis=0).tolist() if rows else [0.0, 0.0, 0.0]
        )

    def phone_contacts(self):
        return self.source.phone_contacts()

    def close(self):
        self.env.sim_step = self.original_step
        if self.env.rsr_contacts is self:
            self.env.rsr_contacts = self.source
