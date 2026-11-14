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


if __name__ == "__main__":
    unittest.main()
