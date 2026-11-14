"""A partial matrix or stale frozen expert must never unlock the benchmark."""

import copy
import hashlib
import json

import pytest

from scripts.g1d.benchmark_gate import admission, source_binding
from scripts.g1d.five_scene_tasks import SCENES, TASKS


def complete():
    flags = dict.fromkeys(
        (
            "native_success",
            "independent_audit",
            "videos_complete",
            "correct_trajectory_verified",
            "trajectory_qualified",
            "standard_hdf5_accepted",
            "official_loader_audit_passed",
            "standard_replay_verified",
            "standard_dataset_qualified",
            "formal_twin_g0_admitted",
            "latest_bimanual_motion_native_verified",
        ),
        True,
    )
    return dict(
        combinations=[
            dict(task=t, env_cfg=s, native_run="native", standard_probe="data", **flags) for t in TASKS for s in SCENES
        ]
    )


def bound(_):
    return True, None


def test_all_twenty_are_required():
    matrix = complete()
    assert admission(matrix, bound)["benchmark_use_allowed"]
    matrix["combinations"].pop()
    report = admission(matrix, bound)
    assert not report["all_scripted_experts_passed"]
    assert not report["benchmark_use_allowed"]
    assert report["required_combinations"] == 20


@pytest.mark.parametrize(
    "flag", ["native_success", "independent_audit", "videos_complete", "correct_trajectory_verified"]
)
def test_one_failed_expert_blocks_the_whole_benchmark(flag):
    matrix = complete()
    matrix["combinations"][0][flag] = False
    report = admission(matrix, bound)
    assert report["expert_successful_combinations"] == 19
    assert not report["benchmark_use_allowed"]


def test_duplicate_cannot_replace_missing_scene():
    matrix = complete()
    matrix["combinations"][-1] = copy.deepcopy(matrix["combinations"][0])
    assert not admission(matrix, bound)["all_scripted_experts_passed"]


def test_physics_success_does_not_imply_data_or_formal_layout_admission():
    matrix = complete()
    matrix["combinations"][0]["standard_replay_verified"] = False
    matrix["combinations"][1]["formal_twin_g0_admitted"] = False
    report = admission(matrix, bound)
    assert report["all_scripted_experts_passed"]
    assert not report["benchmark_use_allowed"]


def test_mixed_or_old_expert_source_cannot_unlock():
    matrix = complete()
    matrix["combinations"][0]["native_run"] = "old"
    assert not admission(matrix, lambda root: (root != "old", "changed.py"))["all_scripted_experts_passed"]


def test_binding_checks_actual_frozen_bytes_not_only_manifest(tmp_path):
    rel = "scripts/g1d/expert.py"
    f = tmp_path / "runtime" / rel
    f.parent.mkdir(parents=True)
    f.write_text("original")
    expected = {rel: hashlib.sha256(f.read_bytes()).hexdigest()}
    (tmp_path / "source_manifest.json").write_text(json.dumps(dict(source_files=expected)))
    assert source_binding(tmp_path, expected) == (True, None)
    f.write_text("different")
    assert source_binding(tmp_path, expected) == (False, rel)


def test_historical_cap_success_and_data_cannot_replace_latest_native_motion_validation():
    matrix = complete()
    cap = next(row for row in matrix["combinations"] if row["task"] == "g1d_bimanual_unscrew")
    cap["latest_bimanual_motion_native_verified"] = False
    report = admission(matrix, bound)
    assert not report["all_scripted_experts_passed"]
    assert not report["benchmark_use_allowed"]
