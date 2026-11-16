"""Dex1 retiming respects manufacturer bounds and isolated body selection."""

from types import SimpleNamespace

import pytest

from env.robot_manager.robot_config.g1d_spec import actuators, hardware_actuators
from scripts.g1d.xense_gripper.timing import controls, speed_scale


def test_dex1_retimes_controls_without_changing_aurora(monkeypatch):
    monkeypatch.setenv("DEX1_SPEED_SCALE", "2")
    monkeypatch.delenv("AURORA_SPEED_SCALE", raising=False)
    assert controls(120, SimpleNamespace(asset_name="g1d")) == 60
    assert speed_scale("g1d_dex1") == 2
    assert speed_scale("g1d_aurora_lite_ws") == 1
    assert speed_scale("g1d_wuji_hand2_2") == 1
    monkeypatch.setenv("DEX1_SPEED_SCALE", "nan")
    with pytest.raises(ValueError):
        speed_scale("g1d")


def test_hardware_profile_uses_official_per_joint_torques(monkeypatch):
    monkeypatch.delenv("DEX1_HARDWARE_LIMITS", raising=False)
    original = actuators()
    hardware = hardware_actuators(original)
    assert original["arm"].effort_limit_sim == 100
    assert hardware["arm_right_elbow_joint"].effort_limit_sim == 25
    assert hardware["arm_right_wrist_yaw_joint"].effort_limit_sim == 5
    assert hardware["waist_Yaw_Joint"].effort_limit_sim == 80
    assert hardware["waist_torso_Joint"].effort_limit_sim == 30
    assert hardware["lift_LZ_mt_Joint"].effort_limit_sim == 500
    assert hardware["gripper"] is original["gripper"]
