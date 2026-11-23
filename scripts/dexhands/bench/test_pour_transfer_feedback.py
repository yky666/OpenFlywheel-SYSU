"""Native transfer feedback must use the task predicate and never certify raw counts."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour


def test_transfer_diagnostics_keep_native_predicate_authoritative(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBORSR_EPISODE_DIR", str(tmp_path))
    expert = OpposedPinchPour.__new__(OpposedPinchPour)
    # Fluid origin and cup origins differ: counts must use the instance transform.
    beans = SimpleNamespace(
        init_pos=[1, 0, 0],
        init_ori=[1, 0, 0, 0],
        get_particle_positions=lambda: [np.array([[0, 0, 0.05], [0.2, 0, 0.05], [0.4, 0, 0.05]])],
    )
    expert.layout = SimpleNamespace(
        get_instance_name=lambda label, env_idx: label,
        get_scene_object=lambda inst_name, env_idx: beans,
        get_instance_pose=lambda inst_name, env_idx: ([1 if inst_name == "source_cup" else 1.2, 0, 0], [1, 0, 0, 0]),
        get_instance_bbox_vertices=lambda inst_name, env_idx: [[-0.04, -0.04, 0], [0.04, 0.04, 0.1]],
    )
    check = ("is_A_fluid_in_B", {"unchanged": True})
    manager = SimpleNamespace(check_once=Mock(return_value=False))
    expert.env = SimpleNamespace(reward_manager=manager, pour_check=lambda: check, take_action_cnt=[100])
    expert.telemetry = SimpleNamespace(sample=lambda: {"source_cup": {"upright_deg": 95}})
    expert.planning_reports = {}
    assert expert.record_bean_transfer("pour_hold") is False
    row = expert.planning_reports["bean_transfer"][0]
    assert [row[k] for k in ("total", "source_raw", "target_raw", "outside_raw")] == [3, 1, 1, 1]
    assert row["source_upright_deg"] == 95
    manager.check_once.assert_called_once_with(check, 0)
    manager.check_once.return_value = True
    assert expert.record_bean_transfer("returned_upright") is True
    assert len(expert.planning_reports["bean_transfer"]) == 2


def test_closure_cannot_omit_the_middle_digit_required_by_native_grasp():
    from copy import deepcopy

    import pytest

    from scripts.dexhands.bench.wuji22_pinch_pour import validate_cup_closure_groups

    digits = ["thumb", "index", "middle"]
    case = dict(
        cup_pinch_proposals={side: {"closed": {"contact_digits": digits}} for side in ("left", "right")},
        required_grasp_digits={label: digits for label in ("source_cup", "target_cup")},
        closure_target_digits={label: ["thumb", "index"] for label in ("source_cup", "target_cup")},
    )
    with pytest.raises(ValueError, match="source_cup"):
        validate_cup_closure_groups(case)
    case["closure_target_digits"]["source_cup"] = digits
    with pytest.raises(ValueError, match="target_cup"):
        validate_cup_closure_groups(case)
    case["closure_target_digits"]["target_cup"] = digits
    validate_cup_closure_groups(case)
    legacy = deepcopy(case)
    legacy["required_grasp_digits"] = {label: ["thumb", "index"] for label in ("source_cup", "target_cup")}
    legacy["closure_target_digits"] = deepcopy(legacy["required_grasp_digits"])
    validate_cup_closure_groups(legacy)


def test_no_early_contact_does_not_skip_enabled_measured_closure():
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.grasp_gate import GraspFailure

    for enabled in (False, True):
        expert = OpposedPinchPour.__new__(OpposedPinchPour)
        rotation = Rotation.identity()
        arm = SimpleNamespace(
            arm_key="left",
            grip_key="left_hand",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.zeros(3),
            pose=lambda: (np.zeros(3), rotation),
        )
        expert.arms, expert.objects = [arm], ["source_cup"]
        expert.hold, expert.hand = {"left": np.zeros(7)}, {"left_hand": np.zeros(20)}
        expert.case_frames = {"source_cup": {"stop_on_first_contact": False}}
        expert.case = dict(retarget_cup_at_first_contact=enabled)
        expert.rotations = [rotation]
        expert.open_by_arm = {"left": np.zeros(20)}
        expert.planning_reports = {}
        expert.plan = Mock(return_value=(np.zeros(3), rotation, np.zeros(3)))
        expert.object = Mock(return_value=(np.zeros(3), rotation, np.ones(3), 0.0, 1.0))
        expert.check_held, expert.command = Mock(), Mock(return_value={})
        expert.move = lambda *args: iter(())
        expert.wait_pose = lambda *args: iter(())
        expert.retarget_cup_closure = Mock()
        expert.close_pinch = Mock(side_effect=GraspFailure("test_stop_at_close"))
        with pytest.raises(GraspFailure, match="test_stop_at_close"):
            list(expert.actions())
        assert expert.retarget_cup_closure.call_count == int(enabled)
        if enabled:
            assert expert.planning_reports["source_cup_closure_retarget_trigger"]["early_contact"] is False


def test_pour_suffix_search_continues_after_first_collision_and_requires_all_nodes():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from scipy.spatial.transform import Rotation

    expert = OpposedPinchPour.__new__(OpposedPinchPour)
    arm = SimpleNamespace(arm_key="left", q=lambda: np.zeros(7))
    planner = SimpleNamespace(preferred_seeds=[], previous_goal=None, goal_cache={}, last_report={})

    def solve(point, rotation):
        if point[0] >= 1 and point[2] < 0.06:
            planner.last_report = dict(geometry_rejection={"a": "l_thumb_distal", "b": "target_cup"})
            return None
        return np.r_[point, np.zeros(4)]

    planner.solve = solve
    guard = SimpleNamespace(path=Mock(side_effect=lambda arm, start, goal: [goal]), report={})
    expert.planners, expert.arm_mesh_guard = {"left": planner}, guard
    expert.refresh_scene_guard = Mock()
    expert.planning_reports = {}
    profile = dict(lip_clearances_m=[0.03] * 8, source_spins_deg=[-15] * 8)

    def pose(index, candidate):
        return np.array([index, 0, candidate["lip_clearances_m"][index]]), Rotation.identity(), None, None

    chosen = expert.plan_complete_pour_suffix(arm, profile, pose)
    assert chosen["lip_clearances_m"] == [0.06] * 8
    assert len(chosen["source_goals"]) == 8
    report = expert.planning_reports["complete_pour_suffix_search"]
    assert report["attempts"][0]["complete_nodes"] == 1
    assert report["attempts"][-1]["complete_nodes"] == 8
    assert report["native_validated"] is False
    assert profile["lip_clearances_m"] == [0.03] * 8
    np.testing.assert_array_equal(arm.q(), np.zeros(7))


def test_pour_suffix_search_does_not_accept_partial_route_or_skip_sweep():
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.grasp_gate import GraspFailure

    expert = OpposedPinchPour.__new__(OpposedPinchPour)
    arm = SimpleNamespace(arm_key="left", q=lambda: np.zeros(7))
    planner = SimpleNamespace(
        preferred_seeds=[],
        previous_goal=None,
        goal_cache={},
        last_report={},
        solve=lambda point, rotation: np.r_[point, np.zeros(4)],
    )
    guard = SimpleNamespace(path=Mock(side_effect=RuntimeError("unsafe swept route")), report={"passed": False})
    expert.planners, expert.arm_mesh_guard = {"left": planner}, guard
    expert.refresh_scene_guard = Mock()
    expert.planning_reports = {}
    profile = dict(lip_clearances_m=[0.06] * 8, source_spins_deg=[-15] * 8)
    with pytest.raises(GraspFailure, match="no_complete_collision_clear"):
        expert.plan_complete_pour_suffix(
            arm, profile, lambda index, candidate: (np.zeros(3), Rotation.identity(), None, None)
        )
    attempts = expert.planning_reports["complete_pour_suffix_search"]["attempts"]
    assert len(attempts) == 16
    assert all(a["complete_nodes"] == 0 and a["rejection"]["stage"] == "sweep" for a in attempts)


def test_pour_feedback_retries_preflight_but_propagates_live_contact_loss():
    from types import SimpleNamespace

    import pytest
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.grasp_gate import GraspFailure

    expert = OpposedPinchPour.__new__(OpposedPinchPour)
    planner = SimpleNamespace(preferred_seeds=[], previous_goal=None, goal_cache={}, last_report={})
    expert.planners = {"left": planner}
    expert.grasp_hand = {"left": np.zeros(20)}
    expert.planning_reports = {}
    arm = SimpleNamespace(arm_key="left", q=lambda: np.zeros(7))
    attempts = []

    def move(arm, point, rotation, hand, frames, phase):
        attempts.append(point.copy())
        if point[0] > 0.002:
            raise GraspFailure("segment_endpoint_unreachable_pour_measured_pose_feedback")
        yield {"left": np.zeros(7)}
        raise GraspFailure("native_finger_contact_lost_source_cup")

    expert.move = move
    rotation = Rotation.identity()
    motion = expert.move_pour_correction(arm, np.zeros(3), rotation, np.array([0.003, 0, 0]), rotation)
    next(motion)
    with pytest.raises(GraspFailure, match="native_finger_contact_lost"):
        next(motion)
    np.testing.assert_allclose(np.array(attempts)[:, 0], [0.003, 0.0015])
    assert len(expert.planning_reports["pour_feedback_rejected_candidates"]) == 1
