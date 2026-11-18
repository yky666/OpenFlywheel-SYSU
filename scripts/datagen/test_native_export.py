"""Regression coverage for real-camera and full-joint native export compatibility."""

import json
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from scripts.datagen.native_export import ARM_HAND_KEYS, configure_converter, inspect_recordings


def raw_fixture(path, lift=False):
    keys = ARM_HAND_KEYS + (["lift_joint_state"] if lift else [])
    dimensions = [7, 20, 7, 20] + ([1] if lift else [])
    names = {key: [key + str(index) for index in range(size)] for key, size in zip(keys, dimensions, strict=True)}
    if lift:
        names["lift_joint_state"] = ["lift_height"]
    with h5py.File(path, "w") as raw:
        for group in ["state", "action"]:
            for index, (key, size) in enumerate(zip(keys, dimensions, strict=True)):
                raw[f"{group}/{key}s"] = np.full((4, size), index + (group == "action"), dtype=np.float32)
        raw["instruction"] = "Put the folder in the middle slot."
        raw["additional_info/embodiment"] = "g1d_wuji_hand2_2"
        raw["additional_info/state_keys"] = json.dumps(keys)
        raw["additional_info/joint_names"] = json.dumps(names)
        raw["additional_info/action_units"] = json.dumps(
            {key: "m" if key == "lift_joint_state" else "rad" for key in keys}
        )
        raw["additional_info/frequency"] = 30
        raw["privileged/time_s"] = np.arange(4) / 30
        for camera in ["cam_head", "cam_head_right"]:
            raw[f"vision/{camera}/colors"] = np.array([b"jpeg"] * 4)
    return path, dict(frames=4, fps=30, state_keys=keys, instruction="Put the folder in the middle slot.")


@pytest.mark.parametrize("lift", [False, True])
def test_native_export_preserves_full_order_and_only_recorded_cameras(tmp_path, lift):
    path, quality = raw_fixture(tmp_path / "episode.hdf5", lift)
    contract = inspect_recordings([(path, quality)])
    dimension = 55 if lift else 54
    assert contract["dimension"] == dimension
    assert list(contract["cameras"]) == ["cam_high", "cam_head_right"]
    if lift:
        assert contract["motor_names"][-1] == "lift_height"
        assert contract["units"]["lift_joint_state"] == "m"
    converter = SimpleNamespace(
        _get_nested=lambda data, group, key: data[group][key],
        _concat_state_parts=lambda parts, name: np.concatenate([part for _, part in parts], axis=1),
        _plan_target_metadata=lambda targets: ({"target": {"per_arm_dims": [27, 27], "fps": 30}}, [27, 27], 30),
    )
    configure_converter(converter, contract)
    metadata, dimensions, fps = converter._plan_target_metadata(["target"])
    assert dimensions == [dimension]
    assert metadata["target"]["per_arm_dims"] == [dimension]
    assert fps == 30
    assert converter._build_motor_names_from_dims(dimensions) == contract["motor_names"]
    with h5py.File(path) as raw:
        loaded = {group: {key: value[()] for key, value in raw[group].items()} for group in ["state", "action"]}
        state = converter._extract_qpos(loaded)
        action = converter._extract_action(loaded)
    assert state.shape == action.shape == (4, dimension)
    np.testing.assert_array_equal(action - state, np.ones((4, dimension)))
    if lift:
        np.testing.assert_array_equal(state[:, -1], np.full(4, 4))
    assert set(converter.CAMERA_CANDIDATES) == {"cam_high", "cam_head_right"}


def test_older_native_lift_metadata_recovers_documented_logical_name(tmp_path):
    path, quality = raw_fixture(tmp_path / "episode.hdf5", True)
    with h5py.File(path, "a") as raw:
        names = json.loads(raw["additional_info/joint_names"][()].decode())
        del names["lift_joint_state"]
        del raw["additional_info/joint_names"]
        raw["additional_info/joint_names"] = json.dumps(names)
    assert inspect_recordings([(path, quality)])["motor_names"][-1] == "lift_height"


@pytest.mark.parametrize(
    "problem", ["missing_camera", "short_camera", "shape", "timestamps", "names", "units", "instruction"]
)
def test_native_export_rejects_corrupt_or_incomplete_declared_recordings(tmp_path, problem):
    path, quality = raw_fixture(tmp_path / "episode.hdf5")
    with h5py.File(path, "a") as raw:
        if problem == "missing_camera":
            del raw["vision/cam_head_right"]
        elif problem == "short_camera":
            del raw["vision/cam_head_right/colors"]
            raw["vision/cam_head_right/colors"] = np.array([b"jpeg"] * 3)
        elif problem == "shape":
            del raw["action/right_ee_joint_states"]
            raw["action/right_ee_joint_states"] = np.zeros((4, 1))
        elif problem == "timestamps":
            raw["privileged/time_s"][2] += 0.01
        elif problem == "names":
            del raw["additional_info/joint_names"]
            raw["additional_info/joint_names"] = "{}"
        elif problem == "units":
            del raw["additional_info/action_units"]
            raw["additional_info/action_units"] = "{}"
        elif problem == "instruction":
            quality["instruction"] = "Different instruction."
    with pytest.raises(ValueError):
        inspect_recordings([(path, quality)])


def test_legacy_export_path_and_mixed_schema_rejection(tmp_path):
    legacy = tmp_path / "legacy.hdf5"
    with h5py.File(legacy, "w"):
        pass
    assert inspect_recordings([(legacy, {})]) is None
    native = raw_fixture(tmp_path / "native.hdf5")
    with pytest.raises(ValueError, match="homogeneous"):
        inspect_recordings([native, (legacy, {})])
    with pytest.raises(ValueError, match="homogeneous"):
        inspect_recordings([native, raw_fixture(tmp_path / "lift.hdf5", True)])
