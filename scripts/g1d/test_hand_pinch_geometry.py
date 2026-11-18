"""Fixed-axis pinch geometry tests; no physical success is inferred."""

import json
from pathlib import Path
import unittest

import numpy as np

from scripts.dexhands.cup_grasp_demo import HANDS
from scripts.g1d.hand_pinch_geometry import HandPinchGeometry


class PinchGeometryTest(unittest.TestCase):
    def test_lateral_axis_preserves_midpoint_and_bounds_on_both_hands(self):
        root = Path(__file__).resolve().parents[2] / "Assets/Robots/g1d_wuji_hand2_2"
        contract = json.loads((root / "model_contract.json").read_text())
        for side, y in [("left", -0.05), ("right", 0.05)]:
            geometry = HandPinchGeometry(root / "robot.urdf", contract["hands"][side])
            for gap in [0.082, 0.065]:
                result = geometry.solve(HANDS["g1d_wuji_hand2_2"].closed, gap, [0.04, y, -0.11])
                points = geometry.points(result["positions_rad"])
                self.assertLess(max(result["endpoint_errors_m"]), 0.002)
                self.assertTrue(result["in_manufacturer_joint_limits"])
                self.assertGreater((points[1] - points[0])[0] * -1, gap - 0.003)
                np.testing.assert_allclose(points.mean(0), [0.04, y, -0.11], atol=0.002)
                self.assertFalse(result["native_grasp_validated"])
                self.assertFalse(result["collision_validated"])
            with self.assertRaises(ValueError):
                geometry.points([float("nan")] * 20)


class NativeContactIdentityTest(unittest.TestCase):
    def test_folder_native_contacts_credit_task_hand_digits_and_keep_other_collisions(self):
        from types import SimpleNamespace

        from scripts.g1d.folder_runtime.contacts import ContactReports

        paths = ["/robot/r_middle", "/robot/l_middle", "/robot/r_ring", "/robot/r_palm"]
        groups = {paths[0]: "middle", paths[1]: "left_middle", paths[2]: "ring"}
        for index, extra, forbidden in [(0, 0, False), (2, 0, False), (1, 0, True), (3, 0, True), (0, 0.02, True)]:
            with self.subTest(body=paths[index], other_contact=extra):
                pair = np.zeros((len(paths), 3))
                pair[index, 0] = 0.01
                net = pair.copy()
                net[index, 1] = extra
                contact = ContactReports.__new__(ContactReports)
                contact.view = SimpleNamespace(
                    sensor_paths=paths,
                    get_net_contact_forces=lambda dt: net,
                    get_contact_force_matrix=lambda dt: pair[:, None, :],
                )
                contact.phone_view = SimpleNamespace(get_net_contact_forces=lambda dt: pair.sum(0))
                contact.torso_view = SimpleNamespace(get_contact_force_matrix=lambda dt: np.zeros((len(paths), 3)))
                contact.self_view = SimpleNamespace(
                    sensor_paths=paths, get_contact_force_matrix=lambda dt: np.zeros((len(paths), len(paths), 3))
                )
                contact.hand_groups = groups
                contact.robot_paths = paths
                contact.phone_path = "/folder"
                contact.max_forbidden_impulse = contact.phone_max_impulse = 0
                contact.seen = False
                contact.error = contact.forbidden_link = None
                contact.sample()
                self.assertIsNone(contact.error)
                self.assertEqual(contact.max_forbidden_impulse > 1e-6, forbidden)
                if index in [0, 2]:
                    self.assertIn((paths[index], "/folder"), contact.phone_contacts())
                if forbidden:
                    self.assertEqual(contact.forbidden_link, paths[index])

    def test_only_registered_opposed_digits_credit_phone_grasp(self):
        from scripts.datagen.original_phone_contacts import contact_metrics

        identity = dict(
            phone_path="/phone",
            box_path="/box",
            cradle_path="/cradle",
            robot_paths=["/robot/r_thumb", "/robot/r_index", "/robot/r_middle"],
        )
        groups = {"/robot/r_thumb": "thumb", "/robot/r_index": "index", "/robot/r_middle": "middle"}

        def rows(*actors):
            return {i: dict(actor0="/phone", actor1=actor) for i, actor in enumerate(actors)}

        self.assertFalse(
            contact_metrics(rows("/robot/r_index", "/robot/r_middle"), **identity, finger_groups=groups)["held"]
        )
        self.assertTrue(
            contact_metrics(rows("/robot/r_thumb", "/robot/r_index"), **identity, finger_groups=groups)["held"]
        )
        self.assertFalse(
            contact_metrics(rows("/foreign/r_thumb", "/robot/r_index"), **identity, finger_groups=groups)["held"]
        )
        # Existing Dex1 callers retain the original bilateral-link requirement.
        identity["robot_paths"] = ["/robot/right_dex1_finger_link_1", "/robot/right_dex1_finger_link_2"]
        self.assertTrue(contact_metrics(rows(*identity["robot_paths"]), **identity)["held"])


class FolderNativeHandTest(unittest.TestCase):
    def test_folder_contact_and_release_keep_geometry_and_support_gates(self):
        from scripts.g1d.folder_runtime.shape import reconstruct

        points = np.array([[x, y, z] for x in [-0.1175, 0.1175] for y in [-0.16, 0.16] for z in [-0.008, 0.008]])
        pose = [0, 0, 0.00875, 1, 0, 0, 0]
        base = [0, 0, 0, 1, 0, 0, 0]
        profile = dict(id="test", sha256="test", points=points)
        raw = dict(
            geometry_profile_id="test",
            folder_geometry_sha256="test",
            folder_pose=pose,
            folder_home_pose=[0, 0, 0, 1, 0, 0, 0],
            initial_folder_pose=pose,
            active_gripper_contacts=[["/r/thumb", "/folder"], ["/r/index", "/folder"]],
            target_net_impulse=[0, 0, 0.001],
            robot_target_impulse=[0, 0, 0],
            linear_velocity=[0, 0, 0],
            angular_velocity=[0, 0, 0],
            base_pose=base,
            initial_base_pose=base,
            active_joint_velocity=[0] * 7,
            active_joint_acceleration=[0] * 7,
            actual_arm_positions={"left": [0] * 7, "right": [0] * 7},
            initial_arm_positions={"left": [0] * 7, "right": [0] * 7},
            finger_positions=[[0] * 20, [0] * 20],
            max_forbidden_impulse=0,
            target_max_impulse=0.01,
            motion_limit_latched=False,
            table_top_m=0,
            contact_sensor_error=None,
            dexterous_finger_groups={"/r/thumb": "thumb", "/r/index": "index", "/r/middle": "middle"},
            measured_pinch_gaps_m=[0.04, 0.036],
        )
        metrics = reconstruct(raw, profile)["folder"]
        self.assertTrue(metrics["held"])
        self.assertTrue(metrics["inside_target"])
        self.assertTrue(metrics["supported"])
        self.assertFalse(metrics["released"])
        raw["active_gripper_contacts"] = [["/r/index", "/folder"], ["/r/middle", "/folder"]]
        self.assertFalse(reconstruct(raw, profile)["folder"]["held"])
        raw["active_gripper_contacts"] = []
        self.assertTrue(reconstruct(raw, profile)["folder"]["released"])
        raw["measured_pinch_gaps_m"] = [0.04, 0.014]
        self.assertFalse(reconstruct(raw, profile)["folder"]["released"])
        raw["folder_pose"] = [0.021, 0, 0.00875, 1, 0, 0, 0]
        self.assertFalse(reconstruct(raw, profile)["folder"]["inside_target"])


class PadOppositionTest(unittest.TestCase):
    def test_forehand_rejects_reverse_fingers_with_same_inward_palm(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.cup_grasp_demo import side_grasp
        from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

        for side, sign in [("left", -1), ("right", 1)]:
            rotation, reference = side_grasp(HANDS["g1d_wuji_hand2_2"], sign, 0.03)
            check = validate_forehand_frame(rotation, reference, side)
            self.assertGreater(check["fingers_forward_cosine"], 0.99)
            reversed_rotation = Rotation.from_rotvec(rotation.apply([0, sign, 0]) * np.pi) * rotation
            with self.assertRaises(ValueError):
                validate_forehand_frame(reversed_rotation, reference, side)

    def test_forehand_rejects_underhand_palm_and_supports_a_front_diagonal(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.cup_grasp_demo import side_grasp
        from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

        natural, reference = side_grasp(HANDS["g1d_wuji_hand2_2"], 1, 0.03)
        with self.assertRaises(ValueError):
            validate_forehand_frame(Rotation.from_euler("y", 30, degrees=True) * natural, reference, "right")
        yaw = Rotation.from_euler("z", -45, degrees=True)
        forehand = yaw * Rotation.from_euler("y", -30, degrees=True) * natural
        result = validate_forehand_frame(forehand, reference, "right", yaw.apply([1, 0, 0]), yaw.apply([0, 1, 0]))
        self.assertLess(result["palm_up_component"], 0)
        self.assertGreater(result["fingers_forward_cosine"], 0.99)

    def test_forehand_supports_task_defined_downward_fingers(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.cup_grasp_demo import side_grasp
        from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

        for side, sign in [("left", -1), ("right", 1)]:
            natural, reference = side_grasp(HANDS["g1d_wuji_hand2_2"], sign, 0.03)
            downward = Rotation.from_euler("x", -90, degrees=True) * natural
            result = validate_forehand_frame(downward, reference, side, forward_axis=[0, 0, -1])
            self.assertGreater(result["fingers_forward_cosine"], 0.99)
            self.assertGreater(result["palm_inward_cosine"], 0.99)
            with self.assertRaises(ValueError):
                validate_forehand_frame(downward, reference, side)

    def test_overhand_palm_faces_the_target_from_an_elevated_outside_wrist(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.cup_grasp_demo import side_grasp
        from scripts.g1d.dexterous_prop_adapter import validate_forehand_frame

        natural, _ = side_grasp(HANDS["g1d_wuji_hand2_2"], 1, 0.03)
        rotation = (
            Rotation.from_euler("z", 60, degrees=True)
            * Rotation.from_euler("x", -20, degrees=True)
            * Rotation.from_euler("y", -85, degrees=True)
            * natural
        )
        reference = np.array([0.003, 0.04, -0.13])
        result = validate_forehand_frame(rotation, reference, "right", forward_axis=rotation.apply([0, 0, -1]))
        self.assertGreater(result["palm_toward_target_cosine"], 0)
        self.assertLess(result["palm_inward_cosine"], 0)
        backward_palm = Rotation.from_rotvec(rotation.apply([0, 0, -1]) * np.pi) * rotation
        with self.assertRaises(ValueError):
            validate_forehand_frame(backward_palm, reference, "right", forward_axis=rotation.apply([0, 0, -1]))

    def test_group_solver_retains_all_hand_joints_and_three_surface_witnesses(self):
        from scripts.g1d.hand_pad_geometry import HandPadGeometry

        root = Path(__file__).resolve().parents[2] / "Assets/Robots/g1d_wuji_hand2_2"
        contract = json.loads((root / "model_contract.json").read_text())
        geometry = HandPadGeometry(root / "robot.urdf", contract["hands"]["right"], ("index", "middle"))
        seed = np.array(HANDS["g1d_wuji_hand2_2"].closed)
        points, normals = geometry.pad_geometry(seed)
        result = geometry.solve_targets(seed, points, normals)
        self.assertEqual(result["contact_digits"], ["thumb", "index", "middle"])
        self.assertEqual(len(result["positions_rad"]), 20)
        self.assertLess(max(result["endpoint_errors_m"]), 1e-5)
        np.testing.assert_array_equal(result["positions_rad"][12:], seed[12:])
        self.assertFalse(result["native_grasp_validated"])

    def test_source_pad_normals_oppose_on_both_registered_hands(self):
        import xml.etree.ElementTree as ET

        import trimesh

        from scripts.g1d.hand_pad_geometry import HandPadGeometry

        root = Path(__file__).resolve().parents[2] / "Assets/Robots/g1d_wuji_hand2_2"
        contract = json.loads((root / "model_contract.json").read_text())
        for side, y in [("left", -0.06), ("right", 0.06)]:
            geometry = HandPadGeometry(root / "robot.urdf", contract["hands"][side])
            links = {link.get("name"): link for link in ET.parse(root / "robot.urdf").getroot().findall("link")}
            for digit, offset in zip(["thumb", "index"], geometry.pad_offsets):
                mesh_path = root / links[geometry.tips[digit]].find("collision/geometry/mesh").get("filename")
                mesh = trimesh.load(mesh_path, force="mesh").convex_hull
                _, distance, _ = trimesh.proximity.closest_point_naive(mesh, np.asarray(offset).reshape(1, 3))
                self.assertLess(float(distance[0]), 1e-8)
            for gap in [0.085, 0.06]:
                result = geometry.solve(HANDS["g1d_wuji_hand2_2"].closed, gap, [0.02, y, -0.10])
                self.assertLess(max(result["pad_normal_errors_deg"]), 15)
                self.assertLess(abs(result["query_gap_m"] - gap), 0.002)
                self.assertTrue(result["in_manufacturer_joint_limits"])
                self.assertFalse(result["native_grasp_validated"])


if __name__ == "__main__":
    unittest.main()
