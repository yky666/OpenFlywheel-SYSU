"""Source mesh clearance rejects colliding motor states without native edits."""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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

    def test_held_object_can_leave_its_initial_support_but_cannot_pass_another_object(self):
        source = """<robot name="fixture"><link name="AGV_link"/>
<link name="torso_link"/><joint name="fixed" type="fixed"><parent link="AGV_link"/>
<child link="torso_link"/></joint><link name="right_arm"><collision><origin xyz="0 0 .05"/>
<geometry><box size=".02 .02 .02"/></geometry></collision></link>
<joint name="right_slide" type="prismatic"><parent link="torso_link"/><child link="right_arm"/>
<origin xyz="0.4 0 0.2"/><axis xyz="0 0 1"/>
<limit lower="0" upper="0.2" effort="1" velocity="1"/></joint></robot>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "robot.urdf"
            path.write_text(source)
            geometry = RobotGeometry(path, physics_contract=dict(filtered_pairs={}))
            vertices = np.array([[x, y, z] for x in [-0.1, 0.1] for y in [-0.1, 0.1] for z in [-0.2, 0]])
            floor = geometry.hull("floor", np.array([[x, y, z] for x in [-1, 1] for y in [-1, 1] for z in [-0.02, 0]]))
            held = dict(
                name="held",
                anchor_link="right_arm",
                vertices_local=vertices,
                support_contacts=dict(floor=dict(initial_bottom_z=0, until_bottom_z=0.006, initial_center_xy=[0.4, 0])),
            )
            base = [0, 0, 0, 1, 0, 0, 0]
            valid, reason = geometry.certify_segment(
                dict(right_slide=0), dict(right_slide=0.05), base, "right", obstacles=[floor], carried=[held]
            )
            self.assertTrue(valid, reason)
            blocker = geometry.hull("blocker", vertices + [0.4, 0, 0.2])
            self.assertFalse(
                geometry.clear(dict(right_slide=0.05), base, "right", obstacles=[blocker], carried=[held])[0]
            )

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

    def test_scene_obstacles_and_contact_allowlist_reach_the_full_motor_sweep(self):
        arm = SimpleNamespace(
            arm_key="right_arm", robot=SimpleNamespace(arm_joints_name=[f"right_{i}" for i in range(7)])
        )
        guard = ArmMeshGuard.__new__(ArmMeshGuard)
        guard.snapshot = lambda arm: (dict.fromkeys(arm.robot.arm_joints_name, 0.0), [0, 0, 0, 1, 0, 0, 0])
        guard.scene_obstacles = [dict(name="cup")]
        guard.scene_allowed_pairs = [("r_thumb_tip", "cup")]
        guard.scene_carried = [dict(name="held_cup", anchor_link="right_palm", vertices_local=[[0, 0, 0]])]
        guard.geometry = SimpleNamespace(
            clear=Mock(return_value=(True, None)),
            certify_segment=Mock(return_value=(False, dict(reason="scene collision"))),
        )
        guard.clear(arm, np.zeros(7))
        self.assertEqual(guard.geometry.clear.call_args.kwargs["obstacles"], guard.scene_obstacles)
        self.assertEqual(guard.geometry.clear.call_args.kwargs["carried"], guard.scene_carried)
        with self.assertRaisesRegex(RuntimeError, "No source-mesh-clear"):
            guard.path(arm, np.zeros(7), np.ones(7) * 0.1)
        self.assertGreater(guard.geometry.certify_segment.call_count, 0)
        for call in guard.geometry.certify_segment.call_args_list:
            self.assertEqual(call.kwargs["obstacles"], guard.scene_obstacles)
            self.assertEqual(call.kwargs["allowed_pairs"], guard.scene_allowed_pairs)
            self.assertEqual(call.kwargs["carried"], guard.scene_carried)

    def test_prior_pose_branch_is_reused_but_live_geometry_is_rechecked(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.pose_plan import PosePlanner

        q = np.array([1.0, 0, 0, 0, 0, 0, 0])

        def fk(values):
            result = np.eye(4)
            result[0, 3] = values[0]
            return result

        planner = PosePlanner.__new__(PosePlanner)
        planner.arm = SimpleNamespace(
            q=lambda: q.copy(), pose=lambda: (np.array([q[0], 0, 0]), Rotation.identity()), REACH=np.zeros(3)
        )
        planner.chain = SimpleNamespace(fk=fk)
        planner.lower, planner.upper = np.full(7, -3.0), np.full(7, 3.0)
        planner.previous_goal = None
        planner.preferred_seeds = []
        planner.solution_filter = lambda values: abs(values[1]) < 0.1

        def solve(fun, start, **kwargs):
            return SimpleNamespace(x=start.copy(), fun=fun(start))

        with patch("scripts.dexhands.bench.pose_plan.least_squares", side_effect=solve):
            self.assertIsNotNone(planner.solve(np.array([1.0, 0, 0]), Rotation.identity()))
            q[1] = 1.0
            planner.previous_goal = None
            result = planner.solve(np.array([1.0, 0, 0]), Rotation.identity())
            self.assertIsNotNone(result)
            self.assertAlmostEqual(result[1], 0.0)
            planner.solution_filter = lambda values: False
            self.assertIsNone(planner.solve(np.array([1.0, 0, 0]), Rotation.identity()))


if __name__ == "__main__":
    unittest.main()
