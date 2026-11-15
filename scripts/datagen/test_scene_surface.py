"""Regression for stale source table metadata versus installed native Room."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.g1d.five_scene_tasks import scene_spec


class InstalledTableSurfaceTests(unittest.TestCase):
    def fixture(self, root):
        params = root / "real2sim/scenes/real_scene1_office/usd/build_params.json"
        params.parent.mkdir(parents=True)
        params.write_text(json.dumps({"table": {"top_z": 0.68}}))
        asset = root / "private_assets/Room/real_scene1/real_scene1.usd"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"captured installed Room fixture")
        binding = root / "scripts/g1d/scene_surfaces.json"
        binding.parent.mkdir(parents=True)
        binding.write_text(
            json.dumps(
                {
                    "g1d": {
                        "asset": "Room/real_scene1/real_scene1.usd",
                        "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(),
                        "table_top_m": 0.715,
                    }
                }
            )
        )
        return asset

    def test_installed_surface_overrides_stale_build_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            row = scene_spec("g1d", root=root, assets=root / "private_assets")
            self.assertAlmostEqual(row["table_top_m"], 0.715)

    def test_changed_room_requires_new_geometry_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = self.fixture(root)
            asset.write_bytes(b"different installed Room")
            with self.assertRaisesRegex(ValueError, "recapture geometry"):
                scene_spec("g1d", root=root, assets=root / "private_assets")
