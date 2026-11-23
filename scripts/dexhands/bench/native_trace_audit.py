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
        elif result["task"] == "g1d_bimanual_unscrew":
            details = audit_unscrew(directory, result)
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


def audit_unscrew(directory, result):
    from scripts.datagen.original_phone_contacts import replay_events
    from scripts.dexhands.bench.grasp_telemetry import cup_forbidden_impulse
    from scripts.dexhands.bench.wuji22_unscrew import registered_metrics
    from scripts.g1d.dexterous_contacts import build_finger_links
    from scripts.g1d.unscrew_runtime.judge import Judge
    from scripts.g1d.unscrew_runtime.tabletop_screw import allowed_contact_pairs, task_spec

    world = json.loads((directory / "native_screw_world.json").read_text())
    colliders = {item["name"]: item for item in world["colliders"]}
    bodies = {}
    for name in ("bottle", "cap"):
        paths = {
            key.removeprefix(name).split("/collision/")[0]
            for key, item in colliders.items()
            if item.get("native_body") == name
        }
        if len(paths) != 1:
            raise ValueError("Screw audit requires exactly one native body per role")
        bodies[name] = paths.pop()
    env_path = bodies["bottle"].split("/articulation/")[0]
    if not bodies["cap"].startswith(env_path + "/articulation/"):
        raise ValueError("Screw body actors disagree on the native environment")
    robot_root = env_path + "/robot0/"
    model = result["embodiment"]
    if model != "g1d_wuji_hand2_2":
        raise ValueError("Wuji 2.2 native screw trace required")
    root = Path(__file__).resolve().parents[3] / "Assets/Robots" / model
    urdf = (root / "robot.urdf").read_text()
    robot_hash = hashlib.sha256(urdf.encode()).hexdigest()
    dynamics = json.loads((root / "vendor_dynamics.json").read_text())
    mapping = build_finger_links(urdf, {side: data["rigid_bodies"] for side, data in dynamics.items()})
    intended_colliders = {
        (robot_root + link, name.removeprefix("bottle"))
        for link, name in allowed_contact_pairs(list(mapping["right"]), world, mapping)
        if colliders[name]["label"] == "bottle"
    }
    judge = Judge(task_spec())
    baseline, active, callbacks = None, {}, 0
    first_groups = None
    body_names = {path: name for name, path in bodies.items()}
    count = 0
    with (directory / "native_screw_measurements.jsonl").open() as stream:
        for index, line in enumerate(stream):
            row = json.loads(line)
            raw = row["metrics"]["raw"]
            if row["step"] != index or raw["robot_urdf_sha256"] != robot_hash or raw["finger_link_mapping"] != mapping:
                raise ValueError("Screw trace step or robot binding mismatch")
            groups = raw["grasp_contact_groups"]
            if first_groups is None:
                first_groups = groups
            if groups != first_groups or any(
                "thumb" not in groups.get(role, []) or len(groups.get(role, [])) < 2 for role in ("bottle", "target")
            ):
                raise ValueError("Screw trace changes or omits the opposing contact groups")
            robot_paths = {robot_root + link for link in raw["native_link_poses"]}
            intended = {
                tuple(sorted((robot_root + link, bodies[body])))
                for side, body, role in (("left", "bottle", "bottle"), ("right", "cap", "target"))
                for link, digit in mapping[side].items()
                if digit in groups[role]
            }
            payload = raw["native_contact_callbacks"]
            batches = payload["batches"]
            steps = round(1 / (30 * float(raw["physics_dt"])))
            substeps = raw["substep_contacts"]
            if (
                payload["sensor_error"] is not None
                or raw["contact_sensor_error"] is not None
                or not raw["contact_reporting_seen"]
                or not 1 <= steps <= 20
                or len(substeps) != steps
                or raw["expected_physics_steps"] != steps
                or any(
                    part["control_step"] != index or part["physics_index"] != i or part["sensor_error"]
                    for i, part in enumerate(substeps)
                )
                or any(batch["control_step"] != index + 1 for batch in batches)
            ):
                raise ValueError("Incomplete screw physics contact coverage")
            active, callbacks = replay_events(active, batches, callbacks)
            if callbacks != payload["callback_end_id"]:
                raise ValueError("Screw callback counter mismatch")
            if baseline is None:
                baseline = dict(active)
            impulse, _ = cup_forbidden_impulse(batches, robot_paths, baseline, intended, intended_colliders)
            pairs = {
                (link, body_names[body])
                for contact in active.values()
                if np.linalg.norm(np.asarray(contact["impulses"], float).reshape(-1, 3), axis=1).sum() > 1e-6
                for link, body in ((contact["actor0"], contact["actor1"]), (contact["actor1"], contact["actor0"]))
                if link in robot_paths and body in body_names
            }
            if pairs != {tuple(pair) for pair in raw["gripper_pairs"]} or not np.isclose(
                impulse, raw["max_forbidden_impulse"], atol=1e-12, rtol=0
            ):
                raise ValueError("Screw contact summary disagrees with its raw callback ledger")
            if impulse > 1e-6:
                raise ValueError("Forbidden native screw contact")
            judge.update(registered_metrics(raw, world["body_geometry"]), index)
            count = index + 1
    if count != result["frames"] or not judge.success:
        raise ValueError(f"Independent screw task judge failed after {count} steps: {judge.result()}")
    return dict(independent_native_success=True, frames=count, callbacks=callbacks, judgement=judge.result())
