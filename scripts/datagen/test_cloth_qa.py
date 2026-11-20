"""Body-aware cloth QA preserves full control and recomputes material geometry."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from scripts.datagen.body_export import BodyFrames, body_arrays, enable_if_declared
from scripts.datagen.cloth_qa import audit, encoded


def test_body_frame_adapter_preserves_arm_values_and_all_body_rows():
    frames = []
    saved = []
    dataset = SimpleNamespace(add_frame=lambda frame: frames.append(frame), save_episode=lambda: saved.append(True))
    state = np.arange(9, dtype=np.float32).reshape(3, 3)
    action = state + 0.5
    wrapper = BodyFrames(dataset, state, action)
    for index in range(3):
        wrapper.add_frame({"action": np.array([index], dtype=np.float32)})
    wrapper.save_episode()
    assert saved == [True]
    np.testing.assert_array_equal(frames[2]["action"], [2])
    np.testing.assert_array_equal(frames[2]["body_action"], action[2])
    np.testing.assert_array_equal(frames[0]["observation.body_state"], state[0])
    with pytest.raises(ValueError, match="every body command"):
        BodyFrames(dataset, state, action).save_episode()


def test_body_schema_rejects_mixed_declared_and_legacy_inputs(tmp_path):
    paths = [tmp_path / "first.hdf5", tmp_path / "second.hdf5"]
    for index, path in enumerate(paths):
        with h5py.File(path, "w") as handle:
            if index == 0:
                handle["additional_info/body_state_keys"] = json.dumps(["waist_joint_state", "lift_joint_state"])
    converter = SimpleNamespace(
        _discover_conversion_targets=lambda patterns: [],
        _collect_target_input_files=lambda targets: [(None, None, None, None, paths)],
    )
    with pytest.raises(ValueError, match="undeclared"):
        enable_if_declared(converter, "test.task.env")
    with h5py.File(paths[0], "a") as handle:
        del handle["additional_info/body_state_keys"]
    assert not enable_if_declared(converter, "test.task.env")


@pytest.fixture
def cloth(tmp_path, monkeypatch):
    count = 30
    x, y = np.meshgrid(np.linspace(-0.15, 0.15, 5), np.linspace(-0.15, 0.15, 5))
    rest = np.c_[x.ravel(), y.ravel(), np.zeros(x.size)]
    final = np.c_[-np.abs(rest[:, 0]), np.abs(rest[:, 1]), np.full(x.size, 0.751)]
    first = np.c_[rest[:, 0], np.abs(rest[:, 1]), np.full(x.size, 0.751)]
    names = ["LZ_mt_Joint", "LZ_it_Joint", "torso_Joint", "Yaw_Joint"]
    states = np.tile([0.035, 0.035, 0.0, 0.0], (count, 1))
    urdf = tmp_path / "runtime/Assets/Robots/g1d/g1d_dex1.urdf"
    urdf.parent.mkdir(parents=True)
    urdf.write_text(
        "<robot>"
        + "".join(f'<joint name="{name}"><limit lower="-1" upper="1" velocity="2" /></joint>' for name in names)
        + "</robot>"
    )
    raw = tmp_path / "episode.hdf5"
    with h5py.File(raw, "w") as handle:
        handle["action/left_arm_joint_states"] = np.zeros((count, 7))
        for group in ["state", "action"]:
            handle[f"{group}/waist_joint_states"] = np.zeros((count, 2))
            handle[f"{group}/lift_joint_states"] = np.full((count, 1), 0.07)
        for side in ["left", "right"]:
            handle[f"state/{side}_ee_joint_states"] = np.ones((count, 1))
    captures = [
        dict(
            event="capture",
            tick=index,
            both_pad_contact_counts=[4, 4],
            contact_signed_distance_m=[0.001, 0.001],
            mass_preserved=True,
            acquisition_displacement_m=0,
            independent_layer_counts=[4, 4],
        )
        for index in range(4)
    ]
    events = captures + [dict(event="release") for _ in range(4)]
    privileged = dict(
        cloth_rest_nodes=rest,
        cloth_first_nodes=first,
        cloth_tail_nodes=np.tile(final, (count, 1, 1)),
        cloth_fold_signs=np.array([-1, 1]),
        cloth_held_counts=np.zeros((count, 2)),
        cloth_masses=np.full(x.size, 0.001),
        cloth_capture_events_json=encoded(events),
        full_joint_states=states,
        aux_action_waist_joint_state=np.zeros((count, 2)),
        aux_action_lift_joint_state=np.full((count, 1), 0.07),
        cloth_scene_profile_json=encoded(dict(root_rot_wxyz=[1, 0, 0, 0], root_pos=[0, 0, 0])),
    )
    quality = dict(
        frames=count,
        full_joint_names=names,
        raw=str(raw),
        particle_mass_sum_kg=0.025,
        robot_asset_name="g1d",
        source_case=str(tmp_path),
        robot_urdf_sha256=hashlib.sha256(urdf.read_bytes()).hexdigest(),
    )
    from scripts.g1d.unscrew_runtime import tabletop_geometry
    from scripts.g1d.xense_gripper.cloth_runtime import corner_robot_guard

    monkeypatch.setattr(tabletop_geometry, "RobotGeometry", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        corner_robot_guard,
        "RobotCollisionGuard",
        lambda *args, **kwargs: SimpleNamespace(check=lambda values: dict(passed=True)),
    )
    return privileged, quality


def test_cloth_audit_recomputes_geometry_mass_and_body_consistency(cloth):
    privileged, quality = cloth
    report = audit(privileged, quality)
    assert report["body_frames_verified"] == 30
    assert report["p95_target_error_m"] < 1e-8
    privileged["cloth_masses"][0] = 0
    with pytest.raises(AssertionError):
        audit(privileged, quality)


def test_cloth_audit_rejects_unfolded_layers_and_missing_body_frames(cloth):
    privileged, quality = cloth
    privileged["cloth_tail_nodes"][:, :10, 0] += 0.2
    with pytest.raises(AssertionError, match="four-layer geometry"):
        audit(privileged, quality)
    with h5py.File(quality["raw"], "a") as handle:
        del handle["action/lift_joint_states"]
        handle["action/lift_joint_states"] = np.zeros((29, 1))
        with pytest.raises(ValueError, match="arm frame count"):
            body_arrays(handle)


def test_cloth_audit_applies_urdf_velocity_limit_to_fingers(cloth):
    import xml.etree.ElementTree as ET

    from scripts.datagen.cloth_qa import digest

    privileged, quality = cloth
    name = "left_dex1_finger_joint_1"
    quality["full_joint_names"].append(name)
    privileged["full_joint_states"] = np.c_[privileged["full_joint_states"], np.arange(30) * 0.01]
    path = Path(quality["source_case"]) / "runtime/Assets/Robots/g1d/g1d_dex1.urdf"
    tree = ET.parse(path)
    joint = ET.SubElement(tree.getroot(), "joint", name=name)
    ET.SubElement(joint, "limit", lower="0", upper="1", velocity="0.2")
    tree.write(path)
    quality["robot_urdf_sha256"] = digest(path)
    with pytest.raises(AssertionError, match="joint velocity exceeds URDF limit"):
        audit(privileged, quality)


def test_cloth_audit_rejects_changed_source_manifest(cloth):
    privileged, quality = cloth
    raw = Path(quality["raw"])
    raw.with_name("source_manifest.json").write_text("{}")
    quality["revision"] = {"frozen_source_manifest_sha256": "0" * 64}
    with h5py.File(raw, "a") as handle:
        handle["additional_info/source_manifest"] = "source_manifest.json"
    with pytest.raises(AssertionError, match="source manifest SHA256 differs"):
        audit(privileged, quality)


def test_staging_preserves_recorded_execution_type_and_source(tmp_path, monkeypatch):
    from scripts.datagen import cloth_qa

    source = tmp_path / "source"
    source.mkdir()
    metadata = {
        "native_outcome": {"native_task_success": True},
        "independent_cloth_audit": {"passed": True},
        "episode_000000": {"frames": 32},
        "layout": {},
        "scene_profile": {},
        "cloth_physics": {"particle_mass_sum_kg": 0.025, "executed_action_dtype": "float64"},
        "source_manifest": {},
        "summary": {"metrics": {"fold_target_signs": [-1, 1]}},
        "kinematic_events": [],
    }
    for name, value in metadata.items():
        (source / (name + ".json")).write_text(json.dumps(value))
    (source / "launch.json").write_text(
        json.dumps(
            {
                "source_manifest_sha256": cloth_qa.digest(source / "source_manifest.json"),
                "runtime_station": "dex130_cloth_g1d",
                "source_revision": {"commit": "test"},
                "layout_sha256": "test",
            }
        )
    )
    np.savez(
        source / "trace.npz",
        trajectory=np.zeros((32, 4, 3)),
        phase=["first_close"] + ["second_close"] * 31,
        held=np.zeros((32, 2)),
    )
    np.save(source / "final_masses.npy", np.ones(4))
    mesh = source / "runtime/Assets/Object/Real2Sim/Garment/microfiber_towel/00000/mesh.npz"
    mesh.parent.mkdir(parents=True)
    np.savez(mesh, points=np.zeros((4, 3)))
    urdf = source / "runtime/Assets/Robots/g1d/g1d_dex1.urdf"
    urdf.parent.mkdir(parents=True)
    urdf.write_text("<robot/>")
    raw = source / "episode_000000.hdf5"
    with h5py.File(raw, "w") as handle:
        handle["additional_info/full_joint_names"] = json.dumps(
            ["torso_Joint", "Yaw_Joint", "LZ_mt_Joint", "LZ_it_Joint"]
        )
        handle["additional_info/env_cfg"] = "dex130_cloth_g1d"
        handle["additional_info/executed_action_dtype"] = "float64"
        handle["privileged/full_joint_states"] = np.zeros((32, 4))
        handle["privileged/aux_action_waist_joint_state"] = np.zeros((32, 2))
        handle["privileged/aux_action_lift_joint_state"] = np.zeros((32, 1))
        handle["instruction"] = "Fold twice."
    before = cloth_qa.digest(raw)
    monkeypatch.setattr(cloth_qa, "planned_poses", lambda layout: {})
    result = cloth_qa.stage(source, tmp_path / "run")
    assert result["executed_action_dtype"] == "float64"
    assert cloth_qa.digest(raw) == before
    with h5py.File(result["raw"], "r") as handle:
        assert handle["additional_info/executed_action_dtype"][()].decode() == "float64"


def test_cloth_source_binding_uses_actual_aurora_frozen_model(tmp_path):
    from scripts.datagen.cloth_qa import source_binding
    from scripts.datagen.export import camera_mapping

    urdf = tmp_path / "frozen_runtime/Assets/Robots/g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"
    urdf.parent.mkdir(parents=True)
    urdf.write_text("<robot/>")
    asset, runtime, resolved = source_binding(tmp_path, {"robot_asset": "g1d_aurora_lite_ws"})
    assert asset == "g1d_aurora_lite_ws" and resolved == urdf
    assert runtime == tmp_path / "frozen_runtime"
    assert camera_mapping(["cam_head", "cam_head_right", "cam_third"]) == {
        "cam_head": "cam_head",
        "cam_head_right": "cam_head_right",
        "cam_third": "cam_third",
    }
    assert camera_mapping(["cam_head", "cam_left_wrist", "cam_right_wrist"])["cam_high"] == "cam_head"
    with pytest.raises(ValueError, match="frozen source robot"):
        source_binding(tmp_path, {"robot_asset": "g1d"})
    with pytest.raises(ValueError, match="unique native camera"):
        camera_mapping(["cam_head", "cam_head"])
