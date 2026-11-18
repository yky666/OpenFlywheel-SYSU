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
