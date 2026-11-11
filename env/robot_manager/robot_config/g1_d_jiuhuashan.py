"""G1-D JiuHuaShan: our real G1-D (tabletop, Dex1-1 with wrist cameras) with its own calibration.

The g1d body as is (URDF, meshes, materials, collision filters, actuators, joint limits, initial pose); the asset
Assets/Robots/g1d_calib is g1d_dex1.urdf with only the calibrated arm and gripper mount joint origins changed
(params_final_sq382j, 2026-10-23: dual-arm ChArUco identification, arm outline in the head images, joint fit with
head-anchored wrist board views; board square measured 38.2 mm). Its robot ymls carry the calibrated camera mounts
and the calibrated camera types g1d_calib_* (env_cfg/camera/template.py, from camera_setup_ours.json).
"""

from env.global_configs import ROBOTS_PATH
from env.robot_manager.robot_config import g1d
from env.robot_manager.robot_config.g1d import FINGER_PADS

__all__ = ["FINGER_PADS", "get_robot_config"]

ASSET = "g1d_calib"  # Assets/Robots/g1d_calib


def get_robot_config():
    cfg = g1d.get_robot_config(mobile=False)
    cfg.spawn.asset_path = f"{ROBOTS_PATH}/{ASSET}/g1d_dex1.urdf"
    cfg.spawn.usd_dir = f"{ROBOTS_PATH}/{ASSET}/usd"  # reused while the URDF/config hash matches
    return cfg
