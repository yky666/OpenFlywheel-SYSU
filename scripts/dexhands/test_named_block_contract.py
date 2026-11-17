"""Reject apparent successes from rotation, distractor motion, interrupted holds and invalid recordings."""

from copy import deepcopy

import numpy as np
import pytest

from scripts.dexhands.named_block_contract import audit, metrics


def report():
    start = {"target_block": [0, 0, 0.02, 1, 0, 0, 0], "other_0": [0.2, 0, 0.02, 1, 0, 0, 0]}
    objects = deepcopy(start)
    objects["target_block"][2] = 0.09
    return dict(
        fps=30,
        accepted=True,
        table_z=0.0,
        start=start,
        sizes={"target_block": [0.04, 0.04, 0.04]},
        trace=[dict(frame=i, time_s=(i + 1) / 30, objects=deepcopy(objects)) for i in range(30)],
    )


def test_hold_is_recomputed_from_object_poses():
    assert audit(report())["accepted"]


@pytest.mark.parametrize("fault", ["low", "moved", "short", "broken", "nan", "quaternion"])
def test_false_success_is_rejected(fault):
    r = report()
    if fault == "low":
        r["trace"][-1]["objects"]["target_block"][2] = 0.079
    if fault == "moved":
        r["trace"][-1]["objects"]["other_0"][0] += 0.021
    if fault == "short":
        r["trace"].pop()
    if fault == "broken":
        r["trace"][2]["time_s"] = 0.5
    if fault == "nan":
        r["trace"][2]["objects"]["target_block"][0] = np.nan
    if fault == "quaternion":
        r["trace"][2]["objects"]["target_block"][3] = 0
    with pytest.raises(ValueError):
        audit(r)


def test_rotated_tall_block_uses_world_bottom():
    r = report()
    p = r["trace"][0]["objects"]
    r["sizes"]["target_block"] = [0.14, 0.04, 0.04]
    p["target_block"][3:] = [np.sqrt(0.5), 0, np.sqrt(0.5), 0]
    assert not metrics(p, r["sizes"], r["start"], 0.0)["passed"]


def test_atomic_pick_does_not_require_a_pattern_card():
    from scripts.dexhands.pick_named_demo import NamedRobot

    robot = object.__new__(NamedRobot)
    robot.env = object()
    assert robot.pick_layer("target_block") == 0.0


@pytest.mark.parametrize(
    "keep,expected", [(None, {"cam_head", "cam_third"}), ([], set()), (["cam_head"], {"cam_head"})]
)
def test_camera_selection_distinguishes_empty_from_unset(keep, expected):
    from omegaconf import OmegaConf

    from env.environment.task_common import TaskEnvCommon

    config = OmegaConf.create(
        {
            "eval_cfg": {"observation": {"vision": {"cameras": keep}}},
            "camera": {
                "cam_head": {"camera": {}},
                "cam_third": {"camera": {}},
                "annotator": {"common": {"enabled": True}},
            },
        }
    )
    TaskEnvCommon._keep_only_cameras(config)
    assert {k for k in config.camera if k != "annotator"} == expected
    assert config.camera.annotator.common.enabled


@pytest.mark.parametrize("model", ["g1d_wuji_hand2_1", "g1d_wuji_hand2_2", "g1d_sharpa_wave"])
@pytest.mark.parametrize("side", ["left", "right"])
def test_contact_centre_tracks_full_hand_aperture(model, side):
    import json
    from pathlib import Path
    from types import SimpleNamespace
    import xml.etree.ElementTree as ET

    from scripts.dexhands import block_pattern_demo as bp
    from scripts.dexhands.pick_named_demo import NamedArm, control_contacts, control_pinch

    asset = Path(__file__).resolve().parents[2] / "Assets/Robots" / model
    hand = json.loads((asset / "model_contract.json").read_text())["hands"][side]
    limits = hand["limits"]
    robot = SimpleNamespace(
        asset_name=model,
        robot_file=str(asset),
        config_key=side,
        hand_limits=lambda: np.array([[limits[n]["lower"], limits[n]["upper"]] for n in hand["joints"]]),
    )
    robot.ee_link_name = (
        bp.PINCHES[model].ee
        if side == "left"
        else bp.PINCHES[model].ee.replace("l_", "r_", 1).replace("left_", "right_", 1)
    )
    arm = object.__new__(NamedArm)
    arm.robot = robot
    arm.geo = bp.geometry(robot, bp.PINCHES[model])
    arm.hand_tree = ET.parse(asset / "robot.urdf").getroot()
    arm.hand_names = hand["joints"]
    arm.pinch = control_pinch(robot)
    arm.tip_links = control_contacts(robot, arm.pinch)
    closed, opened = bp.pinch_joints(robot, arm.pinch)
    points = [arm.hand_point(closed + g * (opened - closed)) for g in [0, 0.5, 1]]
    assert all(np.isfinite(p).all() for p in points)
    assert np.linalg.norm(points[0] - points[-1]) > 0.001
    robot.gripper_joint_indices = list(range(len(closed)))
    measured = closed + 0.5 * (opened - closed)
    arm.key = SimpleNamespace(data=SimpleNamespace(joint_pos=np.array([measured])))
    arm.contact_mode = True
    arm.target_aperture(0.8)
    np.testing.assert_allclose(arm.geo.frame.apply(arm.REACH), arm.hand_point(measured), atol=1e-10)


@pytest.mark.parametrize("residual,expected_reuse", [(0.0, True), (0.02, False)])
def test_cached_nominal_is_revalidated_for_current_robot(tmp_path, monkeypatch, residual, expected_reuse):
    import hashlib
    import json
    from types import SimpleNamespace

    from scripts.dexhands import block_pattern_demo as bp
    from scripts.dexhands.pick_named_demo import NamedArm

    arm = object.__new__(NamedArm)
    arm.robot = SimpleNamespace(robot_file="private_test_robot")
    arm.arm_key = "left_arm_joint_state"
    arm.lim = np.tile([-1.0, 1.0], (7, 1))
    arm.q = lambda: np.zeros(7)
    fallback = []

    def choose(self, err):
        fallback.append(True)
        return np.zeros(7)

    monkeypatch.setattr(bp.PinchArm, "choose_nominal", choose)
    monkeypatch.setenv("DEXHAND_IK_CACHE_DIR", str(tmp_path))
    identity = str(arm.robot.robot_file) + arm.arm_key + str(arm.lim.tolist())
    key = hashlib.sha256(identity.encode()).hexdigest()[:20]
    (tmp_path / (key + ".json")).write_text(json.dumps([0.1] * 7))
    arm.choose_nominal(lambda q: np.r_[q[:3] * 0 + residual, q[3:6]])
    assert bool(fallback) is not expected_reuse
