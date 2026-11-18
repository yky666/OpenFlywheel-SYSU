"""Recorded cloth replay retains body commands and capture-stage context."""

import json
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from scripts.g1d.xense_gripper.cloth_runtime.replay import RecordedActions


def source(tmp_path):
    count = 4
    quality = dict(frames=count, state_keys=["left_arm_joint_state"])
    (tmp_path / "episode_000000.json").write_text(json.dumps(quality))
    (tmp_path / "native_outcome.json").write_text(json.dumps(dict(native_task_success=True, controller_completed=True)))
    (tmp_path / "summary.json").write_text(json.dumps(dict(metrics=dict(fold_target_signs=[-1, 1]))))
    np.savez(tmp_path / "trace.npz", phase=["first_approach", "first_close", "second_approach", "second_close"])
    with h5py.File(tmp_path / "episode_000000.hdf5", "w") as handle:
        for group in ["state", "action"]:
            handle[f"{group}/left_arm_joint_states"] = np.arange(28, dtype=np.float32).reshape(count, 7)
        handle["privileged/aux_action_waist_joint_state"] = np.arange(8, dtype=np.float32).reshape(count, 2)
        handle["privileged/aux_action_lift_joint_state"] = np.full((count, 1), 0.07, dtype=np.float32)
        handle["additional_info/full_joint_names"] = json.dumps(
            ["LZ_mt_Joint", "LZ_it_Joint", "torso_Joint", "Yaw_Joint"]
        )
        handle["privileged/full_joint_states"] = np.zeros((count, 4), dtype=np.float32)
    return tmp_path


def test_saved_commands_keep_body_channels_and_observer_context(tmp_path):
    recording = RecordedActions(source(tmp_path))
    env = SimpleNamespace(contact_grasp=SimpleNamespace(allow_capture=True))
    first = recording.first_fold(env, None)
    command = next(first)
    assert not env.contact_grasp.allow_capture
    np.testing.assert_array_equal(command["waist_joint_state"], [0, 1])
    np.testing.assert_array_equal(command["lift_joint_state"], np.array([0.07], dtype=np.float32))
    command["left_arm_joint_state"][:] = 0
    assert recording.actions["left_arm_joint_state"][0, -1] == 6
    next(first)
    assert env.contact_grasp.allow_capture and not env.require_two_layers
    second = recording.second_fold(env, None)
    next(second)
    assert not env.contact_grasp.allow_capture
    next(second)
    assert env.contact_grasp.allow_capture and env.require_two_layers
    assert env.fold_target_signs == (-1, 1)


def test_replay_refuses_truncated_body_commands_and_partial_success(tmp_path):
    directory = source(tmp_path)
    with h5py.File(directory / "episode_000000.hdf5", "a") as handle:
        del handle["privileged/aux_action_lift_joint_state"]
        handle["privileged/aux_action_lift_joint_state"] = np.zeros((3, 1))
    with pytest.raises(ValueError, match="body command dimensions"):
        RecordedActions(directory)
    (directory / "native_outcome.json").write_text(
        json.dumps(dict(native_task_success=False, controller_completed=True))
    )
    with pytest.raises(ValueError, match="successful native source"):
        RecordedActions(directory)
