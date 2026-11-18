"""Preserve declared body channels through the official three-RGB converter."""

import json
from types import SimpleNamespace

import numpy as np

BODY_NAMES = ["waist_yaw", "waist_pitch", "lift_height"]
BODY_KEYS = ["waist_joint_state", "lift_joint_state"]


def body_arrays(handle):
    count = len(handle["action/left_arm_joint_states"])
    arrays = {group: [handle[f"{group}/{key}s"][()] for key in BODY_KEYS] for group in ["state", "action"]}
    if any(values.shape != (count, width) for group in arrays.values() for values, width in zip(group, [2, 1])):
        raise ValueError("Body channels differ from the arm frame count")
    state = np.concatenate(arrays["state"], axis=1)
    action = np.concatenate(arrays["action"], axis=1)
    if state.shape != (count, 3) or action.shape != state.shape:
        raise ValueError("Body channels differ from the arm frame count")
    if not np.isfinite(state).all() or not np.isfinite(action).all():
        raise ValueError("Non-finite body channels")
    return state.astype(np.float32), action.astype(np.float32)


class BodyFrames:
    def __init__(self, dataset, state, action):
        self.dataset = dataset
        self.state, self.action = state, action
        self.index = 0

    def add_frame(self, frame):
        self.dataset.add_frame(
            dict(
                frame,
                **{"observation.body_state": self.state[self.index], "body_action": self.action[self.index]},
            )
        )
        self.index += 1

    def save_episode(self):
        if self.index != len(self.action):
            raise ValueError("Converter did not consume every body command")
        return self.dataset.save_episode()


def enable_if_declared(converter, pattern):
    import h5py

    paths = [
        path
        for *_, files in converter._collect_target_input_files(converter._discover_conversion_targets([pattern]))
        for path in files
    ]
    declarations = []
    for path in paths:
        with h5py.File(path, "r") as handle:
            raw = handle.get("additional_info/body_state_keys")
            declared = json.loads(raw[()].decode()) if raw is not None else None
            if declared is not None and declared != BODY_KEYS:
                raise ValueError("Unsupported declared body state order")
            declarations.append(declared is not None)
    if not any(declarations):
        return False
    if not all(declarations):
        raise ValueError("A body-feature dataset contains undeclared episodes")
    factory = converter.LeRobotDataset

    def create(**kwargs):
        features = dict(kwargs["features"])
        for key in ["observation.body_state", "body_action"]:
            features[key] = dict(dtype="float32", shape=(3,), names=[BODY_NAMES])
        return factory.create(**dict(kwargs, features=features))

    converter.LeRobotDataset = SimpleNamespace(create=create)
    original = converter.convert_one

    def convert_one(path, dataset, *args, **kwargs):
        with h5py.File(path, "r") as handle:
            state, action = body_arrays(handle)
        return original(path, BodyFrames(dataset, state, action), *args, **kwargs)

    converter.convert_one = convert_one
    return True
