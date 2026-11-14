import unittest

import numpy as np

from scripts.dexhands.bench.contact_control import ContactClosure, tracking_bias


class ContactControlTests(unittest.TestCase):
    def test_load_error_compensation_converges_without_changing_drives(self):
        goal, load, bias = np.zeros(7), np.array([0, -0.14, 0, 0, 0, 0, 0]), np.zeros(7)
        commanded = goal.copy()
        for _ in range(60):
            measured = commanded - load
            bias = tracking_bias(bias, commanded, measured)
            commanded = goal + bias
        np.testing.assert_allclose(measured, goal, atol=1e-5)
        np.testing.assert_allclose(bias, load, atol=1e-5)

    def test_tracking_bias_is_bounded_and_rejects_nonfinite(self):
        np.testing.assert_allclose(tracking_bias(np.zeros(7), np.ones(7) * 20, np.zeros(7)), 0.22)
        with self.assertRaises(ValueError):
            tracking_bias(np.zeros(7), np.full(7, np.nan), np.zeros(7))

    def test_contacted_digit_stops_closing_while_thumb_continues(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(names)
        previous = np.ones(5) * 0.2
        first = closure.update(np.ones(5) * 0.3, previous, ["little"])
        second = closure.update(np.ones(5) * 0.4, first, ["little"])
        self.assertEqual(second[-1], 0.3)
        self.assertEqual(second[0], 0.4)
        third = closure.update(np.ones(5) * 0.6, second, [])
        self.assertEqual(third[-1], 0.3)
        self.assertEqual(third[0], 0.6)
        with self.assertRaises(RuntimeError):
            closure.update(third, third, [], "missing")

    def test_unknown_joint_is_rejected(self):
        with self.assertRaises(ValueError):
            ContactClosure(["palm_motor"])


if __name__ == "__main__":
    unittest.main()
