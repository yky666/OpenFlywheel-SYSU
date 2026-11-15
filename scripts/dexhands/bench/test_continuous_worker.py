import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.dexhands.bench.continuous_worker import next_cases, reservation_ready, source_admitted


class ContinuousWorkerTests(unittest.TestCase):
    def test_paused_model_cannot_be_dispatched_even_if_a_snapshot_marks_it_ready(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cases = [
                dict(id="paused", task="g1d_pour_beans_cup_to_cup", status="ready", dispatch_paused=True),
                dict(id="wuji22", task="g1d_pour_beans_cup_to_cup", status="ready"),
            ]
            (root / "manifest.json").write_text(json.dumps(dict(cases=cases)))
            self.assertEqual([case["id"] for case in next_cases(root)], ["wuji22"])

    def test_source_refresh_window_waits_instead_of_crashing_the_dispatcher(self):
        with patch("scripts.dexhands.bench.continuous_worker.importlib.reload", side_effect=lambda module: module):
            with patch("scripts.dexhands.bench.campaign.check_contract_receipt", side_effect=RuntimeError("stale")):
                self.assertFalse(source_admitted())
            with patch("scripts.dexhands.bench.campaign.check_contract_receipt", return_value=None):
                self.assertTrue(source_admitted())

    def test_added_source_files_are_read_before_the_next_admission(self):
        from scripts.dexhands.bench import campaign

        with patch.object(campaign, "check_contract_receipt", side_effect=RuntimeError("old source list")):

            def reload_source(module):
                module.check_contract_receipt = lambda: None
                return module

            with patch("scripts.dexhands.bench.continuous_worker.importlib.reload", side_effect=reload_source):
                self.assertTrue(source_admitted())

    def test_does_not_repeat_completed_or_unimplemented_tasks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            task = "g1d_pour_beans_cup_to_cup"
            cases = [dict(id=name, task=task, status="ready") for name in ["pending", "done"]]
            cases.append(dict(id="phone", task="g1d_put_phone_into_the_box", status="ready"))
            (root / "manifest.json").write_text(json.dumps(dict(cases=cases)))
            (root / "episodes/done").mkdir(parents=True)
            self.assertEqual([case["id"] for case in next_cases(root)], ["pending"])

    def test_startup_memory_floor_waits_for_native_recording_payload(self):
        import gzip

        from scripts.dexhands.bench.continuous_worker import trial_free_memory_floor

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertEqual(trial_free_memory_floor(root), 512)
            with gzip.open(root / "native_grasp_measurements.jsonl.gz", "wt") as stream:
                stream.flush()
                self.assertEqual(trial_free_memory_floor(root), 512)
                stream.write(json.dumps(dict(step=0, measurements=dict(values=list(range(200))))) + "\n")
                stream.flush()
                self.assertEqual(trial_free_memory_floor(root), 2048)

    def test_reservation_must_be_held_by_this_uid_and_live_pid(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertFalse(reservation_ready(root, 1))
            path = root / "card_holds/gpu1.json"
            path.parent.mkdir()
            path.write_text(json.dumps(dict(uid=os.getuid(), phase="waiting")))
            self.assertFalse(reservation_ready(root, 1))
            path.write_text(json.dumps(dict(uid=os.getuid() + 1, phase="held")))
            self.assertFalse(reservation_ready(root, 1))
            path.write_text(json.dumps(dict(uid=os.getuid(), phase="held", pid=999999999)))
            self.assertFalse(reservation_ready(root, 1))


if __name__ == "__main__":
    unittest.main()
