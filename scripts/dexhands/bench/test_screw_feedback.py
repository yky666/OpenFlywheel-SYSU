"""Measured screw lookahead follows the material orbit and keeps its original pitch."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.wuji22_screw import screw_feedback_reference


def test_measured_angle_lead_preserves_native_orbit_and_rise():
    start = np.array([0.03, 0, 1.0])
    centre = np.array([0, 0, 1.0])
    measured = Rotation.from_euler("z", 40, degrees=True)
    point, rotation, progress = screw_feedback_reference(start, Rotation.identity(), centre, [0, 0, 2], measured, 2)
    assert progress == pytest.approx(40)
    np.testing.assert_allclose(point[:2], [0.03 * np.cos(np.radians(46)), 0.03 * np.sin(np.radians(46))], atol=1e-12)
    assert point[2] == pytest.approx(1 + 0.0027 * 46 / 360)
    assert rotation.as_euler("xyz", degrees=True)[2] == pytest.approx(46)


def test_lookahead_ramps_and_stops_at_quarter_turn():
    args = ([0.03, 0, 1], Rotation.identity(), [0, 0, 1], [0, 0, 1])
    _, first, _ = screw_feedback_reference(*args, Rotation.identity(), 1 / 30)
    assert first.as_euler("xyz", degrees=True)[2] == pytest.approx(0.2)
    _, last, _ = screw_feedback_reference(*args, Rotation.from_euler("z", 89, degrees=True), 4)
    assert last.as_euler("xyz", degrees=True)[2] == pytest.approx(90)


@pytest.mark.parametrize(
    "axis,time", [([0, 0, 0], 1), ([0, 0, float("nan")], 1), ([0, 0, 1], -1), ([0, 0, 1], float("inf"))]
)
def test_invalid_feedback_reference_rejected(axis, time):
    with pytest.raises(ValueError):
        screw_feedback_reference([0.03, 0, 1], Rotation.identity(), [0, 0, 1], axis, Rotation.identity(), time)


def test_feedback_refuses_uncertified_motor_command_and_restores_ik_bounds(monkeypatch):
    from types import SimpleNamespace

    from scripts.dexhands.bench import wuji22_screw as screw
    from scripts.dexhands.bench.grasp_gate import GraspFailure

    expert = screw.WujiScrew.__new__(screw.WujiScrew)
    arm = SimpleNamespace(
        arm_key="right",
        q=lambda: np.zeros(7),
        grasp_point=lambda: np.array([0.03, 0, 1]),
        pose=lambda: (np.zeros(3), Rotation.identity()),
    )
    planner = SimpleNamespace(
        lower=-np.ones(7),
        upper=np.ones(7),
        solution_filter="original",
        goal_cache={},
        solve=lambda *args: np.zeros(7),
        last_report={},
    )
    checked = []

    def certify(arm, start, goal):
        checked.append(goal.copy())
        return False

    expert.planners = {"right": planner}
    expert.arm_mesh_guard = SimpleNamespace(certify_direct=certify, report={})
    expert.native = SimpleNamespace(obj=SimpleNamespace(release_events=[]))
    expert.planning_reports = {}
    expert.check_held = lambda: None
    expert.refresh_guard = lambda arm: None
    monkeypatch.setattr(screw, "preview_motor_command", lambda *args: ({"right": np.ones(7) * 0.01}, None))
    with pytest.raises(GraspFailure, match="no_certified_screw_feedback_step"):
        next(expert.feedback_screw_turn(arm, np.array([0, 0, 1]), [0, 0, 1], np.zeros(20), 0))
    assert len(checked) == 4
    np.testing.assert_array_equal(planner.lower, -np.ones(7))
    np.testing.assert_array_equal(planner.upper, np.ones(7))
    assert planner.solution_filter == "original"
