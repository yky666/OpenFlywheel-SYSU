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
