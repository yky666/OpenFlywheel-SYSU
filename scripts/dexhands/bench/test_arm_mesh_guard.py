"""Source mesh clearance rejects colliding motor states without native edits."""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np

from scripts.dexhands.bench.arm_mesh_guard import ArmMeshGuard
from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry


class ArmMeshGuardTest(unittest.TestCase):
    def test_supplied_planning_contract_detects_overlap_without_asset_contract_write(self):
        source = """<robot name="fixture"><link name="AGV_link"/>
<link name="torso_link"><collision><geometry><box size="0.1 0.1 0.1"/></geometry></collision></link>
<joint name="fixed" type="fixed"><parent link="AGV_link"/><child link="torso_link"/></joint>
<link name="right_arm"><collision><geometry><box size="0.1 0.1 0.1"/></geometry></collision></link>
<joint name="right_slide" type="prismatic"><parent link="torso_link"/><child link="right_arm"/>
<origin xyz="0.4 0 0"/><axis xyz="1 0 0"/><limit lower="-0.4" upper="0" effort="1" velocity="1"/></joint></robot>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "robot.urdf"
            path.write_text(source)
            geometry = RobotGeometry(path, physics_contract=dict(filtered_pairs={}))
            base = [0, 0, 0, 1, 0, 0, 0]
            self.assertTrue(geometry.clear(dict(right_slide=0), base, "right")[0])
            self.assertFalse(geometry.clear(dict(right_slide=-0.4), base, "right")[0])
            self.assertFalse((Path(tmp) / "physics_contract.json").exists())
            self.assertEqual(path.read_text(), source)

    def test_held_fingers_use_measured_state_unless_an_explicit_preshape_is_proposed(self):
        key = SimpleNamespace(
            joint_names=["thumb"],
            body_names=["AGV_link"],
            data=SimpleNamespace(joint_pos=np.array([[0.3]]), body_link_pose_w=np.array([[[0, 0, 0, 1, 0, 0, 0]]])),
        )
        arm = SimpleNamespace(grip_key="right_ee", robot=SimpleNamespace(gripper_joints_name=["thumb"]))
        guard = ArmMeshGuard.__new__(ArmMeshGuard)
        guard.key = key
        guard.expert = SimpleNamespace(arms=[arm], hand={"right_ee": np.array([1.2])})
        guard.planning_hand_targets = {}
        self.assertAlmostEqual(guard.snapshot(arm)[0]["thumb"], 0.3)
        guard.planning_hand_targets["right_ee"] = np.array([0.8])
        self.assertAlmostEqual(guard.snapshot(arm)[0]["thumb"], 0.8)


if __name__ == "__main__":
    unittest.main()
