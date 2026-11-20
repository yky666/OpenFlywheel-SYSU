import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.g1d.xense_gripper.bench_campaign import progress


class AuroraCampaignTests(unittest.TestCase):
    def test_selected_attempt_uses_its_own_tactile_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            first = progress(run)["cases"][0]
            case = run / "cases" / first["id"]
            case.mkdir(parents=True)
            evidence = dict(id=first["id"], frames=1, attempt="v7")
            (case / "evidence.json").write_text(json.dumps(evidence))
            source = b'{"frame_id":0,"attempt":"v7"}\n'
            report = dict(
                source_frames_sha256=hashlib.sha256(source).hexdigest(),
                status="completed",
                all_outputs_finite=True,
                frames=1,
                channels=progress(run)["tactile_contract"]["channels"],
            )
            for folder in ("recording", "tactile"):
                (case / folder).mkdir()
            (case / "recording/frames.jsonl").write_bytes(source)
            (case / "tactile/report.json").write_text(json.dumps(report))
            self.assertFalse(progress(run)["cases"][0]["tactile_validated"])
            attempt = case / "attempts/v7"
            for folder in ("recording", "tactile"):
                (attempt / folder).mkdir(parents=True)
            (attempt / "recording/frames.jsonl").write_bytes(source)
            (attempt / "tactile/report.json").write_text(json.dumps(report))
            self.assertTrue(progress(run)["cases"][0]["tactile_validated"])
            evidence["attempt"] = "../v7"
            (case / "evidence.json").write_text(json.dumps(evidence))
            with self.assertRaises(ValueError):
                progress(run)

    def test_selected_attempt_binds_its_executed_model_revision(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            first = progress(run)["cases"][0]
            case = run / "cases" / first["id"]
            attempt = case / "attempts" / "v7_mount"
            (attempt / "recording").mkdir(parents=True)
            (attempt / "source_asset").mkdir()
            (case / "evidence.json").write_text(json.dumps(dict(id=first["id"], attempt="v7_mount")))
            source = b"frozen V7 model"
            snapshot = attempt / "source_asset/g1d_aurora_lite_ws.urdf"
            snapshot.write_bytes(source)
            (attempt / "recording/scene_schema.json").write_text(
                json.dumps(
                    dict(
                        model_version="20261116.v7-camera",
                        urdf_sha256=hashlib.sha256(source).hexdigest(),
                    )
                )
            )
            row = progress(run)["cases"][0]
            self.assertEqual(row["model_version"], "20261116.v7-camera")
            self.assertTrue(row["model_source_verified"])
            snapshot.write_bytes(b"different model")
            with self.assertRaisesRegex(ValueError, "frozen URDF"):
                progress(run)

    def test_all_tasks_and_scenes_are_expert_training_candidates(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = progress(Path(temporary))
        self.assertEqual(len(data["cases"]), 25)
        self.assertEqual(len({row["scene"] for row in data["cases"]}), 5)
        self.assertEqual(len({row["task"] for row in data["cases"]}), 5)
        for row in data["cases"]:
            self.assertEqual((row["source"], row["split"]), ("expert", "train"))
            self.assertIsNone(row["native_task_success"])
            self.assertFalse(row["tactile_validated"])

    def test_tactile_receipt_requires_source_hash_and_full_frame_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            first = progress(run)["cases"][0]
            case = run / "cases" / first["id"]
            (case / "recording").mkdir(parents=True)
            (case / "tactile").mkdir()
            (case / "evidence.json").write_text(json.dumps(dict(id=first["id"], frames=1)))
            source = b'{"frame_id":0}\n'
            (case / "recording/frames.jsonl").write_bytes(source)
            report = dict(
                source_frames_sha256=hashlib.sha256(source).hexdigest(),
                status="completed",
                all_outputs_finite=True,
                frames=1,
                channels=progress(run)["tactile_contract"]["channels"],
            )
            receipt = case / "tactile/report.json"
            receipt.write_text(json.dumps(report))
            self.assertTrue(progress(run)["cases"][0]["tactile_validated"])
            report["source_frames_sha256"] = "stale"
            receipt.write_text(json.dumps(report))
            self.assertFalse(progress(run)["cases"][0]["tactile_validated"])
            report["source_frames_sha256"] = hashlib.sha256(source).hexdigest()
            report["frames"] = 2
            receipt.write_text(json.dumps(report))
            self.assertFalse(progress(run)["cases"][0]["tactile_validated"])


if __name__ == "__main__":
    unittest.main()
