"""Offline URDF forward/inverse kinematics for bounded trajectory feasibility."""

from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

from env.global_configs import ROBOTS_PATH

URDF = Path(ROBOTS_PATH) / "g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"


def matrix(xyz=(0, 0, 0), rot=None):
    m = np.eye(4)
    m[:3, 3] = xyz
    if rot is not None:
        m[:3, :3] = rot.as_matrix()
    return m


joints = {}
for j in ET.parse(URDF).getroot().findall("joint"):
    origin = j.find("origin")
    axis = j.find("axis")
    limit = j.find("limit")
    xyz = np.fromstring(origin.get("xyz", "0 0 0"), sep=" ") if origin is not None else np.zeros(3)
    rpy = np.fromstring(origin.get("rpy", "0 0 0"), sep=" ") if origin is not None else np.zeros(3)
    joints[j.get("name")] = dict(
        parent=j.find("parent").get("link"),
        child=j.find("child").get("link"),
        type=j.get("type"),
        origin=matrix(xyz, Rotation.from_euler("xyz", rpy)),
        axis=np.fromstring(axis.get("xyz"), sep=" ") if axis is not None else np.array([1.0, 0, 0]),
        limit=[float(limit.get("lower", "-3.14")), float(limit.get("upper", "3.14"))]
        if limit is not None
        else [-3.14, 3.14],
    )
ROOT = matrix([0, -0.73, 0.1115], Rotation.from_euler("z", 90, degrees=True))
DEFAULT = {"LZ_mt_Joint": 0.035, "LZ_it_Joint": 0.035}
import json
import os

if os.environ.get("TWOFOLD_SCENE_PROFILE"):
    profile = json.loads(Path(os.environ["TWOFOLD_SCENE_PROFILE"]).read_text())
    q = profile["root_rot_wxyz"]
    ROOT = matrix(profile["root_pos"], Rotation.from_quat([q[1], q[2], q[3], q[0]]))
    DEFAULT.update(profile["initial_joint_pos"])


def fk(q=None):
    q = dict(DEFAULT, **(q or {}))
    poses = {"AGV_link": ROOT}
    left = dict(joints)
    while left:
        progress = False
        for name, j in list(left.items()):
            if j["parent"] not in poses:
                continue
            angle = q.get(name, 0.0)
            motion = (
                matrix(j["axis"] * angle)
                if j["type"] == "prismatic"
                else matrix(rot=Rotation.from_rotvec(j["axis"] * angle))
                if j["type"] in ["revolute", "continuous"]
                else np.eye(4)
            )
            poses[j["child"]] = poses[j["parent"]] @ j["origin"] @ motion
            del left[name]
            progress = True
        if not progress:
            raise RuntimeError(left.keys())
    return poses
