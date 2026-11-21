"""Regression proof for reconstructed index, partial assets and legacy QA callers."""

import hashlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from scripts.datagen import audit, pick_anything_v2_index as index

spec = importlib.util.spec_from_file_location(
    "asset_pull_client", Path(__file__).resolve().parents[2] / "asset_client.py"
)
assets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assets)


def test_unknown_source_is_not_commercial():
    assert index.source("unregistered_external_mesh") == ("Unknown", "LicenseRef-Unverified")
    assert not index.commercial(["LicenseRef-Unverified"])


def test_partial_pull_alias_cache_and_preservation(tmp_path):
    blob = b"verified USD stand-in"
    digest = hashlib.sha256(blob).hexdigest()
    relative = "Assets/Room/current/room.usd"

    class Provider:
        fetched = 0

        def manifest(self, requests):
            return dict(files={relative: [digest, len(blob)]}, links={"Assets/Room/default": "current"}, release=7)

        def fetch(self, selected, cache):
            self.fetched += len(selected)
            for value, size in selected.values():
                assets.save_blob(io.BytesIO(blob), cache, value, size)

    provider = Provider()
    root, cache = tmp_path / "run", tmp_path / "cache"
    requests = ["Assets/Room/missing|Assets/Room/default", "?Assets/optional"]
    assert assets.pull(provider, requests, root, cache, dry_run=True)["dry_run"]
    assert not root.exists() and not cache.exists()
    assets.pull(provider, requests, root, cache)
    target = root / "Assets/Room/default/room.usd"
    assert target.read_bytes() == blob
    target.write_text("local experiment")
    assets.pull(provider, requests, root, cache)
    assert provider.fetched == 1
    assert target.read_bytes() == blob
    assert next((root / ".r2s_trash").rglob("room.usd")).read_text() == "local experiment"
    assert not (root / "Assets/.r2s_release.json").exists()
    assert json.loads((root / ".openflywheel-pull.json").read_text())["partial"]


def test_pull_rejects_traversal_cyclic_alias_and_corrupt_blob(tmp_path):
    with pytest.raises(ValueError):
        assets.safe_path("Assets/../../escape")
    with pytest.raises(ValueError):
        assets.select(dict(files={}, links={"Assets/a": "b", "Assets/b": "a"}), ["Assets/a"])
    with pytest.raises(OSError):
        assets.save_blob(io.BytesIO(b"wrong"), tmp_path, "0" * 64, 5)
    assert not list(tmp_path.iterdir())


def test_legacy_audit_dictionary_and_independent_motion_report(tmp_path, monkeypatch):
    raw = tmp_path / "episode.hdf5"
    key = "left_arm_joint_state"
    with h5py.File(raw, "w") as file:
        file.create_dataset(f"state/{key}s", data=np.zeros((4, 1)))
        file.create_dataset(f"action/{key}s", data=np.array([[0], [0], [0], [0.5]]))
        file.create_group("privileged")
    quality = dict(
        frames=4,
        state_keys=[key],
        cameras=[],
        fps=30,
        joint_names={key: ["joint"]},
        joint_limits={key: [[-3.14, 3.14]]},
    )
    plugin = SimpleNamespace(audit=lambda privileged, quality: {"physical": 1})
    assert audit.check_episode(raw, quality, plugin) == {"physical": 1}
    report = audit.check_episode_report(raw, quality, plugin)
    assert report["metrics"]["physical"] == 1
    assert report["motion_status"] == "computed" and report["violations"]
    quality.update(raw=str(raw), planned_poses={"target": [[0, 0, 0], [1, 0, 0, 0]]})
    for filename, data in [
        ("export_verification.json", {"status": "verified"}),
        ("collection_quality.json", [dict(quality, plugin="test.fixture")]),
        ("final_validation.json", {"status": "validated"}),
    ]:
        (tmp_path / filename).write_text(json.dumps(data))
    monkeypatch.setattr(audit, "importlib", SimpleNamespace(import_module=lambda name: plugin))
    monkeypatch.setattr("sys.argv", ["audit", "--dataset", str(tmp_path), "--strict-motion"])
    with pytest.raises(SystemExit, match="Motion audit rejected"):
        audit.main()
    assert json.loads((tmp_path / "final_validation.json").read_text())["status"] == "unvalidated"
    del quality["joint_names"]
    assert audit.check_episode_report(raw, quality, plugin)["motion_status"] == "missing_metadata"
    with h5py.File(raw, "a") as file:
        file[f"action/{key}s"][0, 0] = float("nan")
    with pytest.raises(AssertionError):
        audit.check_episode(raw, quality, plugin)


def test_multijoint_hand_does_not_inherit_normalized_jaw_limits():
    from scripts.datagen import motion

    key = "left_ee_joint_state"
    states = {key: np.zeros((4, 20))}
    actions = {key: np.ones((4, 20))}
    actions[key][0] = 0
    report = motion.summarize(states, actions, 30, {})
    assert report["violations"] == []
    assert report["unverified_channels"] == [key + ": multi-joint hand units/rate limits not declared"]
