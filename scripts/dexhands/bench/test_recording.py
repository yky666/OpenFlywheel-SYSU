"""Regression checks for joint dimensions, video length and timing qualification."""

import io
import json
from pathlib import Path
import tempfile
import unittest

import h5py
import numpy as np
from PIL import Image

from scripts.dexhands.bench.postprocess import process


class RecordingChecks(unittest.TestCase):
    def fixture(self, root, hand_joints, frequency):
        frames = 4
        dimension = 14 + 2 * hand_joints
        result = {
            "frames": frames,
            "action_dimension": dimension,
            "native_task_success": True,
            "cameras": ["cam_head", "cam_head_right"],
        }
        (root / "result.json").write_text(json.dumps(result))
        image = io.BytesIO()
        Image.new("RGB", (32, 32), "green").save(image, format="JPEG")
        encoded = image.getvalue()
        with h5py.File(root / "episode_000000.hdf5", "w") as trajectory:
            trajectory["privileged/time_s"] = np.arange(frames) / frequency
            for group in ["state", "action"]:
                for side in ["left", "right"]:
                    trajectory[f"{group}/{side}_arm_joint_states"] = np.zeros((frames, 7))
                    trajectory[f"{group}/{side}_ee_joint_states"] = np.zeros((frames, hand_joints))
            for camera in result["cameras"]:
                trajectory[f"vision/{camera}/colors"] = np.asarray([encoded] * frames, dtype=f"S{len(encoded)}")

    def test_both_hand_sizes_preserve_all_video_frames(self):
        for joints in [20, 22]:
            with self.subTest(hand_joints=joints), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                self.fixture(root, joints, 30)
                report = process(root)
                self.assertTrue(report["recording_integrity_passed"])
                self.assertFalse(report["standard_qa_passed"])
                self.assertEqual([entry["frames"] for entry in report["media"]], [4, 4])

    def test_wuji_rack_column_channel_is_preserved_in_fifty_five_dimensions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.fixture(root, 20, 30)
            result = json.loads((root / "result.json").read_text())
            result["action_dimension"] = 55
            (root / "result.json").write_text(json.dumps(result))
            with h5py.File(root / "episode_000000.hdf5", "a") as trajectory:
                trajectory["state/lift_joint_states"] = np.arange(4).reshape(-1, 1) * 0.0001
                trajectory["action/lift_joint_states"] = np.arange(1, 5).reshape(-1, 1) * 0.0001
            report = process(root)
            self.assertTrue(report["recording_integrity_passed"])
            self.assertTrue(report["recording_checks"]["lift_joint_states"])
            self.assertFalse(report["standard_qa_passed"])

    def test_ten_hz_recording_fails_thirty_hz_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.fixture(root, 20, 10)
            report = process(root)
            self.assertFalse(report["recording_checks"]["timestamp_30_hz"])
            self.assertFalse(report["recording_integrity_passed"])


if __name__ == "__main__":
    unittest.main()
