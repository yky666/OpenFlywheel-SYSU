"""Registered body frames and jaw directions used by the common cloth expert."""

import os
from types import SimpleNamespace

from scripts.g1d.unscrew_runtime.robot import registered_urdf


def asset_name():
    name = os.environ.get("CLOTH_ROBOT_ASSET", "g1d_aurora_lite_ws")
    if name not in {"g1d", "g1d_aurora_lite_ws"}:
        raise ValueError("Unsupported registered cloth body")
    return name


def urdf():
    return registered_urdf(SimpleNamespace(asset_name=asset_name()))


def mount(side):
    return side + ("_dex1_base_link" if asset_name() == "g1d" else "_aurora_mount_link")


def prefix(side):
    return side + ("_dex1_" if asset_name() == "g1d" else "_aurora_")


def tcp():
    return 0.12 if asset_name() == "g1d" else 0.146276923397


def is_pad(body):
    return body.endswith("_gel_link") or body.endswith(("_dex1_finger_link_1_tip", "_dex1_finger_link_2_tip"))


def opening_joints(joints, side, opening):
    names = [
        name
        for name in joints
        if name.startswith(prefix(side)) and (name.endswith("_jaw_joint") or "_finger_joint_" in name)
    ]
    values = {}
    for name in names:
        low, high = joints[name]["limit"]
        closed, opened = (high, low) if asset_name() == "g1d" else (low, high)
        values[name] = (1 - opening) * closed + opening * opened
    return values
