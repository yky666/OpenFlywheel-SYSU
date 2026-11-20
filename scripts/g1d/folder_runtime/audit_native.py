"""Audit a recorded native Folder trace with the standard data plugin's checks."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def encode(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def audit(expert):
    from types import SimpleNamespace

    from scripts.datagen.plugins.g1d_folder_return import audit as check
    from scripts.g1d.folder_runtime.shape import load_profile
    from scripts.g1d.unscrew_runtime.robot import registered_urdf

    expert = Path(expert)
    report = json.loads((expert / "expert_result.json").read_text())
    frames = json.loads((expert / "expert_frames.json").read_text())
    asset_name = report.get("robot_asset_name", "g1d")
    urdf = registered_urdf(SimpleNamespace(asset_name=asset_name))
    payload = dict(
        frames=frames,
        world=json.loads((expert / "input_world.json").read_text()),
        reset=json.loads((expert / "reference_reset.json").read_text()),
        profile=load_profile(report.get("geometry_profile_id", "synthetic_a4_hard_v2")),
        robot_asset_name=asset_name,
        robot_urdf_sha256=hashlib.sha256(urdf.read_bytes()).hexdigest(),
    )
    result = check(
        dict(native_trace_json=np.frombuffer(json.dumps(payload, default=encode).encode(), dtype=np.uint8)),
        dict(frames=len(frames), expert_failure=report.get("expert_failure")),
    )
    if not report.get("native_physical_success") or not report["judgement"]["success"]:
        raise AssertionError("Original native episode did not pass its complete task")
    return dict(passed=True, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expert", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = audit(args.expert)
    except Exception as exc:
        result = dict(passed=False, error=repr(exc))
    result.update(
        source_frames_sha256=hashlib.sha256((args.expert / "expert_frames.json").read_bytes()).hexdigest(),
        acceptance="existing source_folder_native_geometry_contacts_motion_v1; independent reconstruction",
        dataset_qualified=False,
        replay_verified=False,
        benchmark_allowed=False,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
