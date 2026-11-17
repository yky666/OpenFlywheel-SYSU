"""Validate the fitted command range against actual model joints and surface normals."""

import json
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from scripts.dexhands.kinematics import fk
from scripts.dexhands.sharpa_pinch_profile import hand_profile


@pytest.mark.parametrize("side", ["left", "right"])
def test_fitted_surface_normals_and_joint_limits(side):
    path = Path(__file__).resolve().parents[2] / "Assets/Robots/g1d_sharpa_wave"
    root = ET.parse(path / "robot.urdf").getroot()
    hand = json.loads((path / "model_contract.json").read_text())["hands"][side]
    profile = hand_profile(SimpleNamespace(robot_file=str(path), config_key=side))
    closed, opened = np.asarray(profile["closed"]), np.asarray(profile["open"])
    limits = np.array([[hand["limits"][n]["lower"], hand["limits"][n]["upper"]] for n in hand["joints"]])
    widths = []
    for g in np.linspace(0, 1, 5):
        q = closed + g * (opened - closed)
        assert np.all(q >= limits[:, 0]) and np.all(q <= limits[:, 1])
        transforms = fk(root, dict(zip(hand["joints"], q)))
        points = [(transforms[name] @ np.r_[offset, 1])[:3] for name, offset in profile["contact_offsets"][:2]]
        span = points[1] - points[0]
        widths.append(np.linalg.norm(span))
        span /= widths[-1]
        normals = [transforms[name][:3, :3] @ normal for name, normal in profile["contact_normals"]]
        assert normals[0] @ span > 0.94
        assert -normals[1] @ span > 0.94
    assert widths[0] < 0.026
    assert widths[-1] > 0.034
    assert np.all(np.diff(widths) > 0)


@pytest.mark.parametrize("side", ["left", "right"])
def test_extended_opening_keeps_other_fingers_folded_and_clears_cube(side):
    from scripts.dexhands import block_pattern_demo as bp
    from scripts.dexhands.pick_named_demo import NamedRobot

    path = Path(__file__).resolve().parents[2] / "Assets/Robots/g1d_sharpa_wave"
    hand = json.loads((path / "model_contract.json").read_text())["hands"][side]
    robot = SimpleNamespace(robot_file=str(path), config_key=side, asset_name="g1d_sharpa_wave")
    profile = hand_profile(robot)
    limits = np.array([[hand["limits"][name][key] for key in ("lower", "upper")] for name in hand["joints"]])
    robot.hand_limits = lambda: limits
    pinch = bp.PINCHES[robot.asset_name]._replace(closed=profile["closed"], open=profile["open"])
    controller = object.__new__(NamedRobot)
    controller.arms = [SimpleNamespace(robot=robot, grip_key="hand", pinch=pinch)]
    q = np.asarray(controller.hand_joints({"hand": [controller.opening(0.03)]})["hand"])
    assert np.all(q >= limits[:, 0]) and np.all(q <= limits[:, 1])
    np.testing.assert_array_equal(q[9:], profile["open"][9:])
    transforms = fk(ET.parse(path / "robot.urdf").getroot(), dict(zip(hand["joints"], q)))
    points = [(transforms[name] @ np.r_[offset, 1])[:3] for name, offset in profile["contact_offsets"][:2]]
    assert np.linalg.norm(points[1] - points[0]) > 0.049
