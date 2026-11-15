import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.folder_runtime.alignment import PinchStability, parallel_error, parallel_hand


class FolderParallelTests(unittest.TestCase):
    def test_parallel_projection_keeps_jaws_parallel_during_in_plane_search(self):
        for tilt in (20, -40, 50):
            for yaw in (0, 15, -30, 90):
                hand = Rotation.from_euler("y", tilt, degrees=True)
                corrected = parallel_hand(hand, [0, 0, 1], [0, 0, 1], yaw)
                self.assertLess(parallel_error(corrected.apply([0, 0, 1]), [0, 0, 1]), 1e-5)

    def test_lost_contact_resets_consecutive_pre_lift_stability(self):
        gate = PinchStability()
        hand = np.array([0, 0, 0, 1, 0, 0, 0])
        folder = np.array([0, 0, 0.1, 1, 0, 0, 0])
        for _ in range(29):
            self.assertFalse(gate.update(True, hand, folder, 0, 0, 0))
        self.assertFalse(gate.update(False, hand, folder, 0, 0, 0))
        for _ in range(29):
            self.assertFalse(gate.update(True, hand, folder, 0, 0, 0))
        self.assertTrue(gate.update(True, hand, folder, 0, 0, 0))

    def test_parallel_grip_with_relative_sliding_is_not_stable(self):
        gate = PinchStability()
        hand = np.array([0, 0, 0, 1, 0, 0, 0])
        for step in range(60):
            folder = np.array([step * 0.0006, 0, 0.1, 1, 0, 0, 0])
            self.assertFalse(gate.update(True, hand, folder, 0, 0.018, 0))
        self.assertLess(gate.longest, 30)


def test_native_pose_speed_rejects_duplicate_controls_and_measures_real_motion():
    import pytest

    from scripts.g1d.folder_runtime.alignment import NativePoseSpeed

    speed = NativePoseSpeed()
    origin = [0, 0, 0, 1, 0, 0, 0]
    assert speed.update(10, origin) is None
    with pytest.raises(ValueError, match="distinct consecutive"):
        speed.update(10, origin)
    linear, angular = speed.update(11, [0.001, 0, 0, 1, 0, 0, 0])
    assert linear == pytest.approx(0.03)
    assert angular == 0
    with pytest.raises(ValueError, match="distinct consecutive"):
        speed.update(13, origin)
