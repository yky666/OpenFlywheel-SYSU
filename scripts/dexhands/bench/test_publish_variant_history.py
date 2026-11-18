"""Transient NFS failures must not terminate progress or expose partial episodes."""

import errno
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.dexhands.bench.publish_variant_history import read_log_tail, read_record, snapshot_episode


def test_stale_log_is_deferred(tmp_path):
    log = tmp_path / "job.log"
    log.write_text("previous control")
    with patch.object(Path, "open", side_effect=OSError(errno.ESTALE, "stale file handle")):
        assert read_log_tail(log) == ""
    log.write_text("env0 step: \x1b[92m12 / 5400\x1b[0m")
    assert read_log_tail(log) == "env0 step: 12 / 5400"


def test_incomplete_json_is_deferred(tmp_path):
    source = tmp_path / "status.json"
    source.write_text('{"status":')
    assert read_record(source) is None
    source.write_text('{"status": "finished"}')
    assert read_record(source)["status"] == "finished"


def test_snapshot_failure_leaves_no_visible_episode(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "result.json").write_text('{"native_task_success": false}')
    destination = tmp_path / "history" / "stamp"
    with patch("shutil.copytree", side_effect=OSError(errno.ESTALE, "stale file handle")):
        with pytest.raises(OSError):
            snapshot_episode(source, destination)
    assert not destination.exists()
    assert list(destination.parent.iterdir()) == []
    snapshot_episode(source, destination)
    assert (source / "result.json").read_text() == (destination / "result.json").read_text()


def test_task_metadata_preserves_fixture_disclosure_without_quality_claims():
    from scripts.dexhands.bench.publish_variant_history import task_metadata

    case = dict(
        task="g1d_folder_return_to_rack",
        layout_role="native_debug_fixture",
        layout_note="Isolated fixture, shifted objects",
        native_task_success=True,
        standard_qa_passed=True,
        frames=404,
        action_dimension=55,
        auxiliary_action_keys=["lift_joint_state"],
    )
    metadata = task_metadata(case)
    keys = ("task", "layout_role", "layout_note", "action_dimension", "auxiliary_action_keys")
    assert metadata == {key: case[key] for key in keys}
    assert task_metadata({}) == {}


def test_format_diagnostics_survive_manifest_refresh(tmp_path, monkeypatch):
    import json

    from scripts.dexhands.bench import publish_variant_history as publisher

    (tmp_path / "variants").mkdir()
    (tmp_path / "manifest.json").write_text(json.dumps({"cases": []}))
    proof = {"dimension": 55, "frames": 2071, "format_verified": True, "standard_qa_passed": False}
    (tmp_path / "native_format_compatibility.json").write_text(json.dumps({"diagnostics": [proof]}))

    def write(path, data):
        path.write_text(json.dumps(data))
        if "native_candidate_runs" in data:
            (tmp_path / "stop-publisher").touch()

    monkeypatch.setattr(publisher.campaign, "RUN", tmp_path)
    monkeypatch.setattr(publisher.campaign, "write_json", write)
    monkeypatch.setattr(publisher.time, "sleep", lambda seconds: None)
    publisher.main()
    result = json.loads((tmp_path / "manifest.json").read_text())
    assert result["native_format_compatibility"] == [proof]
    assert not result["native_format_compatibility"][0]["standard_qa_passed"]
