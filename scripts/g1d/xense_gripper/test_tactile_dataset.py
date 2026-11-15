"""Reject unmatched pre-action samples before dataset creation."""

import json
from pathlib import Path
import tempfile
import unittest

from scripts.g1d.xense_gripper.tactile_dataset import verified_recording_frames


class RecordingReceiptTests(unittest.TestCase):
    def check_receipt(self, receipt, ids=(0, 1)):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "frames.jsonl").write_text("".join(json.dumps(dict(frame_id=i)) + "\n" for i in ids))
            (root / "recording_complete.json").write_text(json.dumps(receipt))
            return verified_recording_frames(root)

    def test_completed_actions_and_legacy_receipt(self):
        self.assertEqual(len(self.check_receipt(dict(frames=2, executed_frames=2))), 2)
        self.assertEqual(len(self.check_receipt(dict(frames=2))), 2)

    def test_failed_action_or_noncontiguous_samples(self):
        for receipt, ids in [
            (dict(frames=2, executed_frames=1), (0, 1)),
            (dict(frames=3), (0, 1)),
            (dict(frames=2), (0, 2)),
        ]:
            with self.assertRaises(ValueError):
                self.check_receipt(receipt, ids)


if __name__ == "__main__":
    unittest.main()
