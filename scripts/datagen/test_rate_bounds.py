"""A fast target near a joint stop must brake without losing a feasible next step."""

import unittest

import numpy as np

from scripts.g1d.rate_bounds import braking_speed, interval


class BrakingIntervalTests(unittest.TestCase):
    def test_discrete_stop_includes_first_command(self):
        speed = float(braking_speed(0.001))
        self.assertLessEqual(speed / 30, 0.001 + 1e-12)
        self.assertLess(speed, 0.6)
        self.assertAlmostEqual(float(braking_speed(0)), 0)

    def test_repeated_boundary_seeking_remains_feasible_and_bounded(self):
        for sign in (-1, 1):
            with self.subTest(direction=sign):
                q, v = np.asarray([0.0]), np.asarray([0.0])
                limits = np.asarray([[-1.1, 1.2]])
                for _ in range(500):
                    lo, hi = interval(q, v, limits)
                    self.assertTrue(np.all(hi >= lo - 1e-12))
                    target = hi if sign > 0 else lo
                    new_v = (target - q) * 30
                    self.assertLessEqual(float(abs(new_v).max()), 0.6 + 1e-9)
                    self.assertLessEqual(float(abs(new_v - v).max()) * 30, 2 + 1e-8)
                    self.assertTrue(np.all(target >= limits[:, 0] - 1e-12))
                    self.assertTrue(np.all(target <= limits[:, 1] + 1e-12))
                    q, v = target, new_v
                self.assertLess(abs(float(q[0]) - (1.2 if sign > 0 else -1.1)), 1e-5)


def test_margin_entry_does_not_jump_at_loaded_reset():
    from scripts.g1d.rate_bounds import margin_entry

    initial = np.array([-1.00217795])
    limits = np.array([[-1.0472, 2.0944]])
    goal = np.clip(initial, limits[:, 0] + 0.05, limits[:, 1] - 0.05)
    assert np.max(np.abs(goal - initial)) * 900 > 4.0
    path = margin_entry(initial, limits)
    velocity = np.diff(np.vstack([initial, path, goal]), axis=0) * 30
    acceleration = np.diff(np.vstack([np.zeros_like(initial), velocity]), axis=0) * 30
    assert np.max(np.abs(velocity)) <= 0.6
    assert np.max(np.abs(acceleration)) <= 2.0
    assert np.all(path >= limits[:, 0] + 0.025)
    np.testing.assert_allclose(path[-1], goal)


def test_margin_entry_rejects_reset_outside_original_guard():
    import pytest

    from scripts.g1d.rate_bounds import margin_entry

    with pytest.raises(ValueError, match="existing guarded"):
        margin_entry(np.array([-1.04]), np.array([[-1.0472, 2.0944]]))


def test_float32_joint_margin_stays_inside_after_action_serialization():
    from scripts.g1d.rate_bounds import float32_interior

    bounds = np.array(
        [
            [-1.972221851348877 + 0.025, 1.972221851348877 - 0.025],
            [-1.0471999645233154 + 0.025, 2.0943996906280518 - 0.025],
        ]
    )
    assert np.any(bounds[:, 0].astype(np.float32).astype(float) < bounds[:, 0])
    interior = float32_interior(bounds)
    delivered = interior.astype(np.float32).astype(float)
    assert np.all(delivered[:, 0] > bounds[:, 0])
    assert np.all(delivered[:, 1] < bounds[:, 1])
    assert np.max(np.abs(delivered - bounds)) < 1e-6


def test_float32_joint_margin_rejects_unrepresentable_interval():
    import pytest

    from scripts.g1d.rate_bounds import float32_interior

    with pytest.raises(ValueError, match="representable"):
        float32_interior([[1.0, 1.0 + 1e-8]])
