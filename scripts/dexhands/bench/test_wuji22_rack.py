"""Registered rack geometry and upper-edge carrying targets."""

import itertools

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.wuji22_rack import rack_folder_pose
from scripts.objects.file_rack_geometry import FLOOR, HEIGHT, placement_metrics


@pytest.mark.parametrize("yaw", [0, 30, -45])
def test_rack_target_uses_middle_slot_and_keeps_grasped_edge_uppermost(yaw):
    points = np.asarray(list(itertools.product([-0.1175, 0.1175], [-0.16, 0.16], [-0.008, 0.008])))
    rack = np.array([0.38, -0.34, 0.8525])
    rack_rotation = Rotation.from_euler("z", yaw, degrees=True)
    centre, rotation = rack_folder_pose(rack, rack_rotation, points, 0.0005)
    local = rack_rotation.inv().apply(centre + rotation.apply(points) - rack)
    assert placement_metrics(local, 1)["inside_slot"]
    assert local[:, 2].min() == pytest.approx(FLOOR - HEIGHT / 2 + 0.0005)
    near_edge = rack_rotation.inv().apply(rotation.apply([0, -0.15, 0]))
    assert near_edge[2] > 0.14
    assert np.ptp(local[:, 0]) == pytest.approx(0.016)
    assert np.ptp(local[:, 1]) == pytest.approx(0.235)


@pytest.mark.parametrize("gain, expected", [(0.5, 0.2), (1.0, 0.4)])
def test_folder_lift_can_follow_the_full_measured_object_turn(gain, expected):
    from types import SimpleNamespace

    from scripts.dexhands.bench.wuji22_folder import FolderTask

    expert = FolderTask.__new__(FolderTask)
    expert.case = {"folder_lift_follow_gain": gain}
    expert.folder_lift_reference = (Rotation.identity(), Rotation.identity())
    expert.object = lambda label: (np.array([0, 0, 1]), Rotation.from_euler("y", 0.4, degrees=True))
    expert.telemetry = SimpleNamespace(sample=lambda: {"target": {"grasp_feature_local_m": [0, 0, 0]}})
    arm = SimpleNamespace(
        grasp_point=lambda: np.array([0, 0, 1]), pose=lambda: (np.array([0, 0, 1]), Rotation.identity())
    )
    point, rotation = expert.lift_pose_target(arm, np.array([0, 0, 1.001]), Rotation.identity())
    assert point[2] == pytest.approx(1.001)
    assert np.degrees(rotation.magnitude()) == pytest.approx(expected)


def test_initial_rack_layout_detects_settling_displacement_before_motion():
    from scripts.dexhands.bench.wuji22_rack import initial_layout_report

    layout = {
        "Rigid": {
            "objects": [
                dict(label="folder", default_pos=[0.14, -0.5, 0.723], default_ori=[1, 0, 0, 0]),
                dict(label="file_rack", default_pos=[0.4, -0.34, 0.8525], default_ori=[1, 0, 0, 0]),
            ]
        }
    }
    poses = {item["label"]: [*item["default_pos"], *item["default_ori"]] for item in layout["Rigid"]["objects"]}
    assert initial_layout_report(layout, poses)["passed"]
    poses["file_rack"][0] += 0.001
    assert initial_layout_report(layout, poses)["passed"]
    poses["folder"] = [0.092174, -0.282772, 0.723, 0.936444, 0, 0, -0.350818]
    report = initial_layout_report(layout, poses)
    assert not report["passed"]
    assert report["objects"]["folder"]["position_error_m"] > 0.22
    assert report["objects"]["folder"]["angle_error_deg"] > 40


def column_expert():
    from types import SimpleNamespace
    from unittest.mock import Mock

    key = SimpleNamespace(
        joint_names=["LZ_mt_Joint", "LZ_it_Joint"],
        data=SimpleNamespace(joint_pos=np.zeros((1, 2)), joint_vel=np.zeros((1, 2))),
    )
    geometry = SimpleNamespace(certify_segment=Mock(return_value=(True, {})), world=Mock(return_value=([], {})))
    guard = SimpleNamespace(
        geometry=geometry,
        scene_obstacles=[],
        scene_allowed_pairs=[],
        scene_carried=[],
        snapshot=lambda arm: (
            {"LZ_mt_Joint": float(key.data.joint_pos[0, 0]), "LZ_it_Joint": float(key.data.joint_pos[0, 1])},
            [0, 0, 0, 1, 0, 0, 0],
        ),
    )
    expert = SimpleNamespace(
        active_arm=SimpleNamespace(key=key),
        column_position=lambda: float(key.data.joint_pos.sum()),
        check_held=Mock(),
        refresh_folder_guard=Mock(),
        arm_mesh_guard=guard,
        planning_reports={},
        hold={"left_arm": np.zeros(7), "right_arm": np.zeros(7), "lift_joint_state": np.zeros(1)},
        hand={"right_ee": np.zeros(20)},
    )
    return expert, key


def test_native_column_preserves_grasp_and_checks_both_arms_before_dispatch():
    from unittest.mock import Mock, patch

    from scripts.dexhands.bench.wuji22_rack import RackTask

    expert, key = column_expert()
    room = Mock(check=Mock(return_value={"passed": True}))
    actions = []
    with patch("scripts.g1d.unscrew_runtime.tabletop_room_clearance.RoomClearance", return_value=room):
        for action in RackTask.lift_column(expert, 0.01):
            actions.append(action)
            key.data.joint_pos[:] = float(action["lift_joint_state"][0]) / 2
    assert len(actions) == 74
    assert expert.arm_mesh_guard.geometry.certify_segment.call_count == 120
    sides = [call.args[3] for call in expert.arm_mesh_guard.geometry.certify_segment.call_args_list]
    assert sides == ["left", "right"] * 60
    assert room.check.call_count == 60
    assert expert.column_position() == pytest.approx(0.01)
    increments = np.diff([0] + [float(a["lift_joint_state"][0]) for a in actions]) * 30
    assert max(increments) < 0.05
    for action in actions:
        np.testing.assert_array_equal(action["right_arm"], np.zeros(7))
        np.testing.assert_array_equal(action["right_ee"], np.zeros(20))


def test_native_column_never_dispatches_after_contact_or_body_sweep_failure():
    from unittest.mock import Mock, patch

    from scripts.dexhands.bench.grasp_gate import GraspFailure
    from scripts.dexhands.bench.wuji22_rack import RackTask

    expert, _ = column_expert()
    room = Mock(check=Mock(return_value={"passed": True}))
    with patch("scripts.g1d.unscrew_runtime.tabletop_room_clearance.RoomClearance", return_value=room):
        expert.check_held.side_effect = GraspFailure("lost grasp")
        with pytest.raises(GraspFailure, match="lost grasp"):
            next(RackTask.lift_column(expert, 0.01))
        expert.arm_mesh_guard.geometry.certify_segment.assert_not_called()
        expert.check_held.side_effect = None
        expert.arm_mesh_guard.geometry.certify_segment.side_effect = [(True, {}), (False, {"kind": "collision"})]
        with pytest.raises(GraspFailure, match="right_sweep_rejected"):
            next(RackTask.lift_column(expert, 0.01))
        assert expert.hold["lift_joint_state"][0] == 0
        expert.arm_mesh_guard.geometry.certify_segment.side_effect = None
        room.check.return_value = {"passed": False}
        with pytest.raises(GraspFailure, match="whole_body_scene_rejected"):
            next(RackTask.lift_column(expert, 0.01))
        assert expert.hold["lift_joint_state"][0] == 0


def test_column_environment_resolves_the_native_office_binding():
    from scripts.g1d.five_scene_tasks import scene_spec

    binding = scene_spec("rsr30_g1d_wuji_hand2_2_rack_column_native")
    assert binding["canonical_env_cfg"] == "g1d"
    assert binding["scene"] == "real_scene1_office"


@pytest.mark.parametrize("local", [False, True])
def test_folder_cartesian_entry_can_follow_only_the_measured_ik_branch(local):
    from types import SimpleNamespace
    from unittest.mock import patch

    from scripts.dexhands.bench.wuji22_folder import FolderTask
    from scripts.dexhands.bench.wuji22_phone import PhoneTask

    expert = FolderTask.__new__(FolderTask)
    arm = SimpleNamespace(arm_key="right_arm", q=lambda: np.zeros(7), grasp_point=lambda: np.zeros(3))
    planner = SimpleNamespace(preferred_seeds=[], previous_goal=None, goal_cache={})
    expert.active_arm = arm
    expert.planners = {"right_arm": planner}
    expert.case = {
        "folder_local_ik": local,
        "folder_alignment_step_m": 0.005,
        "forehand_grasp_frame": {"goals": {"grip": np.ones(7).tolist()}},
    }
    expert.pinch_plan = {"precurled_index": True}
    expert.refresh_folder_guard = lambda active: None
    expert.wait_pose = lambda *args, **kwargs: iter(())
    seen = []

    def move(self, *args, **kwargs):
        seen.append(len(planner.preferred_seeds))
        assert np.all(planner.previous_goal == 0)
        yield {}

    with patch.object(PhoneTask, "move", move):
        list(expert.move(arm, np.array([0.01, 0, 0]), Rotation.identity(), np.zeros(20), 6, "align_folder_pinch"))
    assert seen == ([0, 0] if local else [2, 2])
    assert expert.inserting_index is True


@pytest.mark.parametrize("assist_m", [0.0, 0.06])
def test_rack_resume_replays_only_until_native_lift_boundary(tmp_path, monkeypatch, assist_m):
    import hashlib
    import json
    from types import SimpleNamespace

    import h5py

    from scripts.dexhands.bench import beans_demo
    from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
    from scripts.dexhands.bench.wuji22_rack import RackTask

    phase_path = tmp_path / "phases.json"
    phase_path.write_text(
        json.dumps(
            ["check_settled_frozen_layout", "verify_grip_target", "verify_grip_target", "lift_verified_folder_feedback"]
        )
    )
    path = tmp_path / "control_prefix.hdf5"
    keys = ("right_arm_joint_state", "right_ee_joint_state")
    case = {"forehand_grasp_frame": {"grasp_reference_hand_frame_m": [0, 0, 0]}}
    with h5py.File(path, "w") as data:
        data.create_dataset("additional_info/case", data=json.dumps(case))
        data.create_dataset("privileged/cup_centres", data=np.zeros((4, 1, 3)))
        for key in keys:
            data.create_dataset("action/" + key + "s", data=[[0.0], [0.1], [0.2]])
            data.create_dataset("state/" + key + "s", data=np.zeros((4, 1)))

    receipt = {
        "directory": str(tmp_path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "phases_sha256": hashlib.sha256(phase_path.read_bytes()).hexdigest(),
    }
    monkeypatch.setattr(beans_demo, "state_keys", lambda *args: keys)
    expert = RackTask.__new__(RackTask)
    arm = SimpleNamespace(
        arm_key=keys[0],
        grip_key=keys[1],
        pose=lambda: (np.zeros(3), Rotation.identity()),
        grasp_point=lambda: np.zeros(3),
    )
    expert.case, expert.active_arm, expert.arms = case, arm, [arm]
    expert.env = SimpleNamespace(step_lim=10)
    expert.hold, expert.hand = {keys[0]: np.zeros(1)}, {keys[1]: np.zeros(1)}
    expert.grasp_hand, expert.planning_reports, expert.pinch_plan = {}, {}, {}
    expert.velocity, expert.closed_hand = {}, np.array([0.2])
    expert.gate = GraspGate(hold_frames=3, max_upright_deg=None)
    row = dict(fingers=["thumb", "index"], relative=[0, 0, 0])
    expert.telemetry = SimpleNamespace(sample=lambda: {"target": row})
    expert.object = lambda label: (np.zeros(3),)
    expert.check_held = lambda: None
    expert.grip_column_assist_m = assist_m
    expert.lift_column = lambda height: iter([("column", height)])
    expert.move = lambda *args: iter(["lift"])
    expert.wait_for_grasp = lambda *args: iter([])
    expert.replay_observed_state = {key: np.zeros(1) for key in keys}

    actions = list(expert.replay_rack_grip(receipt))
    assert [command[keys[0]].item() for command in actions[:2]] == [0.1, 0.2]
    assert actions[2:] == ([("column", assist_m), "lift"] if assist_m else ["lift"])
    assert expert.verified_lift and expert.planning_reports["rack_prefix_reexecution"]["native_grasp_reverified"]
    phase_path.write_text("[]")
    with pytest.raises(GraspFailure, match="archived_rack_phases_digest_mismatch"):
        next(expert.replay_rack_grip(receipt))
