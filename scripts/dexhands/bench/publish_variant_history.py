"""Publish native variant histories and live progress without changing their QA verdicts."""

from datetime import UTC, datetime, timedelta
import errno
from pathlib import Path

UTC = UTC
import fcntl
import json
import os
import re
import shutil
import tempfile
import time

from scripts.dexhands.bench import campaign


def task_metadata(case):
    return {
        key: case.get(key)
        for key in (
            "task",
            "runtime_task",
            "current_task_mode",
            "asset_version",
            "layout_role",
            "layout_note",
            "action_dimension",
            "auxiliary_action_keys",
        )
        if case.get(key) is not None
    }


def read_record(path, required=False):
    """Defer a changing episode record without stopping other publications."""
    while True:
        try:
            value = json.loads(path.read_text())
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object")
            return value
        except (OSError, ValueError) as error:
            print("JSON_RECORD_DEFERRED", str(path), type(error).__name__, flush=True)
            if not required:
                return None
            time.sleep(1)


def read_log_tail(path):
    """Defer transient NFS log errors while preserving the status record."""
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 65536))
            return re.sub(r"\x1b\[[0-9;]*m", "", stream.read().decode("utf-8", errors="replace"))
    except OSError as error:
        if error.errno != errno.ENOENT:
            print("LOG_TAIL_DEFERRED", str(path), type(error).__name__, flush=True)
        return ""


def snapshot_episode(source, destination):
    """Make only complete hard-linked episode snapshots visible to the manifest."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".publishing-", dir=destination.parent) as staging:
        snapshot = Path(staging) / "episode"
        shutil.copytree(source, snapshot, copy_function=os.link)
        snapshot.rename(destination)


def main():
    run_directory = campaign.RUN
    lock = (run_directory / "bimanual-variant-history.lock").open("a+")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    manifest = read_record(run_directory / "manifest.json", required=True)
    for row in manifest["cases"]:
        for previous in row.get("previous_attempts", []):
            source = Path(previous["path"]) / "qa.json"
            if source.is_file():
                qa = read_record(source)
                if qa is None:
                    continue
                previous.update(
                    {
                        key: qa[key]
                        for key in [
                            "qa_stages",
                            "recording_integrity_passed",
                            "pending_qa",
                            "native_contact_geometry_audit",
                        ]
                        if key in qa
                    }
                )
    campaign.write_json(run_directory / "manifest.json", manifest)
    while not (run_directory / "stop-publisher").exists():
        live = []
        for state_path in (run_directory / "variants").glob("*/status.json"):
            state = read_record(state_path)
            if state is None:
                continue
            directory = state_path.parent.name
            if state.get("status") == "running_job":
                pid = state.get("runner_pid")
                alive = False
                if pid:
                    try:
                        alive = (Path("/proc") / str(pid)).stat().st_uid == os.getuid()
                    except FileNotFoundError:
                        pass
                if state.get("host") == "20847":
                    alive = (
                        state.get("process_verified_on_host") is True
                        and 0 <= time.time() - float(state.get("heartbeat_unix", 0)) < 180
                    )
                state["process_verified"] = alive
                if not alive:
                    state["previous_status"] = "running_job"
                    state["status"] = "stale_process"
            log = run_directory / (directory.removeprefix("bimanual_") + ".log")
            tail = read_log_tail(log)
            phases = re.findall(r"\[RoboRSR phase\] (\d+) ([^\r\n]+)", tail)
            steps = re.findall(r"env0 step: (\d+) /", tail)
            if phases:
                state["last_phase"] = phases[-1][1]
            if steps:
                state["live_frames"] = int(steps[-1])
            state["variant"] = directory
            try:
                state["state_updated_at_unix"] = state_path.stat().st_mtime
            except OSError:
                state["state_updated_at_unix"] = float(state.get("heartbeat_unix", 0))
            live.append(state)
        live.sort(
            key=lambda row: (
                3
                if row.get("status") == "running_job" and row.get("process_verified")
                else 2
                if str(row.get("status", "")).startswith("waiting")
                else 1,
                row["state_updated_at_unix"],
            ),
            reverse=True,
        )
        manifest = read_record(run_directory / "manifest.json", required=True)
        format_proofs = read_record(run_directory / "native_format_compatibility.json")
        if format_proofs is not None:
            manifest["native_format_compatibility"] = format_proofs.get("diagnostics", [])
        manifest["native_candidate_runs"] = [
            row
            for row in live
            if row.get("status") == "running_job" or str(row.get("status", "")).startswith("waiting")
        ] + [
            row
            for row in live
            if row.get("status") != "running_job" and not str(row.get("status", "")).startswith("waiting")
        ][:8]
        campaign.write_json(run_directory / "manifest.json", manifest)
        for directory in sorted(path.name for path in (run_directory / "variants").glob("*") if path.is_dir()):
            variant_directory = run_directory / "variants" / directory
            status = variant_directory / "status.json"
            if not status.exists() or not (variant_directory / "manifest.json").is_file():
                continue
            state = read_record(status)
            if state is None:
                continue
            if state.get("status") != "finished":
                continue
            variant_case_id = state["case"]
            episode_directory = variant_directory / "episodes" / variant_case_id
            if not all(
                (episode_directory / f).is_file()
                for f in ["result.json", "qa.json", "cam_head.mp4", "cam_head_right.mp4"]
            ):
                continue
            variant_manifest = read_record(variant_directory / "manifest.json")
            if variant_manifest is None or not variant_manifest.get("cases"):
                continue
            variant_case = variant_manifest["cases"][0]
            if variant_case.get("id") != variant_case_id:
                print("VARIANT_CASE_METADATA_DEFERRED", directory, flush=True)
                continue
            canonical_case_id = variant_case.get("canonical_case_id", "g1d_wuji_hand2_2__g1d__g1d_bimanual_unscrew")
            if not (directory.startswith("bimanual_") or directory.startswith("parallel_native_")):
                continue
            manifest = read_record(run_directory / "manifest.json", required=True)
            case = next((c for c in manifest["cases"] if c["id"] == canonical_case_id), None)
            if case is None:
                print("VARIANT_CANONICAL_CASE_DEFERRED", directory, canonical_case_id, flush=True)
                continue
            existing = next(
                (h for h in case.get("previous_attempts", []) if h.get("variant_source_directory") == directory), None
            )
            if existing is not None:
                metadata = task_metadata(variant_case)
                if any(existing.get(key) != value for key, value in metadata.items()):
                    existing.update(metadata)
                    campaign.write_json(run_directory / "manifest.json", manifest)
                continue
            result = read_record(episode_directory / "result.json")
            if result is None:
                continue
            variant_manifest = read_record(variant_directory / "manifest.json")
            if variant_manifest is None or not variant_manifest.get("cases"):
                continue
            variant_case = variant_manifest["cases"][0]
            if variant_case.get("id") != variant_case_id:
                print("VARIANT_CASE_METADATA_DEFERRED", directory, flush=True)
                continue
            qa = read_record(episode_directory / "qa.json")
            if qa is None:
                continue
            episode_qa = {
                key: qa[key]
                for key in [
                    "qa_stages",
                    "recording_integrity_passed",
                    "pending_qa",
                    "native_contact_geometry_audit",
                ]
                if key in qa
            }
            for offset in range(60):
                stamp = (datetime.now(UTC) + timedelta(seconds=offset)).strftime("%Y%m%dT%H%M%SZ")
                history_directory = run_directory / "history" / canonical_case_id / stamp
                if not history_directory.exists():
                    break
            else:
                raise RuntimeError("No unoccupied history timestamp")
            snapshot_episode(episode_directory, history_directory)
            (history_directory / "variant_provenance.json").write_text(
                json.dumps(
                    dict(
                        source_case_id=variant_case_id,
                        source_episode=str(episode_directory),
                        source_manifest=str(variant_directory / "manifest.json"),
                        scope=result.get("validation_scope", "native bimanual debugging"),
                    ),
                    indent=2,
                )
            )
            manifest = read_record(run_directory / "manifest.json", required=True)
            case = next((c for c in manifest["cases"] if c["id"] == canonical_case_id), None)
            if case is None:
                print("VARIANT_CANONICAL_CASE_DEFERRED", directory, canonical_case_id, flush=True)
                continue
            case.setdefault("previous_attempts", []).append(
                dict(
                    path=str(history_directory),
                    published_path="output/roborsr_grasp_v4/history/" + canonical_case_id + "/" + stamp,
                    frames=result["frames"],
                    task=result.get("task", variant_case.get("task")),
                    runtime_task=variant_case.get("runtime_task", variant_case.get("task")),
                    current_task_mode=variant_case.get("current_task_mode"),
                    asset_version=variant_case.get("asset_version"),
                    scene_version=variant_case.get("scene_version"),
                    scene_sha256=variant_case.get("scene_sha256"),
                    layout_role=variant_case.get("layout_role"),
                    layout_note=variant_case.get("layout_note"),
                    result_updated_at=datetime.fromtimestamp(
                        (episode_directory / "result.json").stat().st_mtime, UTC
                    ).isoformat(),
                    error=result.get("error"),
                    last_phase=result.get("last_phase"),
                    validation_scope=result.get("validation_scope"),
                    debug_notes=variant_case.get("debug_notes"),
                    native_task_success=result.get("native_task_success", False),
                    standard_qa_passed=result.get("standard_qa_passed", False),
                    variant_source_case_id=variant_case_id,
                    variant_source_directory=directory,
                    native_cap_grasp_quality=result.get("native_cap_grasp_quality"),
                    **episode_qa,
                )
            )
            campaign.write_json(run_directory / "manifest.json", manifest)
            print("VARIANT_HISTORY_ATTACHED", variant_case_id, stamp, flush=True)
        time.sleep(15)


if __name__ == "__main__":
    main()
