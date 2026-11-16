"""A redundant IK reference selects posture without bypassing geometric admission."""

from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.pose_plan import PosePlanner


class RedundantChain:
    def __init__(self, *_):
        pass

    def fk(self, q):
        pose = np.eye(4)
        pose[:3, 3] = q[:3]
        pose[:3, :3] = Rotation.from_rotvec(q[3:6]).as_matrix()
        return pose


def planner():
    names = [f"j{i}" for i in range(7)]
    xml = ET.fromstring(
        "<robot>" + "".join(f'<joint name="{n}"><parent link="base"/></joint>' for n in names) + "</robot>"
    )
    arm = SimpleNamespace(
        robot=SimpleNamespace(arm_joints_name=names, ee_link_name="hand"),
        key=SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-1, 1]] * 7]))),
        cols=list(range(7)),
        REACH=np.zeros(3),
        q=lambda: np.zeros(7),
        pose=lambda: (np.zeros(3), Rotation.identity()),
    )
    with (
        patch("scripts.dexhands.bench.pose_plan.ET.parse", return_value=ET.ElementTree(xml)),
        patch("scripts.dexhands.bench.pose_plan.Chain", RedundantChain),
    ):
        return PosePlanner(arm, "test")


def test_posture_change_preserves_pose_and_invalidates_previous_posture_cache():
    p = planner()
    for redundancy in [0.2, 0.8]:
        p.posture_reference = np.r_[np.zeros(6), redundancy]
        q = p.solve(np.array([0.1, 0, 0]), Rotation.identity())
        assert np.allclose(q[:3], [0.1, 0, 0], atol=1e-5)
        assert abs(q[6] - redundancy) < 0.01


def test_preferred_posture_cannot_bypass_the_mesh_filter():
    p = planner()
    p.posture_reference = np.r_[np.zeros(6), 0.8]
    p.solution_filter = lambda q: False
    assert p.solve(np.array([0.1, 0, 0]), Rotation.identity()) is None
