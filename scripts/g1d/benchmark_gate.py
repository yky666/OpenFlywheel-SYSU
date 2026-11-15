"""Fail closed until the four registered experts are qualified in every scene."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from scripts.g1d.five_scene_tasks import SCENES, TASKS

ROOT = Path(__file__).resolve().parents[2]


def runtime_source(path):
    parts = Path(path).parts
    return (
        not Path(path).name.startswith("test_")
        and Path(path).name != "benchmark_gate.py"
        and "__pycache__" not in parts
        and (
            path.startswith(("env/", "env_cfg/", "src/eval_client/", "task/RoboDojo/"))
            or path.startswith(("scripts/g1d/", "scripts/datagen/"))
        )
        and Path(path).suffix in (".py", ".yml", ".yaml", ".json", ".urdf")
    )


def source_hashes(root=ROOT):
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    return {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths if p and runtime_source(p)}


def source_binding(evidence_root, expected):
    """Check actual frozen bytes as well as the manifest; never trust a revision label."""
    root = Path(evidence_root)
    try:
        manifest = json.loads((root / "source_manifest.json").read_text())
        recorded = manifest["source_files"]
        for rel, sha in expected.items():
            if recorded.get(rel) != sha or hashlib.sha256((root / "runtime" / rel).read_bytes()).hexdigest() != sha:
                return False, rel
    except (OSError, ValueError, KeyError) as exc:
        return False, str(exc)
    return True, None


def admission(matrix, binding):
    """Coverage, physical evidence and collection are separate, mandatory gates."""
    expected = {(task, scene) for task in TASKS for scene in SCENES}
    rows = matrix.get("combinations", [])
    groups = {}
    for row in rows:
        groups.setdefault((row.get("task"), row.get("env_cfg")), []).append(row)
    extra = sorted(set(groups) - expected, key=str)
    cases = []
    for key in sorted(expected):
        reasons = []
        matches = groups.get(key, [])
        if len(matches) != 1:
            reasons.append("missing_or_duplicate_task_scene")
        row = matches[0] if len(matches) == 1 else {}
        expert = all(
            row.get(k) is True
            for k in ("native_success", "independent_audit", "videos_complete", "correct_trajectory_verified")
        )
        if not expert:
            reasons.append("native_whole_episode_audit_and_three_videos_required")
        motion = key[0] != "g1d_bimanual_unscrew" or row.get("latest_bimanual_motion_native_verified") is True
        if not motion:
            reasons.append("latest_bimanual_low_elbow_and_continuous_motion_require_native_verification")
        source_ok, detail = binding(row.get("native_run", "")) if row else (False, None)
        if not source_ok:
            reasons.append("frozen_expert_does_not_match_candidate_source")
        data = all(
            row.get(k) is True
            for k in (
                "trajectory_qualified",
                "standard_hdf5_accepted",
                "official_loader_audit_passed",
                "standard_replay_verified",
                "standard_dataset_qualified",
            )
        )
        data_source, data_detail = binding(row.get("standard_probe", "")) if data else (False, None)
        if not data or not data_source:
            reasons.append("standard_data_and_recorded_action_replay_required_on_candidate_source")
        formal = row.get("formal_twin_g0_admitted") is True
        if not formal:
            reasons.append("fixed_layout_campaign_not_admitted")
        cases.append(
            dict(
                task=key[0],
                env_cfg=key[1],
                expert_passed=expert and source_ok and motion,
                required_native_motion_passed=motion,
                data_passed=data and data_source,
                formal_layouts_passed=formal,
                blocked_reasons=reasons,
                source_mismatch=detail,
                data_source_mismatch=data_detail,
            )
        )
    expert_all = not extra and all(c["expert_passed"] for c in cases)
    allowed = expert_all and all(c["data_passed"] and c["formal_layouts_passed"] for c in cases)
    return dict(
        schema="g1d.four_tasks_five_scenes.benchmark_admission.v1",
        required_combinations=20,
        all_scripted_experts_passed=expert_all,
        expert_successful_combinations=sum(c["expert_passed"] for c in cases),
        benchmark_use_allowed=allowed,
        unexpected_combinations=extra,
        combinations=cases,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    expected = source_hashes(args.source)
    cache = {}

    def binding(root):
        if root not in cache:
            cache[root] = source_binding(root, expected) if root else (False, "missing_runtime")
        return cache[root]

    report = admission(json.loads(args.matrix.read_text()), binding)
    report["candidate_runtime_source_sha256"] = hashlib.sha256(
        json.dumps(expected, sort_keys=True).encode()
    ).hexdigest()
    report["candidate_source"] = str(args.source.resolve())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "required_combinations",
                    "all_scripted_experts_passed",
                    "expert_successful_combinations",
                    "benchmark_use_allowed",
                )
            }
        )
    )
    return 0 if report["benchmark_use_allowed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
