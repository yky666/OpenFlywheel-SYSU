from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.cup_hold import finger_hold
from scripts.g1d.xense_gripper.expert import (
    AuroraArm,
    bounded_grippers,
    jaw_gap_step_limit,
    marked_waypoints,
    native_bilateral_grip,
    opening_for_width,
    tcp_offset,
)

ROOT = Path(__file__).resolve().parents[3]


class AuroraExpertTests(unittest.TestCase):
    def test_lift_requires_both_gels_and_measured_force_on_each_assigned_cup(self):
        labels = ("source_cup", "target_cup")
        paths = {label: "/World/" + label for label in labels}
        prefixes = {
            side: tuple(side + "_aurora_" + pad + "_gel_link" for pad in ("positive", "negative"))
            for side in ("left", "right")
        }
        active = {}
        views = {}
        robot_paths = []
        for index, (side, label) in enumerate(zip(("left", "right"), labels)):
            for pad, name in zip(("positive", "negative"), prefixes[side]):
                path = "/World/Robot/" + name
                robot_paths.append(path)
                active[len(active)] = dict(actor0=path, actor1=paths[label])
                forces = np.zeros((1, 2, 3))
                forces[0, index, 0] = 5
                views[side + "_" + pad] = SimpleNamespace(get_contact_force_matrix=lambda dt, value=forces: value)
        contacts = SimpleNamespace(active=active, robot_paths=robot_paths)
        monitor = SimpleNamespace(
            paths=paths,
            assignment=dict(source_cup="left", target_cup="right"),
            finger_prefixes=prefixes,
            contacts=contacts,
        )
        recorder = SimpleNamespace(labels=labels, views=views, dt=1 / 600)
        env = SimpleNamespace(cup_hold=monitor, aurora_tactile_recorder=recorder)
        self.assertTrue(native_bilateral_grip(env))
        view = views["right_negative"]
        original = view.get_contact_force_matrix
        view.get_contact_force_matrix = lambda dt: np.zeros((1, 2, 3))
        self.assertFalse(native_bilateral_grip(env))
        view.get_contact_force_matrix = original
        del active[3]
        self.assertFalse(native_bilateral_grip(env))

    def test_macro_markers_preserve_reference_motion(self):
        rotation = Rotation.identity()
        keys = [(np.array([0.01, 0, 0]), rotation, 1, 3), (np.array([0.01, 0.02, 0]), rotation, 0, 4)]
        original = list(demo.waypoints(np.zeros(3), rotation, keys))
        marked = list(marked_waypoints(np.zeros(3), rotation, keys))
        self.assertEqual([index for index, row in enumerate(marked) if row[3]], [2, 3, 4, 5, 6])
        self.assertEqual([index for index, row in enumerate(marked) if row[4]], [2, 6])
        for before, after in zip(original, marked):
            np.testing.assert_array_equal(before[0], after[0])
            np.testing.assert_array_equal(before[1].as_quat(), after[1].as_quat())
            self.assertEqual(before[2], after[2])

    def test_motor_rate_and_acceleration_bounds(self):
        arm = AuroraArm.__new__(AuroraArm)
        arm.previous_goal = np.zeros(7)
        arm.previous_velocity = np.zeros(7)
        arm.cols = list(range(7))
        arm.key = SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-2.0, 2.0]] * 7])))
        arm.grasp_point = lambda: np.zeros(3)
        arm.pose = lambda: (np.zeros(3), Rotation.identity())
        previous, velocity = np.zeros(7), np.zeros(7)
        for index in range(30):
            with patch.object(demo.Arm, "ik", return_value=np.full(7, (-1.0) ** (index // 10))):
                target = arm.ik(np.zeros(3), Rotation.identity())
            current_velocity = (target - previous) * 30
            self.assertLessEqual(float(np.abs(current_velocity).max()), 0.6000001)
            self.assertLessEqual(float(np.abs((current_velocity - velocity) * 30).max()), 2.000001)
            previous, velocity = target, current_velocity

    def test_stationary_goal_brakes_before_advancing_waypoint(self):
        arm = AuroraArm.__new__(AuroraArm)
        arm.previous_goal = np.zeros(7)
        arm.previous_velocity = np.zeros(7)
        arm.cols = list(range(7))
        arm.key = SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-2.0, 2.0]] * 7])))
        arm.grasp_point = lambda: np.zeros(3)
        arm.pose = lambda: (np.zeros(3), Rotation.identity())
        history = []
        for _ in range(180):
            with patch.object(demo.Arm, "ik", return_value=np.full(7, 0.08)):
                target = arm.ik(np.zeros(3), Rotation.identity())
            history.append(target.copy())
            if np.abs(arm.previous_velocity).max() >= 0.03:
                self.assertFalse(arm.endpoint_reached)
        self.assertLessEqual(float(np.asarray(history).max()), 0.080001)
        np.testing.assert_allclose(history[-1], 0.08, atol=1e-6)
        self.assertTrue(arm.endpoint_reached)

    def test_loaded_tracking_uses_the_existing_expert_settle_tolerance(self):
        arm = AuroraArm.__new__(AuroraArm)
        arm.previous_goal = np.zeros(7)
        arm.previous_velocity = np.zeros(7)
        arm.cols = list(range(7))
        arm.key = SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-2.0, 2.0]] * 7])))
        arm.grasp_point = lambda: np.array([0.0032, 0, 0])
        arm.pose = lambda: (np.zeros(3), Rotation.identity())
        with patch.object(demo.Arm, "ik", return_value=np.zeros(7)):
            arm.ik(np.zeros(3), Rotation.identity())
            self.assertFalse(arm.endpoint_reached)
            arm.position_tolerance_m = demo.C2C_SETTLE_ERR
            arm.ik(np.zeros(3), Rotation.identity())
            self.assertTrue(arm.endpoint_reached)

    def test_registered_tcp_and_physical_opening(self):
        path = ROOT / "real2sim/robot/g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"
        for side in ("left", "right"):
            np.testing.assert_allclose(tcp_offset(path, side), [0.146276923397, 0, 0], atol=1e-12)
        self.assertEqual(opening_for_width(0.03), 1)
        self.assertEqual(opening_for_width(0.084), 1)
        for invalid in [0, -0.01, 0.086, float("nan")]:
            with self.assertRaises(ValueError):
                opening_for_width(invalid)

    def test_gap_preload_stays_inside_registered_jaw_speed(self):
        path = ROOT / "real2sim/robot/g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"
        self.assertAlmostEqual(jaw_gap_step_limit(path), 2 * 0.07 / 30)
        robot = SimpleNamespace(type="target", gripper_joint_indices=[0, 1], gripper_name="left_gripper")
        manager = SimpleNamespace(
            robot_list=[robot],
            robot_key=[SimpleNamespace(data=SimpleNamespace(joint_pos=np.array([[0.04, 0.04]])))],
            process_name=lambda name: name,
        )
        result = bounded_grippers(SimpleNamespace(robot_manager=manager), dict(left_gripper=[0]), 0.003)
        self.assertAlmostEqual(result["left_gripper"][0] * 0.085, 0.077)
        self.assertLess(0.003 / 2 * 30, 0.07)

    def test_native_hold_requires_both_registered_gels_on_the_same_cup(self):
        prefixes = ("left_aurora_positive_gel_link", "left_aurora_negative_gel_link")
        positive, negative = ["/World/Robot/" + name for name in prefixes]
        cup = "/World/source_cup"
        rows = {1: dict(actor0=positive, actor1=cup), 2: dict(actor0=cup, actor1=negative)}
        self.assertTrue(finger_hold(rows, cup, "left", [positive, negative], prefixes))
        self.assertFalse(finger_hold(rows, cup, "left", [positive, negative]))
        self.assertFalse(finger_hold({1: rows[1]}, cup, "left", [positive, negative], prefixes))
        rows[2]["actor0"] = "/World/target_cup"
        self.assertFalse(finger_hold(rows, cup, "left", [positive, negative], prefixes))

    def test_original_dex_hold_still_uses_both_fingers(self):
        cup = "/World/cup"
        fingers = ["/World/Robot/right_dex1_finger_link_" + str(index) for index in (1, 2)]
        rows = {index: dict(actor0=path, actor1=cup) for index, path in enumerate(fingers)}
        self.assertTrue(finger_hold(rows, cup, "right", fingers))
        self.assertFalse(finger_hold(rows, cup, "left", fingers))


if __name__ == "__main__":
    unittest.main()
