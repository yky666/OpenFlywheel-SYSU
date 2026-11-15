from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.beans_feedback import FeedbackPour
from scripts.dexhands.bench.grasp_gate import GraspFailure
from scripts.dexhands.bench.joint_segments import JointSegments


class Expert(JointSegments, FeedbackPour):
    def check_held(self):
        pass


class Test(unittest.TestCase):
    def fixture(self, admit):
        e = Expert.__new__(Expert)
        e.hold = {"right": np.ones(7) * 0.1}
        e.bias = {"right": np.zeros(7)}
        e.velocity = {"right": np.zeros(7)}
        e.hand = {"hand": np.zeros(20)}
        e.grasp_hand = {}
        e.planning_reports = {}
        e.telemetry = SimpleNamespace(sample=lambda: {"target": {"height": 0}})
        a = SimpleNamespace(
            arm_key="right",
            grip_key="hand",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.array([0, 0, 0.8]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
            cols=np.arange(7),
            key=SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-2, 2]] * 7]))),
        )
        e.planners = {
            "right": SimpleNamespace(
                lower=np.ones(7) * -2,
                upper=np.ones(7) * 2,
                solution_filter=object(),
                goal_cache={},
                solve=lambda *args: np.ones(7) * 1.8,
                last_report={},
            )
        }
        e.arm_mesh_guard = SimpleNamespace(certify_direct=Mock(return_value=admit), report={})
        return e, a

    def test_certificate_covers_sent_biased_rate_limited_command(self):
        e, a = self.fixture(True)
        before = e.planners["right"].solution_filter
        action = next(e.feedback_lift(a, np.array([0, 0, 1]), np.zeros(20), "lift", "target", Mock(), 0.04))
        np.testing.assert_allclose(action["right"], np.ones(7) * (0.1 + 0.02 / 30))
        np.testing.assert_array_equal(e.arm_mesh_guard.certify_direct.call_args.args[2], action["right"])
        self.assertIs(e.planners["right"].solution_filter, before)

    def test_rejected_certificate_leaves_servo_state_unchanged(self):
        e, a = self.fixture(False)
        before = e.planners["right"].solution_filter
        with self.assertRaises(GraspFailure):
            next(e.feedback_lift(a, np.array([0, 0, 1]), np.zeros(20), "lift", "target", Mock(), 0.04))
        np.testing.assert_array_equal(e.hold["right"], np.ones(7) * 0.1)
        np.testing.assert_array_equal(e.bias["right"], np.zeros(7))
        np.testing.assert_array_equal(e.velocity["right"], np.zeros(7))
        self.assertIs(e.planners["right"].solution_filter, before)


if __name__ == "__main__":
    unittest.main()
