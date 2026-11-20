"""Execute saved cloth commands and compare fresh native pre-action states."""

import hashlib
import json
from pathlib import Path

import numpy as np


def canonical_commands(action, dtype=np.float64):
    """Keep recorded float32 values while preserving the source interpolation input type."""
    return {key: np.asarray(value, dtype=np.float32).astype(dtype, copy=True) for key, value in action.items()}


def execution_dtype(source):
    source = Path(source)
    physics_path = source / "cloth_physics.json"
    physics = json.loads(physics_path.read_text()) if physics_path.exists() else {}
    name = physics.get("executed_action_dtype")
    if name is None:
        receipt_path = source / "launch.json"
        receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
        name = "float32" if receipt.get("replay_source") else "float64"
    if name not in {"float32", "float64"}:
        raise ValueError("Unsupported recorded execution dtype")
    return np.dtype(name)


class RecordedActions:
    def __init__(self, source):
        import h5py

        self.source = Path(source).resolve()
        self.action_dtype = execution_dtype(self.source)
        self.path = self.source / "episode_000000.hdf5"
        self.quality = json.loads(self.path.with_suffix(".json").read_text())
        outcome = json.loads((self.source / "native_outcome.json").read_text())
        if not outcome["native_task_success"] or not outcome["controller_completed"]:
            raise ValueError("Replay requires a completed successful native source")
        self.count = int(self.quality["frames"])
        self.keys = self.quality["state_keys"]
        with h5py.File(self.path, "r") as handle:
            self.states = {key: handle[f"state/{key}s"][()] for key in self.keys}
            self.actions = {key: handle[f"action/{key}s"][()] for key in self.keys}
            for key, width in [("waist_joint_state", 2), ("lift_joint_state", 1)]:
                rows = handle[f"privileged/aux_action_{key}"][()]
                if rows.shape != (self.count, width):
                    raise ValueError("Recorded body command dimensions differ")
                self.actions[key] = rows
            self.names = json.loads(handle["additional_info/full_joint_names"][()].decode())
            self.full_states = handle["privileged/full_joint_states"][()]
        with np.load(self.source / "trace.npz") as trace:
            self.phases = trace["phase"].copy()
        groups = [*self.states.values(), *self.actions.values(), self.full_states]
        if any(len(rows) != self.count or not np.isfinite(rows).all() for rows in groups):
            raise ValueError("Recorded command or state frame counts differ")
        if len(self.phases) != self.count:
            raise ValueError("Recorded phase count differs")
        self.split = int(np.flatnonzero(np.char.startswith(self.phases, "second_"))[0])
        self.signs = tuple(json.loads((self.source / "summary.json").read_text())["metrics"]["fold_target_signs"])
        self.steps = 0
        self.deviation = dict.fromkeys([*self.keys, "waist_joint_state", "lift_joint_state"], 0.0)
        self.command_error = 0.0
        self.controllers = (self.first_fold, self.second_fold)

    def commands(self, env, start, stop):
        for index in range(start, stop):
            phase = str(self.phases[index])
            env.fold_phase = phase
            env.fold_target_signs = self.signs
            env.contact_grasp.allow_capture = phase not in {
                "first_pre_pinch",
                "first_approach",
                "second_pre_pinch",
                "second_approach",
                "second_approach_settle",
            } and not phase.startswith(("second_corner_body", "second_hover"))
            if phase == "second_close":
                env.require_two_layers = True
            yield canonical_commands({key: rows[index] for key, rows in self.actions.items()}, self.action_dtype)

    def first_fold(self, env, demo):
        env.require_two_layers = False
        yield from self.commands(env, 0, self.split)

    def second_fold(self, env, demo):
        yield from self.commands(env, self.split, self.count)

    def before(self, env, action, obs):
        for key in self.keys:
            actual = np.asarray(obs["state"][key]).reshape(-1)
            self.deviation[key] = max(self.deviation[key], float(np.abs(actual - self.states[key][self.steps]).max()))
        robot = env.grasp.hands[0]["key"]
        actual = robot.data.joint_pos[0].detach().cpu().numpy()
        columns = [robot.joint_names.index(name) for name in self.names]
        expected = dict(zip(self.names, self.full_states[self.steps]))
        measured = dict(zip(self.names, actual[columns]))
        yaw = abs(measured["torso_Joint"] - expected["torso_Joint"])
        pitch = abs(measured["Yaw_Joint"] - expected["Yaw_Joint"])
        lift = abs(sum(measured[key] - expected[key] for key in ["LZ_mt_Joint", "LZ_it_Joint"]))
        self.deviation["waist_joint_state"] = max(self.deviation["waist_joint_state"], float(max(yaw, pitch)))
        self.deviation["lift_joint_state"] = max(self.deviation["lift_joint_state"], float(lift))
        for key, rows in self.actions.items():
            self.command_error = max(
                self.command_error, float(np.abs(np.asarray(action[key]) - rows[self.steps]).max())
            )

    def after(self):
        self.steps += 1

    def save(self, destination, native_success, failure):
        with self.path.open("rb") as stream:
            source_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        passed = bool(
            native_success
            and failure is None
            and self.steps == self.count
            and self.command_error == 0
            and max(self.deviation.values()) <= 0.001
        )
        report = dict(
            passed=passed,
            source=str(self.source),
            source_hdf5_sha256=source_hash,
            expected_frames=self.count,
            replayed_frames=self.steps,
            native_task_success=native_success,
            replay_failure=failure,
            max_state_deviation=self.deviation,
            max_command_difference=self.command_error,
            state_tolerance=0.001,
            executed_action_dtype=self.action_dtype.name,
            expert_planning_used=False,
            replayed_body_commands=True,
            recorded_phase_context_used=True,
            grasp_model="fresh bilateral contact-qualified no-slip native attachments",
        )
        (Path(destination) / "recorded_action_replay.json").write_text(json.dumps(report, indent=2) + "\n")
        return report


def released_state(rest, frames, phases, held, fold_signs=(1, 1)):
    """Recompute the terminal pose and consecutive released validity from material states."""
    from scripts.objects.towel_twofold import measure

    if not len(frames):
        return {}, 0
    metrics, _ = measure(rest, frames[-1], fold_signs)
    valid_frames = 0
    for nodes, phase, grasped in zip(reversed(frames[-30:]), reversed(phases[-30:]), reversed(held[-30:])):
        if phase != "released" or any(grasped):
            break
        _, valid = measure(rest, nodes, fold_signs)
        if not valid:
            break
        valid_frames += 1
    return metrics, valid_frames
