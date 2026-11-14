import json
from pathlib import Path
import tempfile
import unittest

from scripts.g1d.folder_runtime.layouts import build


class FolderLayoutRegression(unittest.TestCase):
    def test_target_marker_stays_clear_of_initial_edge_pinch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for identity in ["Rigid/rsr_a4_folder/00000", "Geometry/rsr_folder_home/00000"]:
                p = root / "Object/Real2Sim" / identity
                p.mkdir(parents=True)
                (p / "metadata.json").write_text(json.dumps({"physics": {"mass": 0.18, "size": [0.235, 0.32, 0.016]}}))
            path = build(root, "g1d")
            layout = json.loads(path.read_text())
            folder = layout["Rigid"]["rsr_a4_folder"][0]
            home = layout["Geometry"]["rsr_folder_home"][0]
            pinch_y = folder["default_pos"][1] - 0.155
            marker_front_y = home["default_pos"][1] - home["physics"]["size"][1] / 2
            self.assertGreater(marker_front_y - pinch_y, 0.05)
            self.assertGreater(abs(folder["default_pos"][1] - home["default_pos"][1]), 0.10)
            self.assertEqual(folder["physics"]["static_friction"], 0.6)
            self.assertEqual(folder["physics"]["dynamic_friction"], 0.5)
            self.assertEqual(home["physics"]["dynamic_friction"], 0.5)
            shifted = json.loads(build(root, "g1d", seed=1, staging_offset_xy=(0.15, 0)).read_text())
            shifted_folder = shifted["Rigid"]["rsr_a4_folder"][0]
            shifted_home = shifted["Geometry"]["rsr_folder_home"][0]
            self.assertAlmostEqual(shifted_folder["default_pos"][0], folder["default_pos"][0] + 0.15)
            self.assertAlmostEqual(shifted_home["default_pos"][0], home["default_pos"][0] + 0.15)
            self.assertEqual(shifted_folder["physics"], folder["physics"])
            receipt = json.loads((root / "Eval_Layout/RoboDojo/g1d/1/folder_staging_proposal.json").read_text())
            self.assertFalse(receipt["formal_twin_g0_admitted"])
            counter = json.loads(build(root, "g1d_counter_fixed_clearance").read_text())
            counter_folder = counter["Rigid"]["rsr_a4_folder"][0]
            counter_home = counter["Geometry"]["rsr_folder_home"][0]
            self.assertAlmostEqual(counter_folder["default_pos"][1], folder["default_pos"][1] - 0.07)
            self.assertAlmostEqual(counter_home["default_pos"][1], home["default_pos"][1] - 0.07)
            self.assertFalse(
                (root / "Eval_Layout/RoboDojo/g1d_counter_fixed_clearance/0/folder_staging_proposal.json").exists()
            )

    def test_unbounded_staging_offset_is_rejected(self):
        for offset in [(0.16, 0), (float("nan"), 0), (0.15, 0.15)]:
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                build("/not-used", "g1d", staging_offset_xy=offset)
