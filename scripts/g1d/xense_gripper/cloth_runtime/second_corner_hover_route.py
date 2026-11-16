"""Check every command sample and route the crossing hand above the other gripper."""

import json

import numpy as np
from scipy.spatial.transform import Rotation

from . import model
from .corner_motion import arm_targets, cartesian_frames, joint_frames, solve
from .corner_robot_guard import RobotCollisionGuard
from .startup_route_guard import ordered_stages


def plan(kinematics, root, values, initial, goals, table_height):
    from .scene_runtime import profile

    guard = RobotCollisionGuard(kinematics, root, profile())
    goal_values = dict(values)
    for side, q in goals.items():
        goal_values.update(dict(zip(kinematics.arm_names(side), q)))
    fk = kinematics.fk(goal_values)
    targets = {s: fk[model.mount(s)][:3, 3] + fk[model.mount(s)][:3, :3] @ [model.tcp(), 0, 0] for s in goals}
    rotations = {s: Rotation.from_matrix(fk[model.mount(s)][:3, :3]) for s in goals}
    reports = []
    for height in [0.04, 0.06, 0.08, 0.10, 0.0]:
        raised = {s: q.copy() for s, q in goals.items()}
        if height:
            try:
                raised["left"] = solve(
                    kinematics, "left", targets["left"] + [0, 0, height], rotations["left"], goals["left"]
                )
            except RuntimeError as error:
                reports.append(dict(height_m=height, passed=False, reason=str(error)))
                continue
        for order in (("right", "left"), ("left", "right")):
            stages, overrides = ordered_stages(initial, raised, kinematics.arm_names, order)
            current = dict(values)
            commands = []
            for desired in overrides:
                frames = joint_frames(kinematics, current, desired, 180)
                commands.extend(frames)
                current = frames[-1]
            result = guard.validate(commands, pair_buffer=0.005)
            result.update(staging_above_left_goal_m=height, order=list(order))
            if result["passed"] and height:
                try:
                    descent = cartesian_frames(kinematics, current, targets, rotations, 120)
                    check = guard.validate(descent, pair_buffer=0.005)
                    result["descent_guard"] = check
                    result["passed"] = check["passed"]
                except RuntimeError as error:
                    result.update(passed=False, reason=str(error))
            reports.append(result)
            if result["passed"]:
                result["descent_targets"] = {s: p.tolist() for s, p in targets.items()} if height else None
                return stages, 180, reports
    stages, detour_reports = detour(kinematics, guard, values, goals)
    reports.extend(detour_reports)
    if stages is not None:
        return stages, 180, reports
    raise RuntimeError("No separated-height hover route " + json.dumps(reports))


def detour(kinematics, guard, values, goals):
    """Propose a bounded joint waypoint, checking the actual cloth command path."""
    rng = np.random.default_rng(20261117)
    reports = []
    for order in (("right", "left"), ("left", "right")):
        current = dict(values)
        stages, commands = [], []
        for side in order:
            names = kinematics.arm_names(side)
            target = dict(zip(names, map(float, goals[side])))
            direct = joint_frames(kinematics, current, target, 180)
            if guard.validate(direct, pair_buffer=0.005)["passed"]:
                current = direct[-1]
                commands.extend(direct)
                stages.append(arm_targets(kinematics, current))
                continue
            start = np.array([current[name] for name in names])
            bounds = np.array([kinematics.joints[name]["limit"] for name in names]) + [0.055, -0.055]
            for index in range(384):
                fraction = rng.uniform(0.25, 0.85)
                spread = 0.25 if index < 200 else 0.6
                waypoint = np.clip(start + fraction * (goals[side] - start) + rng.normal(0, spread, 7), *bounds.T)
                intermediate = dict(current, **dict(zip(names, map(float, waypoint))))
                if not guard.check(intermediate, pair_buffer=0.005)["passed"]:
                    continue
                first = joint_frames(kinematics, current, {name: intermediate[name] for name in names}, 180)
                last = joint_frames(kinematics, intermediate, target, 180)
                # Coarse rejection is only a search heuristic. Every admitted
                # route is rechecked at every actual command sample below.
                if not guard.validate(first[::8] + first[-1:] + last[::8] + last[-1:], pair_buffer=0.005)["passed"]:
                    continue
                check = guard.validate(first + last, pair_buffer=0.005)
                if not check["passed"]:
                    continue
                stages.append(arm_targets(kinematics, intermediate))
                current = last[-1]
                stages.append(arm_targets(kinematics, current))
                commands.extend(first + last)
                reports.append(dict(kind="bounded_joint_waypoint", side=side, proposal=index, seed=20261117, **check))
                break
            else:
                reports.append(dict(kind="bounded_joint_waypoint", side=side, passed=False, order=list(order)))
                break
        else:
            check = guard.validate(commands, pair_buffer=0.005)
            reports.append(dict(order=list(order), descent_targets=None, **check))
            if check["passed"]:
                return stages, reports
    return None, reports
