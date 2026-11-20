"""Stage cloth recordings for the shared exporter and independently audit them."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.datagen.body_export import BODY_KEYS, body_arrays
from scripts.datagen.collect import CAMERAS, planned_poses
from scripts.g1d.xense_gripper.cloth_runtime.replay import execution_dtype
from scripts.objects.towel_twofold import measure

ACCEPTANCE = "cloth_four_layers_body_channels_v1"
HOLD = 30


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def encoded(value):
    return np.frombuffer(json.dumps(value).encode(), dtype=np.uint8)


def source_binding(source, profile):
    """Resolve the actual frozen robot; keep Dex1 and Aurora names explicit."""
    source = Path(source)
    asset = profile.get("robot_asset", "g1d")
    filenames = {"g1d": "g1d_dex1.urdf", "g1d_aurora_lite_ws": "g1d_aurora_lite_ws.urdf"}
    if asset not in filenames:
        raise ValueError("Unsupported recorded cloth robot")
    candidates = [
        (source / name, source / name / "Assets/Robots" / asset / filenames[asset])
        for name in ("runtime", "frozen_runtime")
    ]
    existing = [(root, urdf) for root, urdf in candidates if urdf.is_file()]
    if len(existing) != 1:
        raise ValueError("Exactly one frozen source robot is required")
    return asset, *existing[0]


def audit(privileged, quality):
    import h5py

    rest = privileged["cloth_rest_nodes"]
    first = privileged["cloth_first_nodes"]
    signs = tuple(map(int, privileged["cloth_fold_signs"]))
    tails = privileged["cloth_tail_nodes"]
    count = quality["frames"]
    assert tails.shape == (HOLD, len(rest), 3) and np.isfinite(tails).all()
    for nodes in tails:
        metrics, passed = measure(rest, nodes, signs)
        assert passed, "Final thirty native cloth states fail four-layer geometry"
    target = np.c_[rest[:, 0], np.abs(rest[:, 1])]
    shift = np.median(first[:, :2] - target, axis=0)
    first_error = float(np.quantile(np.linalg.norm(first[:, :2] - shift - target, axis=1), 0.95))
    assert first_error < 0.035 and 0.3 < np.ptp(first[:, 1]) / np.ptp(rest[:, 1]) < 0.7
    held = privileged["cloth_held_counts"]
    assert held.shape == (count, 2) and not np.any(held[-HOLD:])
    masses = privileged["cloth_masses"]
    assert np.isfinite(masses).all() and np.all(masses > 0)
    assert np.isclose(masses.sum(), quality["particle_mass_sum_kg"], atol=1e-6)
    events = json.loads(privileged["cloth_capture_events_json"].tobytes())
    captures = [event for event in events if event["event"] == "capture"]
    releases = [event for event in events if event["event"] == "release"]
    assert len(captures) == len(releases) == 4
    for event in captures:
        assert min(event["both_pad_contact_counts"]) >= 2
        assert max(event["contact_signed_distance_m"]) <= 0.0011
        assert event["mass_preserved"] and event["acquisition_displacement_m"] == 0
    assert all(
        min(event["independent_layer_counts"]) >= 4 for event in sorted(captures, key=lambda row: row["tick"])[-2:]
    )
    names = quality["full_joint_names"]
    states = privileged["full_joint_states"]
    assert states.shape == (count, len(names)) and np.isfinite(states).all()
    body = states[:, [names.index("torso_Joint"), names.index("Yaw_Joint")]]
    lift = states[:, names.index("LZ_mt_Joint")] + states[:, names.index("LZ_it_Joint")]
    body = np.c_[body, lift]
    with h5py.File(quality["raw"], "r") as handle:
        declared_manifest = handle.get("additional_info/source_manifest")
        if declared_manifest is not None:
            manifest_name = declared_manifest[()].decode()
            assert manifest_name in {"source_manifest.json", "complete_source_manifest.json"}, (
                "Unsupported manifest path"
            )
            manifest = Path(quality["raw"]).parent / manifest_name
            assert digest(manifest) == quality["revision"]["frozen_source_manifest_sha256"], (
                "Frozen source manifest SHA256 differs"
            )
        stored_body, body_actions = body_arrays(handle)
        np.testing.assert_allclose(stored_body, body, rtol=0, atol=1e-7)
        np.testing.assert_allclose(
            body_actions,
            np.c_[
                privileged["aux_action_waist_joint_state"],
                privileged["aux_action_lift_joint_state"],
            ],
            rtol=0,
            atol=1e-7,
        )
        for side in ["left", "right"]:
            assert np.min(handle[f"state/{side}_ee_joint_states"][-HOLD:]) >= 0.8
    profile = json.loads(privileged["cloth_scene_profile_json"].tobytes())
    old_asset = os.environ.get("CLOTH_ROBOT_ASSET")
    os.environ["CLOTH_ROBOT_ASSET"] = quality["robot_asset_name"]
    try:
        from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry
        from scripts.g1d.xense_gripper.cloth_runtime.corner_robot_guard import RobotCollisionGuard

        asset, _, urdf = source_binding(quality["source_case"], profile)
        assert asset == quality["robot_asset_name"]
        assert digest(urdf) == quality["robot_urdf_sha256"]
        root = np.eye(4)
        q = profile["root_rot_wxyz"]
        root[:3, :3] = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
        root[:3, 3] = profile["root_pos"]
        guard = RobotCollisionGuard(
            SimpleNamespace(ROOT=root, DEFAULT={}), None, profile, geometry=RobotGeometry(urdf, margin=0.0001)
        )
        limits = {joint.get("name"): joint.find("limit") for joint in ET.parse(urdf).getroot().findall("joint")}
        for index, name in enumerate(names):
            if name not in limits or limits[name] is None:
                continue
            limit = limits[name]
            assert states[:, index].min() >= float(limit.get("lower")) - 0.001
            assert states[:, index].max() <= float(limit.get("upper")) + 0.001
            assert np.max(np.abs(np.diff(states[:, index]) * 30)) <= float(limit.get("velocity")) + 1e-6, (
                f"Recorded joint velocity exceeds URDF limit for {name}"
            )
        for index, row in enumerate(states):
            result = guard.check(dict(zip(names, map(float, row))))
            assert result["passed"], dict(frame=index, **result)
    finally:
        if old_asset is None:
            os.environ.pop("CLOTH_ROBOT_ASSET", None)
        else:
            os.environ["CLOTH_ROBOT_ASSET"] = old_asset
    return dict(metrics, first_fold_error_m=first_error, body_frames_verified=count, contact_captures=4)


def stage(source, run):
    import h5py

    source, run = Path(source).resolve(), Path(run).resolve()
    outcome = json.loads((source / "native_outcome.json").read_text())
    independent = json.loads((source / "independent_cloth_audit.json").read_text())
    if not outcome["native_task_success"] or not independent["passed"]:
        raise ValueError("Standard cloth staging requires accepted native geometry and contact evidence")
    receipt = json.loads((source / "launch.json").read_text())
    original = json.loads((source / "episode_000000.json").read_text())
    layout = json.loads((source / "layout.json").read_text())
    profile = json.loads((source / "scene_profile.json").read_text())
    asset, runtime, urdf = source_binding(source, profile)
    physics = json.loads((source / "cloth_physics.json").read_text())
    raw = run / "raw/seed56100/episode_000000.hdf5"
    raw.parent.mkdir(parents=True, exist_ok=False)
    shutil.copy2(source / "episode_000000.hdf5", raw)
    manifest = source / "source_manifest.json"
    if digest(manifest) != receipt["source_manifest_sha256"]:
        raise ValueError("Source runtime manifest differs from the launch receipt")
    shutil.copy2(manifest, raw.parent / manifest.name)
    with np.load(source / "trace.npz") as trace:
        nodes, phases, held = trace["trajectory"], trace["phase"], trace["held"]
    split = int(np.flatnonzero(np.char.startswith(phases, "second_"))[0])
    rest = np.load(runtime / "Assets/Object/Real2Sim/Garment/microfiber_towel/00000/mesh.npz")["points"]
    with h5py.File(raw, "a") as handle:
        names = json.loads(handle["additional_info/full_joint_names"][()].decode())
        states = handle["privileged/full_joint_states"][()]
        for key, columns in [
            ("waist_joint_state", [names.index("torso_Joint"), names.index("Yaw_Joint")]),
            ("lift_joint_state", [names.index("LZ_mt_Joint"), names.index("LZ_it_Joint")]),
        ]:
            values = states[:, columns]
            if key == "lift_joint_state":
                values = values.sum(axis=1, keepdims=True)
            handle[f"state/{key}s"] = values.astype(np.float32)
            handle[f"action/{key}s"] = handle[f"privileged/aux_action_{key}"][()]
        if "additional_info/source_manifest" in handle:
            handle["additional_info/source_recorded_manifest_name"] = handle["additional_info/source_manifest"][()]
            del handle["additional_info/source_manifest"]
        handle["additional_info/source_manifest"] = "source_manifest.json"
        handle["additional_info/source_recorded_env_cfg"] = handle["additional_info/env_cfg"][()]
        del handle["additional_info/env_cfg"]
        handle["additional_info/env_cfg"] = receipt["runtime_station"]
        handle["additional_info/body_state_keys"] = json.dumps(BODY_KEYS)
        dtype_key = "additional_info/executed_action_dtype"
        if dtype_key in handle:
            assert handle[dtype_key][()].decode() == execution_dtype(source).name, "Recorded execution dtype differs"
        else:
            handle[dtype_key] = execution_dtype(source).name
        handle["additional_info/layout"] = "g1d_fold_towel_twice_0.json"
        data = dict(
            cloth_rest_nodes=rest,
            cloth_first_nodes=nodes[split - 1],
            cloth_tail_nodes=nodes[-HOLD:],
            cloth_held_counts=held,
            cloth_fold_signs=json.loads((source / "summary.json").read_text())["metrics"]["fold_target_signs"],
            cloth_masses=np.load(source / "final_masses.npy"),
            cloth_capture_events_json=encoded(json.loads((source / "kinematic_events.json").read_text())),
            cloth_scene_profile_json=encoded(profile),
            cloth_phase=phases.astype("S64"),
        )
        for key, value in data.items():
            handle.create_dataset("privileged/" + key, data=np.asarray(value), compression="gzip")
        instruction = handle["instruction"][()].decode()
    quality = dict(
        original,
        raw=str(raw),
        task="g1d_fold_towel_twice",
        plugin="scripts.datagen.cloth_qa",
        acceptance_version=ACCEPTANCE,
        hold_frames=HOLD,
        stable_frames=HOLD,
        accepted=True,
        status="native_accepted_standard_audit_pending",
        instruction=instruction,
        env_cfg=receipt["runtime_station"],
        config_name=receipt["runtime_station"],
        cameras=original.get("cameras", list(CAMERAS)),
        body_state_keys=BODY_KEYS,
        executed_action_dtype=execution_dtype(source).name,
        full_joint_names=names,
        revision=receipt["source_revision"],
        expert=None,
        layout_seed=56100,
        layout_id=0,
        layout_file="g1d_fold_towel_twice_0.json",
        layout_sha256=receipt["layout_sha256"],
        planned_poses=planned_poses(layout),
        source_case=str(source),
        source_raw_sha256=digest(source / "episode_000000.hdf5"),
        particle_mass_sum_kg=physics["particle_mass_sum_kg"],
        robot_asset_name=asset,
        robot_urdf_sha256=digest(urdf),
    )
    raw.with_suffix(".json").write_text(json.dumps(quality, indent=2) + "\n")
    (run / "collection_config.json").write_text(json.dumps(dict(revision=quality["revision"]), indent=2) + "\n")
    return quality


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    arguments = parser.parse_args()
    result = stage(arguments.source, arguments.run)
    print(json.dumps(dict(raw=result["raw"], frames=result["frames"], body_state_keys=BODY_KEYS)))
