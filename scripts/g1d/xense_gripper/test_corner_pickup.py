"""Corner acquisition retains inactive arms and measured jaw clearance."""

from types import SimpleNamespace

import numpy as np
import pytest

from scripts.g1d.xense_gripper.cloth_runtime import corner_pickup


class Arm:
    def __init__(self, side, initial):
        self.arm_key = side + "_arm_joint_state"
        self.grip_key = side + "_ee_joint_state"
        self.initial = np.asarray(initial, dtype=float)

    def q(self):
        return self.initial.copy()


def fixture(monkeypatch):
    monkeypatch.setattr(corner_pickup, "controls", lambda count: 4)
    arms = [Arm("left", [0, 0, 0]), Arm("right", [0.1, 0.2, 0.3])]
    env = SimpleNamespace(
        grasp=SimpleNamespace(hands=[0, 1], _openness=lambda hand: [0.1]),
        contact_grasp=SimpleNamespace(cap_open=[0.2, None]),
    )
    points = {arm: np.array([0.1, 0.2, 0.7]) for arm in arms}
    envelopes = {arm: SimpleNamespace(floor=lambda opening: 0.7 + opening) for arm in arms}
    return env, arms, points, envelopes


def test_active_corner_closes_without_retargeting_the_parked_arm(monkeypatch):
    env, arms, points, envelopes = fixture(monkeypatch)
    openings = dict(zip(arms, [0.18, 0.12]))
    rows = list(
        corner_pickup.close(
            env,
            arms,
            [arms[0]],
            openings,
            points,
            envelopes,
            lambda arm, point, seed: point,
            {"lift_joint_state": [0.153]},
        )
    )
    np.testing.assert_allclose([row[arms[0].grip_key][0] for row in rows], [0.12, 0.06, 0.015, 0.015])
    for row in rows:
        np.testing.assert_array_equal(row[arms[1].arm_key], arms[1].initial)
        assert row[arms[1].grip_key] == [0.12]
        assert row[arms[0].arm_key][2] == pytest.approx(0.9)
        assert row["lift_joint_state"] == [0.153]
    assert env.fold_phase == "second_close"
    assert openings == dict(zip(arms, [0.18, 0.12]))


def test_simultaneous_closure_keeps_the_existing_normalized_profile(monkeypatch):
    env, arms, points, envelopes = fixture(monkeypatch)
    openings = dict(zip(arms, [0.18, 0.18]))
    rows = list(corner_pickup.close(env, arms, arms, openings, points, envelopes, lambda arm, point, seed: point, {}))
    for index, row in enumerate(rows):
        expected = max(0.015, 0.18 * (1 - min((index + 1) / 3, 1)))
        assert row[arms[0].grip_key] == row[arms[1].grip_key] == [expected]
        assert row[arms[0].arm_key][2] >= row[arms[1].arm_key][2]
