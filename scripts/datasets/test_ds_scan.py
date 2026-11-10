"""ds_scan archive streams must not deadlock, and dir parquet must not invent LeRobot counts.

python3 -m pytest scripts/datasets/test_ds_scan.py
"""

import gzip
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import threading
import time

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ds_report
import ds_scan


def _use_out(monkeypatch, tmp_path):
    out, scratch = tmp_path / "stats", tmp_path / "scratch"
    out.mkdir()
    monkeypatch.setenv("DS_SCAN_OUT", str(out))
    monkeypatch.setenv("DS_SCAN_TMP", str(scratch))
    monkeypatch.setattr(ds_scan, "OUT", str(out))
    monkeypatch.setattr(ds_scan, "SCRATCH", str(scratch))
    monkeypatch.setattr(ds_scan, "WORKERS", 1)
    monkeypatch.setattr(ds_report, "OUT", str(out))
    return out


def _pipeline_children():
    out = subprocess.check_output(["ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "comm="], text=True)
    bad = []
    for line in out.splitlines():
        fields = line.split(maxsplit=2)
        if len(fields) != 3:
            continue
        pid, parent, command = fields
        if parent == str(os.getpid()) and os.path.basename(command) in {
            "cat",
            "gzip",
            "zstd",
            "ffprobe",
            "ffmpeg",
            "sleep",
        }:
            bad.append(f"{pid} {command}")
    return bad


def _kill_pipeline_children():
    for line in _pipeline_children():
        pid = int(line.split()[0])
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    while True:
        try:
            os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            break


def _run_bounded(fn, timeout):
    box = {}

    def wrap():
        try:
            box["result"] = fn()
        except BaseException as exc:  # noqa: BLE001 — surface the worker failure after join
            box["error"] = exc

    thread = threading.Thread(target=wrap)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        _kill_pipeline_children()
        thread.join(5)
        raise AssertionError(f"command still running after {timeout}s")
    if "error" in box:
        raise box["error"]
    return box["result"]


def _write_tar_gz(path, members, pad=0, trailer=b"", cut=None):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tf:
        for name, data in members:
            info = tarfile.TarInfo(name)
            payload = data if isinstance(data, bytes) else data
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
    body = raw.getvalue()
    if cut is not None:
        body = body[:cut]
    body += b"\0" * pad
    with gzip.open(path, "wb") as fh:
        fh.write(body)
    if trailer:
        with open(path, "ab") as fh:
            fh.write(trailer)


def _unit_json(out, name, key):
    return out / name / "units" / (ds_scan.unit_name(key) + ".json")


def _failed_json(out, name, key):
    return out / name / "units" / (ds_scan.unit_name(key) + ".failed")


def test_pipeline_error_keeps_finished_tar_and_rejects_corrupt_gzip():
    def proc(args, code):
        return type("P", (), {"args": args, "returncode": code})()

    assert ds_scan.pipeline_error(proc(["gzip", "-dc"], 0), True, []) is None
    assert ds_scan.pipeline_error(proc(["gzip", "-dc"], -signal.SIGPIPE), True, []) is None
    assert ds_scan.pipeline_error(proc(["gzip", "-dc"], 2), True, []) is None  # trailing garbage, member OK
    assert "exit 1" in ds_scan.pipeline_error(proc(["gzip", "-dc"], 1), True, [])
    assert "exit -13" in ds_scan.pipeline_error(proc(["gzip", "-dc"], -signal.SIGPIPE), False, [])
    assert "exit 2" in ds_scan.pipeline_error(proc(["zstd", "-dcq"], 2), True, [])
    assert "exit 1" in ds_scan.pipeline_error(proc(["cat", "x"], 1), True, [])
    killed = proc(["gzip", "-dc"], -9)
    assert ds_scan.pipeline_error(killed, True, [killed]) is None
    assert "exit -9" in ds_scan.pipeline_error(proc(["gzip", "-dc"], -9), True, [])


def test_reap_kills_a_stuck_process_within_timeout():
    proc = subprocess.Popen(["sleep", "30"])
    started = time.monotonic()
    killed = ds_scan.reap_pipeline(None, [proc], timeout=0.3)
    assert time.monotonic() - started < 5
    assert proc.returncode == -signal.SIGKILL
    assert killed == [proc]
    assert _pipeline_children() == []


def test_trailing_tar_bytes_do_not_deadlock_and_keep_the_unit(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    path = tmp_path / "part.tar.gz"
    _write_tar_gz(path, [("hello.txt", b"hello")], pad=8 << 20)
    started = time.monotonic()
    key, msg = _run_bounded(lambda: ds_scan.scan_archive("lingbot", str(path), [str(path)]), 12)
    assert time.monotonic() - started < 12
    assert msg.startswith("FAILED") is False
    assert "errors" in msg or msg.endswith("errors") or "s," in msg
    saved = json.loads(_unit_json(out, "lingbot", str(path)).read_text())
    assert saved["kinds"] == {"other": 1}
    assert saved["errors"] == []
    assert saved["unit"] == str(path)
    assert not _failed_json(out, "lingbot", str(path)).exists()
    again, skipped = ds_scan.scan_archive("lingbot", str(path), [str(path)])
    assert (again, skipped) == (str(path), "skip")
    assert json.loads(_unit_json(out, "lingbot", str(path)).read_text()) == saved
    assert _pipeline_children() == []


def test_gzip_trailing_garbage_is_not_a_failed_unit(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    path = tmp_path / "garbage.tar.gz"
    _write_tar_gz(path, [("hello.txt", b"hello")], trailer=b"not-gzip")
    _key, msg = _run_bounded(lambda: ds_scan.scan_archive("lingbot", str(path), [str(path)]), 12)
    assert not msg.startswith("FAILED")
    assert json.loads(_unit_json(out, "lingbot", str(path)).read_text())["errors"] == []


def test_truncated_gzip_and_short_tar_are_failures(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    whole = tmp_path / "whole.tar.gz"
    _write_tar_gz(whole, [("hello.txt", b"hello-world" * 20)])
    truncated = tmp_path / "truncated.tar.gz"
    truncated.write_bytes(whole.read_bytes()[:40])
    short = tmp_path / "short.tar.gz"
    _write_tar_gz(short, [("big.bin", b"x" * 4000)], cut=80)

    for path in (truncated, short):
        started = time.monotonic()
        _key, msg = _run_bounded(lambda path=path: ds_scan.scan_archive("lingbot", str(path), [str(path)]), 12)
        assert time.monotonic() - started < 12
        assert msg.startswith("FAILED")
        failed = json.loads(_failed_json(out, "lingbot", str(path)).read_text())
        assert failed["unit"] == str(path)
        assert any(item.startswith("stream:") for item in failed["errors"])
        assert not _unit_json(out, "lingbot", str(path)).exists()
    assert _pipeline_children() == []


def test_watchdog_abandons_a_blocked_archive(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    monkeypatch.setattr(ds_scan, "STALL_S", 0.4)
    fifo = tmp_path / "blocked.tar.gz"
    os.mkfifo(fifo)
    started = time.monotonic()
    _key, msg = _run_bounded(lambda: ds_scan.scan_archive("lingbot", str(fifo), [str(fifo)]), 10)
    assert time.monotonic() - started < 10
    assert msg.startswith("FAILED")
    failed = json.loads(_failed_json(out, "lingbot", str(fifo)).read_text())
    assert any("stalled" in item for item in failed["errors"])
    assert _pipeline_children() == []


def test_finished_unit_json_is_not_reopened(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    key = str(tmp_path / "missing.tar.gz")
    dest = _unit_json(out, "lingbot", key)
    dest.parent.mkdir(parents=True)
    dest.write_text(json.dumps({"unit": key, "kept": True}))
    assert ds_scan.scan_archive("lingbot", key, [key]) == (key, "skip")
    assert json.loads(dest.read_text()) == {"unit": key, "kept": True}


def _write_info(root, episodes, frames, fps=30):
    meta = root / "meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "info.json").write_text(
        json.dumps(
            {
                "codebase_version": "v3.0",
                "fps": fps,
                "total_episodes": episodes,
                "total_frames": frames,
                "data_path": "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet",
            }
        )
    )


def _write_pq(path, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(columns), path)


def _episodes(spec, fps=30, stamp="clock"):
    episodes, stamps = [], []
    for episode_id, count in spec:
        for i in range(count):
            episodes.append(episode_id)
            if stamp == "clock":
                stamps.append(i / fps)
            elif stamp == "index":
                stamps.append(i)
            elif stamp == "unstable":
                stamps.append((0.0, 0.1, 5.0)[i % 3])
    columns = {"episode_index": pa.array(episodes, pa.int64())}
    if stamp is not None:
        columns["timestamp"] = pa.array(stamps, pa.float64())
    return columns, len(episodes)


def _scan_dir(root, name="so101"):
    """Same grouping as ``ds_scan.main`` dir mode, in-process so tests do not fork after a watchdog thread."""
    groups = {}
    for dp, ds, fs in os.walk(root):
        ds[:] = [d for d in ds if not d.startswith(".")]
        for fname in fs:
            if fname.lower().endswith(".parquet"):
                groups.setdefault(dp, []).append(os.path.join(dp, fname))
    for dp, files in sorted(groups.items()):
        files.sort()
        for i in range(0, len(files), 500):
            ds_scan.scan_dir_unit(name, "parquet", f"{os.path.relpath(dp, root)}#{i // 500}", files[i : i + 500])


def test_lerobot_v3_counts_distinct_episodes_not_meta_or_files(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    root = tmp_path / "so101"
    # Two chunks, episode 1 stored in both. 4+3+5+2 = 14 data rows, 3 distinct episodes.
    _write_pq(root / "data/chunk-000/file-000.parquet", _episodes([(0, 4), (1, 3)])[0])
    _write_pq(root / "data/chunk-001/file-000.parquet", _episodes([(1, 5), (2, 2)])[0])
    meta_cols, meta_rows = _episodes([(0, 52)])  # the table that used to inflate frames and episodes
    assert meta_rows == 52
    _write_pq(root / "meta/episodes/chunk-000/file-000.parquet", meta_cols)
    _write_info(root, episodes=3, frames=14, fps=30)
    _scan_dir(root)
    summary = ds_report.summarize("so101")
    assert summary["episodes"] == 3
    assert summary["frames"] == 14
    assert summary["hours"] == round(14 / 30 / 3600, 4)
    assert summary["hours_known_frames"] == 14
    units = list((out / "so101" / "units").glob("*.json"))
    assert units
    assert all(json.loads(path.read_text()).get("mode") == "parquet" for path in units)


def test_lerobot_does_not_invent_hours_from_bad_clocks_or_disagreements(tmp_path, monkeypatch):
    _use_out(monkeypatch, tmp_path)
    unstable = tmp_path / "unstable"
    _write_pq(unstable / "data/chunk-000/file-000.parquet", _episodes([(0, 6)], stamp="unstable")[0])
    _write_info(unstable, episodes=1, frames=6, fps=30)
    _scan_dir(unstable, "unstable")
    summary = ds_report.summarize("unstable")
    assert summary["episodes"] == 1
    assert summary["frames"] == 6
    assert summary["hours"] == 0
    assert summary["hours_known_frames"] == 0

    indexed = tmp_path / "indexed"
    _write_pq(indexed / "data/chunk-000/file-000.parquet", _episodes([(0, 10), (1, 5)], stamp="index")[0])
    _write_info(indexed, episodes=2, frames=15, fps=30)
    _scan_dir(indexed, "indexed")
    summary = ds_report.summarize("indexed")
    assert summary["episodes"] == 2
    assert summary["frames"] == 15
    assert summary["hours"] == 0  # step of 1s contradicts info.json fps
    assert summary["hours_known_frames"] == 0


def test_info_json_fallback_is_used_only_when_frame_counts_match(tmp_path, monkeypatch):
    _use_out(monkeypatch, tmp_path)
    matched = tmp_path / "matched"
    _write_pq(
        matched / "data/chunk-000/file-000.parquet",
        {"value": pa.array([1, 2, 3, 4], pa.int64())},
    )
    _write_info(matched, episodes=51, frames=4, fps=30)
    _scan_dir(matched, "matched")
    summary = ds_report.summarize("matched")
    assert summary["episodes"] == 51
    assert summary["frames"] == 4
    assert summary["hours"] == round(4 / 30 / 3600, 4)
    assert summary["hours_known_frames"] == 4

    mismatched = tmp_path / "mismatched"
    _write_pq(mismatched / "data/chunk-000/file-000.parquet", {"value": pa.array([1, 2, 3], pa.int64())})
    _write_info(mismatched, episodes=51, frames=142248, fps=30)
    _scan_dir(mismatched, "mismatched")
    summary = ds_report.summarize("mismatched")
    assert summary["episodes"] is None
    assert summary["frames"] == 3
    assert summary["hours"] == 0
    assert summary["hours_known_frames"] == 0


def test_episode_files_without_episode_index_are_one_each(tmp_path, monkeypatch):
    _use_out(monkeypatch, tmp_path)
    root = tmp_path / "v2"
    _write_pq(root / "data/chunk-000/episode_000000.parquet", {"value": pa.array([1, 2], pa.int64())})
    _write_pq(root / "data/chunk-000/episode_000001.parquet", {"value": pa.array([3], pa.int64())})
    _write_pq(root / "meta/tasks.parquet", {"task_index": pa.array([0, 1, 2], pa.int64())})
    _write_info(root, episodes=99, frames=99, fps=10)  # disagreed metadata must not replace the file ids
    _scan_dir(root, "v2")
    summary = ds_report.summarize("v2")
    assert summary["episodes"] == 2
    assert summary["frames"] == 3
    assert summary["hours"] == 0  # no timestamps, and info total_frames does not match


def test_other_parquet_layouts_stay_one_file_per_episode(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    root = tmp_path / "generic"
    columns, _n = _episodes([(0, 4), (1, 4), (2, 4)], fps=10)
    _write_pq(root / "shards/a.parquet", columns)
    # `data/` without info.json or data/chunk-* is not a LeRobot tree, even with episode_index.
    _write_pq(root / "data/foo.parquet", columns)
    _scan_dir(root, "generic")
    summary = ds_report.summarize("generic")
    assert summary["episodes"] == 2
    assert summary["frames"] == 24
    assert summary["hours_known_frames"] == 24
    # Existing dir units have no role field and keep the previous rule.
    legacy = {
        "unit": "legacy#0",
        "mode": "parquet",
        "files": 1,
        "rows": [{"name": "/set/a.parquet", "rows": 10, "dt": 0.1}],
        "errors": [],
    }
    dest = out / "legacy" / "units"
    dest.mkdir(parents=True)
    (dest / "legacy.json").write_text(json.dumps(legacy))
    old = ds_report.summarize("legacy")
    assert old["episodes"] == 1
    assert old["frames"] == 10
    assert old["hours"] == round(10 / 10 / 3600, 4)


def test_invalid_episode_index_does_not_become_a_count(tmp_path, monkeypatch):
    _use_out(monkeypatch, tmp_path)
    root = tmp_path / "bad"
    _write_pq(
        root / "data/chunk-000/file-000.parquet",
        {
            "episode_index": pa.array([0, None, 1], pa.int64()),
            "timestamp": pa.array([0.0, 1 / 30, 2 / 30], pa.float64()),
        },
    )
    _write_info(root, episodes=2, frames=3, fps=30)
    _scan_dir(root, "bad")
    summary = ds_report.summarize("bad")
    assert summary["episodes"] is None
    assert summary["frames"] == 0
    assert summary["hours"] == 0


def test_archive_episode_parquet_count_is_unchanged(tmp_path, monkeypatch):
    out = _use_out(monkeypatch, tmp_path)
    root = tmp_path / "packed"
    data = root / "data/chunk-000/episode_000000.parquet"
    meta = root / "meta/episodes.parquet"
    _write_pq(data, _episodes([(0, 4)], fps=10)[0])
    _write_pq(meta, _episodes([(0, 9)], fps=10)[0])
    archive = tmp_path / "set.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(data, arcname="data/chunk-000/episode_000000.parquet")
        tf.add(meta, arcname="meta/episodes.parquet")
    _run_bounded(lambda: ds_scan.scan_archive("packed", str(archive), [str(archive)]), 12)
    summary = ds_report.summarize("packed")
    assert summary["episodes"] == 1
    assert summary["frames"] == 4
    saved = json.loads(_unit_json(out, "packed", str(archive)).read_text())
    assert "role" not in saved
    assert {row["name"] for row in saved["parquet"]} == {
        "data/chunk-000/episode_000000.parquet",
        "meta/episodes.parquet",
    }
