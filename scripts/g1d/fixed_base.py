"""Dispatch only the fixed-base task's sixteen arm/gripper motor targets."""

import numpy as np

BODY_KEYS = frozenset(("base_velocity", "waist_joint_state", "lift_joint_state"))


def install(env):
    if getattr(env, "_fixed_base_dispatch_installed", False):
        return
    original = env.take_action_batch

    def dispatch(actions, env_idx_list=None):
        if any(BODY_KEYS.intersection(action) for action in actions):
            raise ValueError("Fixed-base task forbids chassis, waist and lift commands")
        canonical = [
            {key: np.asarray(value, dtype=np.float32).copy() for key, value in action.items()} for action in actions
        ]
        return original(canonical, env_idx_list=env_idx_list)

    env.take_action_batch = dispatch
    env._fixed_base_dispatch_installed = True
