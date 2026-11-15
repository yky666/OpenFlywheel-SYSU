"""A rerun must not display an archived attempt's terminal frame or QA."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.dexhands.bench import campaign


class ProgressFreshnessTest(unittest.TestCase):
    def test_running_rerun_discards_old_terminal_fields_and_reports_live_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "queues").mkdir()
            case = dict(
                id="test",
                frames=664,
                error="old failure",
                last_phase="old lift",
                media=["old video"],
                native_task_success=True,
                standard_qa_passed=True,
            )
            (run / "manifest.json").write_text(json.dumps(dict(cases=[case])))
            old = b"[RoboRSR phase] 620 old_lift\n" + b"env0 step: \x1b[92m664 / 2700\x1b[0m\n"
            (run / "queues/test.json").write_text(json.dumps(dict(status="running_job", log_start_offset=len(old))))
            (run / "queues/test.job.log").write_bytes(
                old + b"[RoboRSR phase] 20 align_source_cup\n" + b"env0 step: \x1b[92m42 / 2700\x1b[0m\n"
            )
            with patch.object(campaign, "RUN", run):
                result = campaign.refresh()["cases"][0]
            self.assertNotIn("frames", result)
            self.assertNotIn("error", result)
            self.assertEqual(result["live_frames"], 42)
            self.assertEqual(result["last_phase"], "align_source_cup")
            self.assertFalse(result["native_task_success"])
            self.assertFalse(result["standard_qa_passed"])
            self.assertEqual(result["media"], [])
            (run / "queues/test.job.log").write_bytes(old)
            with patch.object(campaign, "RUN", run):
                starting = campaign.refresh()["cases"][0]
            self.assertNotIn("live_frames", starting)
            self.assertNotIn("last_phase", starting)


if __name__ == "__main__":
    unittest.main()
