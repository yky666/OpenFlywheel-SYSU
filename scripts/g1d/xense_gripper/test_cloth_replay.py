"""Recorded cloth replay retains body commands and capture-stage context."""

import json
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from scripts.g1d.xense_gripper.cloth_runtime.replay import RecordedActions, canonical_commands, execution_dtype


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


def test_state_comparison_reuses_pre_action_observation(tmp_path):
    recording = RecordedActions(source(tmp_path))

    class JointRow:
        def detach(self):
            return self

        def cpu(self):
            return self

        def numpy(self):
            return recording.full_states[0].copy()

    robot = SimpleNamespace(joint_names=recording.names, data=SimpleNamespace(joint_pos=[JointRow()]))
    env = SimpleNamespace(grasp=SimpleNamespace(hands=[{"key": robot}]))
    action = {key: rows[0].copy() for key, rows in recording.actions.items()}
    observation = {"state": {key: rows[0].copy() for key, rows in recording.states.items()}}
    recording.before(env, action, observation)
    assert max(recording.deviation.values()) == 0
    assert recording.command_error == 0


def test_canonical_commands_match_recorded_precision_without_mutating_the_plan():
    planned = {"left_arm_joint_state": np.array([np.pi, 0.123456789123], dtype=np.float64), "lift_joint_state": [0.07]}
    issued = canonical_commands(planned)
    assert all(values.dtype == np.float64 for values in issued.values())
    np.testing.assert_array_equal(issued["left_arm_joint_state"], planned["left_arm_joint_state"].astype(np.float32))
    issued["left_arm_joint_state"][0] = 0
    assert planned["left_arm_joint_state"][0] == np.pi


def test_cloth_recording_uses_actual_runtime_config(tmp_path, monkeypatch):
    from scripts.g1d.xense_gripper.cloth_runtime import towel_demo_recording

    recorded = {}
    monkeypatch.setattr(
        towel_demo_recording, "write_trajectory", lambda path, instruction, info, *args: recorded.update(info)
    )
    (tmp_path / "scene_profile.json").write_text(json.dumps({"env_cfg": "aurora30_cloth_g1d", "scene": "g1d"}))
    (tmp_path / "source_manifest.json").write_text("{}")
    recorder = towel_demo_recording.DemoRecorder.__new__(towel_demo_recording.DemoRecorder)
    recorder.env = SimpleNamespace(eval_cfg={"config_name": "dex130_cloth_g1d"}, dt=1 / 600)
    recorder.dest = tmp_path
    recorder.keys = ["left_arm_joint_state"]
    recorder.states = {"left_arm_joint_state": [np.zeros(7)]}
    recorder.actions = {"left_arm_joint_state": [np.zeros(7)]}
    recorder.images, recorder.aux = {}, {}
    recorder.full_states, recorder.full_joint_names = [], []
    recorder.instruction = "Fold the towel twice."
    recorder.finish({"frames": 1, "task_success": True, "grasp_model": "native contact"})
    assert recorded["env_cfg"] == "dex130_cloth_g1d"
    assert recorded["source_manifest"] == "source_manifest.json"
    assert json.loads((tmp_path / "episode_000000.json").read_text())["env_cfg"] == "dex130_cloth_g1d"


def test_replay_restores_legacy_and_declared_interpolation_types(tmp_path):
    assert execution_dtype(tmp_path) == np.dtype("float64")
    (tmp_path / "launch.json").write_text(json.dumps({"replay_source": "older-expert"}))
    assert execution_dtype(tmp_path) == np.dtype("float32")
    physics = tmp_path / "cloth_physics.json"
    physics.write_text(json.dumps({"executed_action_dtype": "float64"}))
    assert execution_dtype(tmp_path) == np.dtype("float64")
    physics.write_text(json.dumps({"executed_action_dtype": "int64"}))
    with pytest.raises(ValueError, match="execution dtype"):
        execution_dtype(tmp_path)
