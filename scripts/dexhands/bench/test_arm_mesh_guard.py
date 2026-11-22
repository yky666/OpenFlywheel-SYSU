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
    def test_registered_room_worktop_is_found_without_office_specific_name(self):
        from scripts.dexhands.bench.hand_mesh_screen import source_tabletop

        points = np.array([[x, y, z] for x in [-0.5, 0.5] for y in [-0.3, 0.3] for z in [0.80, 0.833]])
        path = "/World/envs/env_0/Rooms/real_scene2/Counter/Collision/worktop"
        self.assertTrue(source_tabletop(path, points, 0.833))
        self.assertFalse(source_tabletop(path, points, 0.749))
        self.assertFalse(source_tabletop(path.replace("env_0", "env_1"), points, 0.833))
        self.assertFalse(source_tabletop(path.replace("/Rooms/", "/rigid/"), points, 0.833))
        self.assertFalse(source_tabletop(path.replace("/Counter/", "/Background/Furniture/Desk/"), points, 0.833))
        self.assertFalse(source_tabletop(path, np.empty((0, 3)), 0.833))
        self.assertFalse(source_tabletop(path, points * [0.1, 0.1, 1], 0.833))
        self.assertFalse(source_tabletop(path, points))
        legacy = "/World/envs/env_0/Rooms/real_scene1/Table/Colliders/top"
        self.assertTrue(source_tabletop(legacy, points))

    def test_scene_pair_margin_keeps_exact_neighbour_check_and_other_padding(self):
        geometry = RobotGeometry.__new__(RobotGeometry)
        geometry.margin = 0.003
        geometry.self_pairs = {"right": np.empty((0, 2), dtype=int)}
        geometry.active_indices = {"right": np.array([0])}
        vertices = np.array([[x, y, z] for x in [0, 0.01] for y in [0, 0.01] for z in [0, 0.01]])
        finger = geometry.hull("r_thumb_tip", vertices)
        bottle = geometry.hull("bottle_neck", vertices + [0.012, 0, 0])
        geometry.world = lambda *args: ([finger], {})
        self.assertFalse(geometry.clear({}, None, "right", obstacles=[bottle])[0])
        geometry.pair_margins = {frozenset(("r_thumb_tip", "bottle_neck")): 0.0}
        self.assertTrue(geometry.clear({}, None, "right", obstacles=[bottle])[0])
        penetrating = geometry.hull("bottle_neck", vertices + [0.009, 0, 0])
        passed, reason = geometry.clear({}, None, "right", obstacles=[penetrating])
        self.assertFalse(passed)
        self.assertEqual(reason["margin_m"], 0.0)
        finger["name"] = "r_wrist"
        self.assertFalse(geometry.clear({}, None, "right", obstacles=[bottle])[0])

    def test_finger_motion_is_sampled_between_clear_endpoints(self):
        geometry = RobotGeometry.__new__(RobotGeometry)
        geometry.margin = 0.003
        geometry.active_prefixes = {"right": ("right_", "r_")}
        geometry.clear = lambda state, *args: (not 0.49 < state["r_finger"] < 0.51, dict(kind="finger_crossing"))
        passed, report = geometry.certify_segment({"r_finger": 0}, {"r_finger": 1}, None, "right")
        self.assertFalse(passed)
        self.assertGreater(report["samples"], 100)

    def test_registered_hand_prefixes_are_in_self_pairs_as_well_as_scene_indices(self):
        source = """<robot name="fixture"><link name="AGV_link"/>
<link name="torso_link"><collision><geometry><box size=".1 .1 .1"/></geometry></collision></link>
<joint name="fixed" type="fixed"><parent link="AGV_link"/><child link="torso_link"/></joint>
<link name="right_arm"/><joint name="right_slide" type="prismatic"><parent link="torso_link"/>
<child link="right_arm"/><origin xyz=".4 0 0"/><axis xyz="1 0 0"/>
<limit lower="-.4" upper="0" effort="1" velocity="1"/></joint>
<link name="r_thumb_distal"><collision><geometry><box size=".1 .1 .1"/></geometry></collision></link>
<joint name="r_thumb_slide" type="prismatic"><parent link="right_arm"/><child link="r_thumb_distal"/>
<axis xyz="1 0 0"/><limit lower="0" upper=".1" effort="1" velocity="1"/></joint></robot>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "robot.urdf"
            path.write_text(source)
            geometry = RobotGeometry(
                path, physics_contract=dict(filtered_pairs={}), active_prefixes={"right": ("right_", "r_")}
            )
            base = [0, 0, 0, 1, 0, 0, 0]
            self.assertTrue(geometry.clear(dict(right_slide=0, r_thumb_slide=0), base, "right")[0])
            passed, reason = geometry.clear(dict(right_slide=-0.4, r_thumb_slide=0), base, "right")
            self.assertFalse(passed)
            self.assertEqual({reason["a"], reason["b"]}, {"torso_link", "r_thumb_distal"})
            self.assertIn("r_thumb_distal", {geometry.colliders[i][0] for i in geometry.active_indices["right"]})

    def test_specific_knuckle_pair_checks_actual_overlap_and_keeps_other_pair_padding(self):
        geometry = RobotGeometry.__new__(RobotGeometry)
        geometry.margin = 0.003
        geometry.pair_margins = {frozenset(("l_index_finger_proximal", "l_middle_finger_proximal")): 0.0}
        geometry.self_pairs = {"left": np.array([[0, 1]])}
        geometry.active_indices = {"left": np.array([0, 1])}
        points = np.array([[x, y, z] for x in [0, 0.01] for y in [0, 0.01] for z in [0, 0.01]])
        first = geometry.hull("l_index_finger_proximal", points)
        second = geometry.hull("l_middle_finger_proximal", points + [0.0125, 0, 0])
        geometry.world = lambda *args: ([first, second], {})
        self.assertTrue(geometry.clear({}, None, "left")[0])
        second = geometry.hull("l_middle_finger_proximal", points + [0.009, 0, 0])
        self.assertFalse(geometry.clear({}, None, "left")[0])
        second = geometry.hull("head_link", points + [0.0125, 0, 0])
        self.assertFalse(geometry.clear({}, None, "left")[0])

    def test_asymmetric_cup_support_uses_same_convex_vertices_as_the_sweep(self):
        from copy import deepcopy

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

        geometry = RobotGeometry.__new__(RobotGeometry)
        geometry.margin = 0.003
        geometry.colliders = []
        geometry.self_pairs = {"left": np.empty((0, 2), dtype=int)}
        geometry.active_indices = {"left": np.array([], dtype=int)}
        pose = np.eye(4)
        pose[:3, 3] = [0.4, 0, 0]
        dummy = geometry.hull("distant_robot", np.array([[x, y, z] for x in [9, 10] for y in [9, 10] for z in [9, 10]]))
        geometry.world = lambda *args: ([dummy], {"hand": pose})
        vertices = np.array(
            [
                [x + 0.4, y, z]
                for x, y in [(0.04, 0), (-0.02, 0.03), (-0.02, -0.03), (0.04, 0.015)]
                for z in [0.002, 0.1]
            ]
        )
        cup = geometry.hull("source_cup", vertices)
        table = geometry.hull("table", np.array([[x, y, z] for x in [-1, 1] for y in [-1, 1] for z in [-0.02, 0]]))
        arm = SimpleNamespace(
            arm_key="left",
            robot=SimpleNamespace(ee_link_name="hand"),
            pose=lambda: (pose[:3, 3].copy(), Rotation.identity()),
        )
        expert = OpposedPinchPour.__new__(OpposedPinchPour)
        expert.arms, expert.objects, expert.grasp_hand = [arm], ["source_cup"], {"left": np.zeros(20)}
        expert.arm_mesh_guard = SimpleNamespace(geometry=geometry)
        expert.table_hull = table
        expert.case = {}
        expert.collision_hulls = lambda label: [cup]
        expert.refresh_scene_guard(arm)
        carried = expert.arm_mesh_guard.scene_carried
        self.assertTrue(geometry.clear({}, None, "left", obstacles=[table], carried=carried)[0])
        wrong = deepcopy(carried)
        wrong[0]["support_contacts"]["table"]["initial_center_xy"] = ((cup["lo"] + cup["hi"]) / 2)[:2].tolist()
        self.assertFalse(geometry.clear({}, None, "left", obstacles=[table], carried=wrong)[0])
        pose[0, 3] += 0.003
        self.assertFalse(geometry.clear({}, None, "left", obstacles=[table], carried=carried)[0])
        expert.case["preserve_carried_airborne"] = True
        expert.table = 0.0
        expert.gate = SimpleNamespace(lifted=set(), min_lift=0.05)
        expert.refresh_scene_guard(arm)
        self.assertNotIn("minimum_bottom_z", expert.arm_mesh_guard.scene_carried[0])
        expert.gate.lifted.add("source_cup")
        expert.refresh_scene_guard(arm)
        self.assertAlmostEqual(expert.arm_mesh_guard.scene_carried[0]["minimum_bottom_z"], 0.056)
        self.assertTrue(expert.arm_mesh_guard.additional_bridge_pitches)

    def test_carried_height_floor_rejects_low_middle_of_clear_endpoint_segment(self):
        geometry = RobotGeometry.__new__(RobotGeometry)
        geometry.margin = 0.003
        geometry.self_pairs = {"left": np.empty((0, 2), dtype=int)}
        dummy = geometry.hull("far_robot", np.array([[x, y, z] for x in [9, 10] for y in [9, 10] for z in [9, 10]]))

        def world(joints, base):
            pose = np.eye(4)
            pose[2, 3] = 0.1 - 0.1 * np.sin(np.pi * joints["left_motion"])
            return [dummy], {"hand": pose}

        geometry.world = world
        points = [[x, y, z] for x in [-0.01, 0.01] for y in [-0.01, 0.01] for z in [0, 0.01]]
        body = dict(name="source_cup", anchor_link="hand", vertices_local=points, minimum_bottom_z=0.05)
        for value in [0.0, 1.0]:
            self.assertTrue(geometry.clear({"left_motion": value}, None, "left", carried=[body])[0])
        passed, report = geometry.certify_segment(
            {"left_motion": 0.0}, {"left_motion": 1.0}, None, "left", carried=[body]
        )
        self.assertFalse(passed)
        self.assertEqual(report["kind"], "carried_object_airborne_clearance")
        self.assertLess(report["bottom_z"], report["minimum_bottom_z"])
        body.pop("minimum_bottom_z")
        self.assertTrue(geometry.clear({"left_motion": 0.5}, None, "left", carried=[body])[0])

    def test_high_carry_bridge_is_certified_inside_native_planning_bounds(self):
        guard = ArmMeshGuard.__new__(ArmMeshGuard)
        names = ["left_" + str(i) for i in range(7)]
        arm = SimpleNamespace(arm_key="left", robot=SimpleNamespace(arm_joints_name=names))
        guard.snapshot = lambda arm: (dict.fromkeys(names, 0.0), [0, 0, 0, 1, 0, 0, 0])
        planner = SimpleNamespace(lower=np.full(7, -2.0), upper=np.full(7, 2.0))
        guard.expert = SimpleNamespace(planners={"left": planner})
        guard.additional_bridge_pitches = (-9.0, -1.2)

        def clear(state, *args, **kwargs):
            bad = -0.4 < state[names[0]] < -0.1 and state[names[1]] > 0.6
            return not bad, dict(kind="fixture_obstacle")

        guard.geometry = SimpleNamespace(clear=clear, certify_segment=Mock(return_value=(True, {"samples": 2})))
        goal = np.array([-0.5, 1.0, 0, 0, 0, 0, 0])
        path = guard.path(arm, np.zeros(7), goal)
        self.assertEqual(path[0][0], -1.2)
        self.assertTrue(all(np.all(q >= planner.lower) and np.all(q <= planner.upper) for q in path))
        self.assertEqual(guard.geometry.certify_segment.call_count, 2)
        self.assertTrue(guard.report["rejections"])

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
            self.assertTrue(
                geometry.clear(
                    dict(right_slide=0.05),
                    base,
                    "right",
                    obstacles=[blocker],
                    allowed_pairs=[("held", "blocker")],
                    carried=[held],
                )[0]
            )
            self.assertFalse(
                geometry.clear(
                    dict(right_slide=0.05),
                    base,
                    "right",
                    obstacles=[blocker],
                    allowed_pairs=[("held", "other")],
                    carried=[held],
                )[0]
            )
            robot_blocker = geometry.hull("blocker", vertices + [0.4, 0, 0.4])
            valid, reason = geometry.clear(
                dict(right_slide=0.05),
                base,
                "right",
                obstacles=[robot_blocker],
                allowed_pairs=[("held", "blocker")],
                carried=[held],
            )
            self.assertFalse(valid)
            self.assertEqual(reason["kind"], "scene_clearance")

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

    def test_safe_preferred_pose_is_rechecked_without_optimizer_branch_drift(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.pose_plan import PosePlanner

        def fk(values):
            result = np.eye(4)
            result[0, 3] = values[0]
            return result

        planner = PosePlanner.__new__(PosePlanner)
        planner.arm = SimpleNamespace(
            q=lambda: np.zeros(7), pose=lambda: (np.zeros(3), Rotation.identity()), REACH=np.zeros(3)
        )
        planner.chain = SimpleNamespace(fk=fk)
        planner.lower, planner.upper = np.full(7, -3.0), np.full(7, 3.0)
        planner.previous_goal, planner.goal_cache = None, {}
        preferred = np.array([0.997, 0.2, 0, 0, 0, 0, 0])
        planner.preferred_seeds = [preferred.copy()]
        planner.solution_filter = Mock(side_effect=lambda values: abs(values[1] - 0.2) < 0.01)
        target = np.array([1.0, 0, 0])
        with patch("scripts.dexhands.bench.pose_plan.least_squares") as optimizer:
            result = planner.solve(target, Rotation.identity())
            optimizer.assert_not_called()
        np.testing.assert_array_equal(result, preferred)
        planner.goal_cache.clear()
        planner.lower[1] = preferred[1] + 1e-8
        with patch("scripts.dexhands.bench.pose_plan.least_squares") as optimizer:
            result = planner.solve(target, Rotation.identity())
            optimizer.assert_not_called()
        self.assertGreaterEqual(result[1], planner.lower[1])
        self.assertTrue(planner.last_report["reused_preferred_goal"])
        self.assertGreater(planner.solution_filter.call_count, 0)
        planner.goal_cache.clear()
        planner.solution_filter = lambda values: False
        with patch(
            "scripts.dexhands.bench.pose_plan.least_squares",
            side_effect=lambda fun, start, **kwargs: SimpleNamespace(x=start, fun=fun(start)),
        ) as optimizer:
            self.assertIsNone(planner.solve(target, Rotation.identity()))
            self.assertGreater(optimizer.call_count, 0)

    def test_pose_planner_preserves_geometry_rejection_details(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.pose_plan import PosePlanner

        planner = PosePlanner.__new__(PosePlanner)
        planner.arm = SimpleNamespace(
            q=lambda: np.zeros(7), pose=lambda: (np.zeros(3), Rotation.identity()), REACH=np.zeros(3)
        )
        planner.chain = SimpleNamespace(fk=lambda values: np.eye(4))
        planner.lower, planner.upper = np.full(7, -3.0), np.full(7, 3.0)
        planner.previous_goal, planner.goal_cache, planner.preferred_seeds = None, {}, []
        reason = dict(kind="scene_clearance", first="r_wrist", second="phone")
        planner.solution_filter = lambda values: (False, reason)
        with patch(
            "scripts.dexhands.bench.pose_plan.least_squares",
            side_effect=lambda fun, start, **kwargs: SimpleNamespace(x=start, fun=fun(start)),
        ):
            self.assertIsNone(planner.solve(np.zeros(3), Rotation.identity()))
        self.assertEqual(planner.last_report["failure_stage"], "geometry")
        self.assertEqual(planner.last_report["geometry_rejection"], reason)
        planner.solution_filter = lambda values: (True, None)
        self.assertIsNotNone(planner.solve(np.zeros(3), Rotation.identity()))
        self.assertIsNone(planner.last_report["failure_stage"])
        self.assertIsNone(planner.last_report["geometry_rejection"])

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


def test_precise_contact_target_resolves_a_three_millimetre_preferred_pose():
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.pose_plan import PosePlanner

    def fk(values):
        pose = np.eye(4)
        pose[0, 3] = values[0]
        return pose

    planner = PosePlanner.__new__(PosePlanner)
    planner.arm = SimpleNamespace(
        q=lambda: np.zeros(7), pose=lambda: (np.zeros(3), Rotation.identity()), REACH=np.zeros(3)
    )
    planner.chain = SimpleNamespace(fk=fk)
    planner.lower, planner.upper = np.full(7, -3.0), np.full(7, 3.0)
    planner.previous_goal, planner.goal_cache = None, {}
    preferred = np.array([0.997, 0, 0, 0, 0, 0, 0])
    planner.preferred_seeds = [preferred]
    planner.solution_filter = None
    assert planner.solve(np.array([1.0, 0, 0]), Rotation.identity())[0] == preferred[0]
    planner.goal_cache.clear()
    planner.position_tolerance_m = 0.0005
    planner.angle_tolerance_deg = 0.5
    result = planner.solve(np.array([1.0, 0, 0]), Rotation.identity())
    assert abs(result[0] - 1) < 0.0005
    assert planner.last_report["reused_preferred_goal"] is False
    assert planner.last_report["position_tolerance_m"] == 0.0005
