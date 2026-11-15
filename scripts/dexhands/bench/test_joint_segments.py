import unittest

import numpy as np

from scripts.dexhands.bench.joint_segments import JointSegments, segment_references


class JointSegmentsTests(unittest.TestCase):
    def test_reference_arrives_without_exceeding_existing_conservative_rates(self):
        start, goal = np.zeros(7), np.array([1.5, -0.8, 0.2, -2.0, 0.4, -0.4, 0.1])
        samples = np.array([start, *[q for q, _ in segment_references(start, goal, 60)]])
        velocity = np.diff(samples, axis=0) * 30
        acceleration = np.diff(velocity, axis=0) * 30
        np.testing.assert_allclose(samples[-1], goal)
        self.assertLessEqual(float(np.abs(velocity).max()), 0.4)
        self.assertLessEqual(float(np.abs(acceleration).max()), 0.6)

    def test_small_segment_retimes_without_relaxing_motion_bounds(self):
        start, goal = np.zeros(7), np.array([0.02, -0.01, 0, 0, 0, 0, 0])
        samples = np.array([start, *[q for q, _ in segment_references(start, goal, 12)]])
        self.assertLess(len(samples), 20)
        self.assertLessEqual(float(np.abs(np.diff(samples, axis=0) * 30).max()), 0.4)
        self.assertLessEqual(float(np.abs(np.diff(samples, n=2, axis=0) * 900).max()), 0.6)

    def test_blocked_path_preserves_actual_geometry_rejection(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        guard = SimpleNamespace(report={"passed": False, "rejections": [{"kind": "scene_clearance", "b": "table"}]})
        guard.path = Mock(side_effect=RuntimeError("No source-mesh-clear arm path"))
        arm = SimpleNamespace(arm_key="right", grip_key="hand", q=lambda: np.zeros(7))
        planner = SimpleNamespace(solve=lambda *args: np.ones(7) * 0.1, last_report={})
        expert = SimpleNamespace(
            planners={"right": planner}, planning_reports={}, hand={"hand": np.zeros(20)}, arm_mesh_guard=guard
        )
        with self.assertRaises(RuntimeError):
            next(JointSegments.move(expert, arm, None, None, np.zeros(20), 12, "lift"))
        self.assertEqual(expert.planning_reports["lift_mesh_sweep"], guard.report)

    def test_nonfinite_or_wrong_dimension_is_rejected(self):
        for goal in [np.ones(6), np.full(7, np.nan)]:
            with self.assertRaises(ValueError):
                list(segment_references(np.zeros(7), goal, 60))


if __name__ == "__main__":
    unittest.main()
