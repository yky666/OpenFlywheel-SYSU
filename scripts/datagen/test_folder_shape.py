import math
import unittest

import numpy as np

from scripts.g1d.folder_runtime.shape import reconstruct


class A4FolderCriteria(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shape = dict(
            id="fixture",
            sha256="fixture",
            points=np.array([[x, y, z] for x in (-0.1175, 0.1175) for y in (-0.16, 0.16) for z in (-0.008, 0.008)]),
        )

    def raw(self):
        return dict(
            geometry_profile_id=self.shape["id"],
            folder_geometry_sha256=self.shape["sha256"],
            folder_pose=[0, 0, 0.690, 1, 0, 0, 0],
            folder_home_pose=[0, 0, 0.68075, 1, 0, 0, 0],
            initial_folder_pose=[0, -0.12, 0.690, 1, 0, 0, 0],
            active_gripper_contacts=[],
            finger_positions=[-0.02, -0.02],
            linear_velocity=[0, 0, 0],
            angular_velocity=[0, 0, 0],
            target_max_impulse=0.006,
            max_forbidden_impulse=0.0,
            contact_sensor_error=None,
            table_top_m=0.680,
            target_net_impulse=[0, 0, 0.006],
            robot_target_impulse=[0, 0, 0],
            base_pose=[0, 0, 0, 1, 0, 0, 0],
            initial_base_pose=[0, 0, 0, 1, 0, 0, 0],
            active_joint_velocity=[0] * 7,
            active_joint_acceleration=[0] * 7,
            actual_arm_positions={"left_arm_joint_state": [0] * 7, "right_arm_joint_state": [0] * 7},
            initial_arm_positions={"left_arm_joint_state": [0] * 7, "right_arm_joint_state": [0] * 7},
            motion_limit_latched=False,
        )

    def test_complete_supported_release(self):
        m = reconstruct(self.raw(), self.shape)["folder"]
        self.assertTrue(all(m[k] for k in ("inside_target", "supported", "released", "stable", "intact")))

    def test_center_and_yaw_tolerance_do_not_admit_protruding_geometry(self):
        r = self.raw()
        angle = math.radians(4.9)
        r["folder_pose"][0] = 0.015
        r["folder_pose"][3:] = [math.cos(angle / 2), 0, 0, math.sin(angle / 2)]
        m = reconstruct(r, self.shape)
        self.assertLess(m["diagnostics"]["position_error_m"], 0.02)
        self.assertLess(m["diagnostics"]["yaw_error_deg"], 5)
        self.assertFalse(m["diagnostics"]["whole_geometry_inside"])
        self.assertFalse(m["folder"]["inside_target"])

    def test_one_finger_is_neither_grasp_nor_release(self):
        r = self.raw()
        r["active_gripper_contacts"] = [["/robot/right_dex1_finger_link_1_tip", "folder"]]
        m = reconstruct(r, self.shape)["folder"]
        self.assertFalse(m["held"])
        self.assertFalse(m["released"])

    def test_bilateral_grasp_requires_same_hand(self):
        r = self.raw()
        r["active_gripper_contacts"] = [
            ["/robot/right_dex1_finger_link_1_tip", "folder"],
            ["/robot/left_dex1_finger_link_2_tip", "folder"],
        ]
        self.assertFalse(reconstruct(r, self.shape)["folder"]["held"])
        r["active_gripper_contacts"][1][0] = "/robot/right_dex1_finger_link_2_tip"
        self.assertTrue(reconstruct(r, self.shape)["folder"]["held"])

    def test_aurora_requires_two_assigned_gels_and_measured_open_release(self):
        r = self.raw()
        r["parallel_finger_prefixes"] = ("right_aurora_positive_gel_link", "right_aurora_negative_gel_link")
        r["finger_positions"] = [0.02, 0.02]
        r["measured_gripper_openings"] = [0.02 / 0.0425] * 2
        r["active_gripper_contacts"] = [["/robot/" + name, "folder"] for name in r["parallel_finger_prefixes"]]
        self.assertTrue(reconstruct(r, self.shape)["folder"]["held"])
        r["active_gripper_contacts"][1][0] = "/robot/left_aurora_negative_gel_link"
        self.assertFalse(reconstruct(r, self.shape)["folder"]["held"])
        r["active_gripper_contacts"] = []
        self.assertFalse(reconstruct(r, self.shape)["folder"]["released"])
        r["measured_gripper_openings"] = [1, 1]
        self.assertTrue(reconstruct(r, self.shape)["folder"]["released"])

    def test_hand_force_does_not_count_as_table_support(self):
        r = self.raw()
        r["robot_target_impulse"] = [0, 0, -0.006]
        self.assertFalse(reconstruct(r, self.shape)["folder"]["supported"])

    def test_airborne_near_goal_does_not_count_as_support(self):
        r = self.raw()
        r["folder_pose"][2] += 0.012
        r["target_net_impulse"] = [0, 0, 0]
        m = reconstruct(r, self.shape)["folder"]
        self.assertTrue(m["inside_target"])
        self.assertFalse(m["supported"])

    def test_root_lift_does_not_credit_low_corner(self):
        r = self.raw()
        r["folder_pose"][2] += 0.04
        r["folder_pose"][3:] = [2**-0.5, 2**-0.5, 0, 0]
        self.assertLess(reconstruct(r, self.shape)["folder"]["lift_m"], 0.03)

    def test_unsafe_impulse_and_geometry_tamper_fail(self):
        r = self.raw()
        r["target_max_impulse"] = 0.51
        self.assertFalse(reconstruct(r, self.shape)["folder"]["intact"])
        r["folder_geometry_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            reconstruct(r, self.shape)


if __name__ == "__main__":
    unittest.main()
