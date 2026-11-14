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
            (run / "queues/test.json").write_text(json.dumps(dict(status="running_job")))
            (run / "queues/test.job.log").write_bytes(b"env0 step: \x1b[92m42 / 2700\x1b[0m\n")
            with patch.object(campaign, "RUN", run):
                result = campaign.refresh()["cases"][0]
            self.assertNotIn("frames", result)
            self.assertNotIn("error", result)
            self.assertEqual(result["live_frames"], 42)
            self.assertFalse(result["native_task_success"])
            self.assertFalse(result["standard_qa_passed"])
            self.assertEqual(result["media"], [])


if __name__ == "__main__":
    unittest.main()
