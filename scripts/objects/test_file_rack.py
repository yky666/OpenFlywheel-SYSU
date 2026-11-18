"""Regression checks for cavities, target slots and release acceptance."""

import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
from PIL import Image
import pytest

pytest.importorskip("pxr")
from pxr import Usd, UsdPhysics

from scripts.g1d.folder_rack import RackPlacementJudge
from scripts.objects.file_rack_geometry import DEPTH, FLOOR, HEIGHT, WIDTH, placement_metrics, slot_bounds
from scripts.objects.make_file_rack import build, main


def folder_corners(slot=1):
    bounds = slot_bounds(slot)
    centre = bounds.mean(axis=0)
    centre[2] = bounds[0, 2] + 0.16
    return np.array(list(itertools.product([-0.008, 0.008], [-0.1175, 0.1175], [-0.16, 0.16]))) + centre


class FileRackTests(unittest.TestCase):
    def test_dimensions_and_open_slots(self):
        mesh, hulls = build()
        np.testing.assert_allclose(mesh.extents, [WIDTH, DEPTH, HEIGHT], atol=1e-8)
        for slot in range(3):
            lower, upper = slot_bounds(slot)
            probe = (lower + upper) / 2
            for hull in hulls:
                # Generated collision pieces are axis-aligned boxes.
                self.assertFalse(np.all(probe > hull.bounds[0]) and np.all(probe < hull.bounds[1]))
            self.assertTrue(placement_metrics(folder_corners(slot), slot)["inside_slot"])
        self.assertEqual(FLOOR, 0.004)

    def test_native_metadata_and_packaged_textures(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            photo = root / "photo.jpg"
            Image.new("RGB", (1200, 1200), "white").save(photo)
            output = root / "asset"
            with patch("sys.argv", ["make_file_rack", "--photo", str(photo), "--output", str(output)]):
                main()
            metadata = json.loads((output / "metadata.json").read_text())
            self.assertEqual(metadata["physics"]["size"], [WIDTH, DEPTH, HEIGHT])
            self.assertEqual(metadata["measurements_mm"], {"宽度": 252, "深度": 257, "高度": 275})
            self.assertEqual(len(metadata["geometry"]["aligned_bbox"]["vertices"]), 8)
            stage = Usd.Stage.Open(str(output / "object.usdz"))
            self.assertAlmostEqual(UsdPhysics.MassAPI(stage.GetDefaultPrim()).GetMassAttr().Get(), 0.4, places=6)
            with zipfile.ZipFile(output / "object.usdz") as archive:
                for index in range(3):
                    self.assertIn(f"textures/label_{index}.png", archive.namelist())

    def test_wrong_slot_and_penetration(self):
        self.assertFalse(placement_metrics(folder_corners(0), 1)["inside_slot"])
        self.assertFalse(placement_metrics(folder_corners() - [0, 0, 0.01])["on_floor"])
        self.assertGreater(folder_corners()[:, 2].max(), HEIGHT / 2)

    def test_native_contact_and_hold_required(self):
        judge = RackPlacementJudge()
        frame = dict(
            corners_in_rack=folder_corners(),
            bottom_lift_m=0.04,
            grasp_contact=True,
            rack_support_contact=False,
            hand_released=False,
            hand_clearance_m=0,
            linear_speed_m_s=0,
            angular_speed_rad_s=0,
            folder_upright_deg=0,
            rack_tilt_deg=0,
            robot_safe=True,
        )
        for _ in range(15):
            self.assertFalse(judge.update(**frame))
        frame.update(
            bottom_lift_m=0, grasp_contact=False, rack_support_contact=True, hand_released=True, hand_clearance_m=0.04
        )
        for _ in range(29):
            self.assertFalse(judge.update(**frame))
        self.assertTrue(judge.update(**frame))
        frame["rack_support_contact"] = False
        self.assertFalse(judge.update(**frame))
        frame.update(rack_support_contact=True, robot_safe=False)
        self.assertFalse(judge.update(**frame))
        frame["robot_safe"] = True
        for _ in range(35):
            self.assertFalse(judge.update(**frame))


if __name__ == "__main__":
    unittest.main()
