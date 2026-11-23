"""Export a Wuji2.2 screw episode only after exact native replay and independent audit."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from xml.etree import ElementTree

import h5py
import numpy as np

from scripts.datagen import export
from scripts.datagen.native_export import ARM_HAND_KEYS, inspect_recordings, scalar
from scripts.dexhands.bench.native_trace_audit import audit
from scripts.g1d.unscrew_runtime.tabletop_screw import task_spec


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def recordings(source, replay):
    records = [json.loads((directory / "result.json").read_text()) for directory in (source, replay)]
    for directory, record in zip((source, replay), records, strict=True):
        quality = json.loads((directory / "qa.json").read_text())
        if (
            record.get("task") != "g1d_bimanual_unscrew"
            or record.get("embodiment") != "g1d_wuji_hand2_2"
            or record.get("action_dimension") != 54
            or not record.get("native_task_success")
            or not quality.get("recording_integrity_passed")
        ):
            raise ValueError(f"Complete native54 screw inputs required: {directory}")
    first, second = records
    if first["frames"] != second["frames"] or second.get("validation_scope") != "exact_action_native_replay":
        raise ValueError("Exact action replay scope or frame count mismatch")

    raw, repeated = (directory / "episode_000000.hdf5" for directory in (source, replay))
    identity = digest(raw)
    if second.get("replay_source_sha256") != identity:
        raise ValueError("Replay source digest differs")
    with h5py.File(raw, "r") as before, h5py.File(repeated, "r") as after:
        info = before["additional_info"]
        keys = json.loads(scalar(info["state_keys"][()]))
        names = json.loads(scalar(info["joint_names"][()]))
        case = json.loads(scalar(info["case"][()]))
        repeated_case = json.loads(scalar(after["additional_info/case"][()]))
        if keys != ARM_HAND_KEYS or case.get("auxiliary_action_keys"):
            raise ValueError("Fixed-body bimanual native recording required")
        if any(case[key] != repeated_case[key] for key in ("env_cfg", "seed", "layout_sha256", "asset_urdf_sha256")):
            raise ValueError("Source and replay configuration differ")
        instruction = scalar(before["instruction"][()])
        physics_dt = float(info["physics_dt"][()])
        errors = {}
        for key in keys:
            np.testing.assert_array_equal(before["action"][key + "s"][()], after["action"][key + "s"][()])
            a, b = before["state"][key + "s"][()], after["state"][key + "s"][()]
            if a.shape != b.shape or not np.isfinite(b).all():
                raise ValueError(f"Invalid replay state channel {key}")
            errors[key] = float(np.abs(a.astype(float) - b).max())
        if max(errors.values()) > 0.001:
            raise ValueError(f"Native replay state drift exceeded 1e-3 rad: {errors}")
        pose = np.concatenate([before["state"][key + "s"][()] for key in keys], axis=1)
        actions = np.concatenate([before["action"][key + "s"][()] for key in keys], axis=1)

    urdf = export.ROOT / "Assets/Robots" / first["embodiment"] / "robot.urdf"
    layout = (
        export.ROOT / "Assets/Eval_Layout/RoboDojo" / case["env_cfg"] / str(case["seed"]) / (case["task"] + "_0.json")
    )
    if digest(urdf) != case["asset_urdf_sha256"] or digest(layout) != case["layout_sha256"]:
        raise ValueError("Native source asset or layout digest differs")
    joints = {joint.attrib["name"]: joint for joint in ElementTree.parse(urdf).getroot().findall("joint")}
    for column, motor in enumerate(name for key in keys for name in names[key]):
        props = joints[motor].find("limit").attrib
        lower, upper = float(props["lower"]), float(props["upper"])
        for values, slack in ((actions, 1e-6), (pose, 1e-4)):
            if not np.isfinite(values[:, column]).all() or np.any(
                (values[:, column] < lower - slack) | (values[:, column] > upper + slack)
            ):
                raise ValueError(f"Native joint bounds violated: {motor}")
    both_arms = actions[:, np.r_[0:7, 27:34]]
    initial = pose[0, np.r_[0:7, 27:34]]
    rates = np.diff(np.vstack([initial, both_arms]), axis=0) * 30
    accelerations = np.diff(np.vstack([np.zeros(14), rates]), axis=0) * 30
    if np.max(np.abs(rates)) > 1.20001 or np.max(np.abs(accelerations)) > 4.001:
        raise ValueError("Native reference exceeds the registered arm rate envelope")

    audits = [audit(directory, record) for directory, record in zip((source, replay), records, strict=True)]
    if not all(report["passed"] for report in audits):
        raise ValueError(f"Independent native contact/geometry audit failed: {audits}")
    layout_data = json.loads(layout.read_text())
    planned = {
        item["label"]: [item["default_pos"], item["default_ori"]]
        for group in ("Rigid", "Dynamic", "Geometry")
        for rows in layout_data.get(group, {}).values()
        for item in rows
    }
    quality = dict(
        accepted=True,
        task_success=True,
        acceptance_version="wuji22_native_screw_54",
        task=case["task"],
        env_cfg=case["env_cfg"],
        config_name=case["env_cfg"],
        layout_seed=case["seed"],
        layout_id=0,
        layout_sha256=case["layout_sha256"],
        planned_poses=planned,
        physics_dt=physics_dt,
        fps=30,
        frames=first["frames"],
        hold_frames=task_spec()["final_hold_steps"],
        instruction=instruction,
        state_keys=keys,
        joint_names=names,
        expert=case["expert_variant"],
        native_audits=audits,
        source_hdf_sha256=identity,
        native_replay_state_error_rad=errors,
    )
    return first, raw, quality


def qualify(source, replay, output, name):
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise ValueError("A unique dataset name using lowercase letters, digits and underscores is required")
    dataset = output / name
    if dataset.exists():
        raise FileExistsError(dataset)
    record, raw, quality = recordings(source, replay)
    chosen = [(raw, quality)]
    contract = inspect_recordings(chosen)
    stage_root = export.ROOT / "data"
    stage_root.mkdir(exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="screwqa_", dir=stage_root) as directory:
        staging = Path(directory)
        export.stage(staging, quality["task"], chosen)
        export.convert(f"{staging.name}.{quality['task']}.*", name, 1, output, contract)
        verification = export.verify(dataset, name, chosen, contract)
    videos = {}
    for path in dataset.rglob("*.mp4"):
        probe = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=nb_read_frames,avg_frame_rate,codec_name",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
        stream = json.loads(probe)["streams"][0]
        if (
            int(stream["nb_read_frames"]) != record["frames"]
            or stream["avg_frame_rate"] != "30/1"
            or stream["codec_name"] != "av1"
        ):
            raise ValueError(f"Official export video mismatch: {path}")
        videos[str(path.relative_to(dataset))] = stream
    if len(videos) != 2:
        raise ValueError("Exactly two fully decoded native camera streams are required")
    config = dict(revision=dict(commit=record["source_commit"], expert_sha256=record["expert_sha256"]))
    proof = dict(
        passed=True,
        frames=record["frames"],
        native_exact_action_replay_passed=True,
        independent_native_contact_audits=quality["native_audits"],
        native_export_verified=True,
        source=str(source),
        replay=str(replay),
        source_hdf_sha256=quality["source_hdf_sha256"],
        native_replay_state_error_rad=quality["native_replay_state_error_rad"],
        export_verification=verification,
        decoded_video_streams=videos,
    )
    for filename, data in (
        ("collection_config.json", config),
        ("collection_quality.json", [quality]),
        ("native_recording_contract.json", contract),
        ("standard_qa.json", proof),
        ("final_validation.json", dict(proof, status="verified")),
    ):
        (dataset / filename).write_text(json.dumps(data, indent=2))
    (dataset / "README.md").write_text(export.card(name, config, chosen, verification, contract))
    hashes = {str(path.relative_to(dataset)): digest(path) for path in sorted(dataset.rglob("*")) if path.is_file()}
    (dataset / "sha256.json").write_text(json.dumps(hashes, indent=2))
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "replay", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    print(json.dumps(qualify(args.source.resolve(), args.replay.resolve(), args.output.resolve(), args.name), indent=2))
