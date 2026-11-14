import json
from pathlib import Path
import unittest

import numpy as np

from scripts.datagen.original_phone_geometry import resting_support


class RestingPhoneSupportTests(unittest.TestCase):
    def test_camera_bump_uses_a_support_plane_instead_of_a_flat_drop(self):
        points = np.array(
            [[x, y, z] for x in [-0.04, 0.04] for y in [-0.08, 0.08] for z in [-0.005, 0.005]]
            + [[-0.01, 0.06, -0.011], [0.01, 0.06, -0.011]]
        )
        orientation, proposal = resting_support(points)
        self.assertGreater(proposal["tilt_deg"], 1)
        self.assertLess(proposal["tilt_deg"], 5)
        transformed = orientation.apply(points)
        face = transformed[proposal["support_face"]]
        self.assertLess(float(np.ptp(face[:, 2])), 1e-8)
        self.assertGreaterEqual(float(transformed[:, 2].min()), float(face[:, 2].min()) - 1e-8)
        self.assertGreaterEqual(proposal["com_barycentric_margin"], -1e-7)
        self.assertFalse(proposal["native_validated"])

    def test_registered_phone_geometry_has_a_bounded_proposal(self):
        path = Path(__file__).with_name("original_phone_geometry_profile.json")
        points = json.loads(path.read_text())["points_local"]
        orientation, proposal = resting_support(points)
        world = orientation.apply(points)
        face = world[proposal["support_face"]]
        self.assertLess(float(np.ptp(face[:, 2])), 1e-7)
        self.assertGreaterEqual(float(world[:, 2].min()), float(face[:, 2].min()) - 1e-7)
        self.assertLessEqual(proposal["tilt_deg"], 5)
        self.assertFalse(proposal["native_validated"])

    def test_bad_geometry_is_rejected(self):
        with self.assertRaises(ValueError):
            resting_support([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, np.nan]])

    def test_measured_com_outside_support_polygon_is_rejected(self):
        points = np.array([[x, y, z] for x in [-0.04, 0.04] for y in [-0.08, 0.08] for z in [-0.005, 0.005]])
        with self.assertRaises(ValueError):
            resting_support(points, center_of_mass=[0.2, 0, 0])
        _, proposal = resting_support(points, center_of_mass=[0.01, 0.02, 0])
        self.assertEqual(proposal["center_of_mass_local_m"], [0.01, 0.02, 0.0])
