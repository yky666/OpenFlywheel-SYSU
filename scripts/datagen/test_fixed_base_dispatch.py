"""Body rejection must happen before dispatching any action in the batch."""

from types import SimpleNamespace
import unittest

import numpy as np

from scripts.g1d.fixed_base import install


class FixedBaseDispatchTests(unittest.TestCase):
    def test_mixed_batch_rejected_before_any_native_dispatch(self):
        calls = []
        env = SimpleNamespace(take_action_batch=lambda *args, **kwargs: calls.append(args))
        install(env)
        for key in ("base_velocity", "waist_joint_state", "lift_joint_state"):
            with self.assertRaises(ValueError):
                env.take_action_batch([{"right_arm_joint_state": [0] * 7}, {key: [0]}])
        self.assertEqual(calls, [])

    def test_idempotent_float32_copy_and_environment_indices(self):
        calls = []
        env = SimpleNamespace(
            take_action_batch=lambda actions, env_idx_list=None: calls.append((actions, env_idx_list))
        )
        install(env)
        first = env.take_action_batch
        install(env)
        self.assertIs(env.take_action_batch, first)
        value = np.asarray([0.1] * 7, dtype=np.float64)
        env.take_action_batch([{"right_arm_joint_state": value}], env_idx_list=[2])
        delivered = calls[0][0][0]["right_arm_joint_state"]
        self.assertEqual(calls[0][1], [2])
        self.assertEqual(delivered.dtype, np.float32)
        self.assertFalse(np.shares_memory(value, delivered))
        np.testing.assert_array_equal(delivered, value.astype(np.float32))
