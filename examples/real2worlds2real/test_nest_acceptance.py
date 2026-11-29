"""Native contact lifecycle regression: sleeping contacts emit no new impulses."""

import unittest
from nest_acceptance import NativeSupportLedger


class NativeSupportTest(unittest.TestCase):
    def test_speculative_contact_is_not_support(self):
        receipt = NativeSupportLedger()
        receipt.observe(False, 0.0, 1)
        self.assertFalse(receipt.qualified(True))

    def test_sleep_retains_proven_active_support(self):
        receipt = NativeSupportLedger()
        receipt.observe(False, 0.02, 10)
        for step in range(11, 150):
            receipt.observe(False, 0.0, step)
            self.assertTrue(receipt.qualified(True))
        self.assertEqual(receipt.control_step, 10)

    def test_lost_contact_invalidates_receipt(self):
        receipt = NativeSupportLedger()
        receipt.observe(False, 0.02, 10)
        receipt.observe(True, 0.0, 11)
        receipt.observe(False, 0.0, 12)
        self.assertFalse(receipt.qualified(True))
        receipt.observe(False, 0.01, 13)
        self.assertTrue(receipt.qualified(True))
        self.assertFalse(receipt.qualified(False))


if __name__ == "__main__":
    unittest.main()
