import unittest

import numpy as np

from scripts.dexhands.bench.joint_segments import segment_references


class JointSegmentsTests(unittest.TestCase):
    def test_reference_arrives_without_exceeding_existing_conservative_rates(self):
        start, goal = np.zeros(7), np.array([1.5, -0.8, 0.2, -2.0, 0.4, -0.4, 0.1])
        samples = np.array([start, *[q for q, _ in segment_references(start, goal, 60)]])
        velocity = np.diff(samples, axis=0) * 30
        acceleration = np.diff(velocity, axis=0) * 30
        np.testing.assert_allclose(samples[-1], goal)
        self.assertLessEqual(float(np.abs(velocity).max()), 0.4)
        self.assertLessEqual(float(np.abs(acceleration).max()), 0.6)

    def test_nonfinite_or_wrong_dimension_is_rejected(self):
        for goal in [np.ones(6), np.full(7, np.nan)]:
            with self.assertRaises(ValueError):
                list(segment_references(np.zeros(7), goal, 60))


if __name__ == "__main__":
    unittest.main()
