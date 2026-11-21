"""Reuse whole-robot CAD checks for staggered open-gripper startup paths."""

import numpy as np

from .corner_robot_guard import RobotCollisionGuard
from .scene_runtime import profile


def validate(kin, root, values, stages, table, steps=120):
    guard = RobotCollisionGuard(kin, root, profile())
    minimum, frames = np.inf, 0
    for target in stages:
        states = []
        for u in np.linspace(0, 1, steps + 1):
            fraction = u * u * (3 - 2 * u)
            states.append(
                dict(
                    values, **{name: values[name] + fraction * (value - values[name]) for name, value in target.items()}
                )
            )
        result = guard.validate(states, table_clearance=0.005)
        if not result["passed"]:
            return result
        minimum = min(minimum, result["minimum_table_clearance_m"])
        frames += len(states)
        values = dict(values, **target)
    return dict(passed=True, sampled_frames=frames, minimum_table_clearance_m=float(minimum), pair_buffer_m=0.001)


def ordered_stages(initial, goals, names, order):
    current = {side: np.array(joints, copy=True) for side, joints in initial.items()}
    stages, overrides = [], []
    for side in order:
        current[side] = np.array(goals[side], copy=True)
        stages.append({name: joints.copy() for name, joints in current.items()})
        overrides.append(
            {name: float(value) for arm, joints in current.items() for name, value in zip(names(arm), joints)}
        )
    return stages, overrides


def choose(kin, root, values, initial, goals, names, table, steps=120):
    from . import model

    reports = []
    for order in (("left", "right"), ("right", "left")):
        stages, overrides = ordered_stages(initial, goals, names, order)
        report = validate(kin, root, values, overrides, table, steps)
        report["order"] = list(order)
        reports.append(report)
        if report["passed"]:
            return stages, reports
    if model.asset_name() in {"g1d", "g1d_aurora_lite_ws"}:
        # Direct chords can sweep fingers or flange cameras through the torso/head.
        # Try outward shoulder postures, certifying every leg at full density.
        for roll in (0.45, 0.8, 1.1):
            detour = {side: np.array(joints, copy=True) for side, joints in initial.items()}
            for side, joints in detour.items():
                joints[0] = 0.0
                joints[1] = roll if side == "left" else -roll
                joints[3] = -0.8
            first = {name: float(v) for side, q in detour.items() for name, v in zip(names(side), q)}
            report = validate(kin, root, values, [first], table, steps)
            report["detour_shoulder_roll_rad"] = roll
            reports.append(report)
            if not report["passed"]:
                continue
            for order in (("left", "right"), ("right", "left")):
                stages, overrides = ordered_stages(detour, goals, names, order)
                report = validate(kin, root, dict(values, **first), overrides, table, steps)
                report.update(order=list(order), detour_shoulder_roll_rad=roll)
                reports.append(report)
                if report["passed"]:
                    return [detour, *stages], reports
    raise RuntimeError("Registered-robot startup proposals were rejected " + str(reports))
