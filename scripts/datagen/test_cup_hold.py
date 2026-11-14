"""Reject wrong-hand/one-finger contact and low corners of tilted cups."""

import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.cup_hold import finger_hold, world_bottom


class CupHoldTests(unittest.TestCase):
    def test_object_specific_distinct_two_finger_contacts(self):
        def pair(index, side="left", obj="/cup_a"):
            return {"actor0": obj, "actor1": f"/robot/{side}_dex1_finger_link_{index}_tip"}

        active = {0: pair(1), 1: pair(2)}
        self.assertTrue(finger_hold(active, "/cup_a", "left"))
        self.assertFalse(finger_hold(active, "/cup_a", "right"))
        self.assertFalse(finger_hold(active, "/cup_b", "left"))
        self.assertFalse(finger_hold({0: pair(1), 1: pair(2, obj="/cup_b")}, "/cup_a", "left"))
        self.assertFalse(finger_hold({0: pair(1), 1: pair(2, side="right")}, "/cup_a", "left"))

    def test_airborne_requires_lowest_rotated_corner(self):
        points = np.asarray([[x, y, z] for x in (-0.05, 0.05) for y in (-0.05, 0.05) for z in (0, 0.1)])
        q = Rotation.from_euler("y", 60, degrees=True).as_quat()[[3, 0, 1, 2]]
        bottom = world_bottom(np.r_[[0, 0, 0.72], q], points)
        self.assertLess(bottom, 0.68)
        self.assertAlmostEqual(world_bottom([0, 0, 0.72, 1, 0, 0, 0], points), 0.72)
