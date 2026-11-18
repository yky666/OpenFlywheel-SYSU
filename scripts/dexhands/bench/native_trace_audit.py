"""Independent saved native contact/geometry reconstruction; not replay/export QA."""

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np


def audit(directory, result):
    directory = Path(directory)
    if not result.get("native_task_success"):
        return dict(passed=False, reason="complete_native_task_not_passed", failure=result.get("error"))
    try:
        if result["task"] == "g1d_put_phone_into_the_box":
            details = audit_phone(directory, result)
        elif result["task"] in {"g1d_folder_return", "g1d_folder_return_to_rack"}:
            details = audit_folder(directory, result)
        else:
            return dict(passed=False, reason="task_specific_independent_audit_pending")
        return dict(
            passed=True,
            details=details,
            auditor_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            native_replay_verified=False,
            dataset_qualified=False,
        )
    except Exception as exc:
        return dict(passed=False, reason=repr(exc), native_replay_verified=False, dataset_qualified=False)


def audit_phone(directory, result):
    from scripts.datagen import original_phone_geometry as shape
    from scripts.datagen.original_phone_contacts import forbidden_impulse, replay_events
    from scripts.datagen.original_phone_monitor import HOLD, accepted_frame

    data = dict(np.load(directory / "original_phone_native.npz", allow_pickle=False))
    quality = json.loads((directory / "original_phone_summary.json").read_text())
    raw = json.loads(data["native_events_json"].tobytes())
    initial = raw["initial"]
    phone, box = shape.profiles()
    n = result["frames"]
    assert n >= HOLD and len(raw["events"]) == n
    assert data["finger_positions"].shape == (n, 20)
    assert quality["asset_sha256"] == dict(phone=phone["source_object_sha256"], box=box["object_sha256"])
    assert quality["geometry_profile_sha256"] == shape.sha256(shape.HERE / "original_phone_geometry_profile.json")
    assert quality["box_profile_sha256"] == shape.sha256(shape.HERE / "original_phone_box_profile.json")
    np.testing.assert_array_equal(data["control_step"], np.arange(1, n + 1))
    np.testing.assert_allclose(
        np.diff(np.r_[initial["physics_time_s"], data["physics_time_s"]]), 1 / 30, rtol=0, atol=1e-6
    )
    active, counter = replay_events({}, raw["initial_events"]["batches"])
    baseline = dict(active)
    stable = 0
    lifted = False
    initial_bottom = shape.geometry_metrics(initial["phone_pose"], initial["box_pose"], phone, box)[
        "phone_bottom_world_m"
    ]
    keys = [k for k in data if k not in ["timestamps", "measurement_timestamps", "native_events_json"]]
    assert raw["initial_events"]["sensor_error"] is None
    for i, payload in enumerate(raw["events"]):
        assert payload["sensor_error"] is None and raw["sensor_errors"][i] is None
        assert all(int(batch["control_step"]) == i + 1 for batch in payload["batches"])
        impulse, pair = forbidden_impulse(payload["batches"], quality["contact_identity"], baseline)
        assert impulse <= 1e-6, ("forbidden_contact", impulse, pair)
        active, counter = replay_events(active, payload["batches"], counter)
        assert counter == payload["callback_end_id"]
        measurement = {k: data[k][i] for k in keys}
        measurement["sensor_error"] = None
        ok, metrics = accepted_frame(measurement, active, quality["contact_identity"], phone, box, initial)
        lifted |= metrics["held"] and metrics["phone_bottom_world_m"] >= initial_bottom + 0.025
        assert metrics["left_arm_drift_rad"] <= 0.02 and metrics["base_displacement_m"] <= 0.001
        assert metrics["base_rotation_rad"] <= np.deg2rad(0.1)
        assert metrics["box_displacement_m"] <= 0.01 and metrics["box_tilt_degrees"] < 5
        stable = stable + 1 if ok and lifted else 0
    assert lifted and stable >= HOLD
    return dict(independent_native_success=True, stable_frames=stable, callbacks=counter, frames=n)


def audit_folder(directory, result):
    from scripts.g1d.folder_runtime.protocol import load
    from scripts.g1d.folder_runtime.shape import load_profile, reconstruct, verify_substeps
    from scripts.g1d.unscrew_runtime.judge import Judge

    profile = load_profile("synthetic_a4_hard_source_recovered_v1")
    task = result["task"]
    judge = Judge(load(task))
    binding = geometry = hand_links = None
    if task == "g1d_folder_return_to_rack":
        from scripts.g1d.rack_native import rack_binding, reconstruct
        from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

        binding = rack_binding()

    with gzip.open(directory / "original_folder_native.jsonl.gz", "rt") as f:
        frames = [json.loads(line) for line in f]
    assert len(frames) == result["frames"]
    for index, frame in enumerate(frames):
        assert frame["step"] == index
        raw = frame["metrics"]["raw"]
        assert np.asarray(raw["finger_positions"]).shape == (2, 20)
        verify_substeps(raw, index)
        if binding is not None:
            assert raw["rack_asset"] == binding
            assert raw["hand_model"] == "g1d_wuji_hand2_2"
            root = Path(__file__).resolve().parents[3] / "Assets/Robots" / raw["hand_model"]
            urdf = root / "robot.urdf"
            assert hashlib.sha256(urdf.read_bytes()).hexdigest() == raw["hand_urdf_sha256"]
            if geometry is None:
                from scripts.dexhands.bench.arm_mesh_guard import source_filters

                contract = json.loads((root / "model_contract.json").read_text())
                geometry = RobotGeometry(urdf, physics_contract=source_filters(urdf, contract))
                dynamics = json.loads((root / "vendor_dynamics.json").read_text())
                hand_links = set(dynamics["right"]["rigid_bodies"])
            poses = raw["hand_link_poses_world_wxyz"]
            vertices = []
            for name, _, points, _ in geometry.colliders:
                if name not in hand_links:
                    continue
                pose = np.asarray(poses[name], float)
                assert pose.shape == (7,) and np.isfinite(pose).all()
                assert abs(np.linalg.norm(pose[3:]) - 1) < 1e-3
                from scripts.g1d.scripted_demo import from_wxyz

                vertices.append(from_wxyz(pose[3:]).apply(points) + pose[:3])
            assert vertices
            points = np.concatenate(vertices)
            np.testing.assert_allclose(raw["hand_bounds_world"], [points.min(0), points.max(0)], atol=1e-7, rtol=0)
        judge.update(reconstruct(raw, profile), index)
    assert judge.success, judge.result()
    return dict(independent_native_success=True, frames=len(frames), judgement=judge.result())
