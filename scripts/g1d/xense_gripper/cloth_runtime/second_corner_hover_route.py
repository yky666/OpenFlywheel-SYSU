"""Check every command sample and route the crossing hand above the other gripper."""

import json

from scipy.spatial.transform import Rotation

from . import model
from .corner_motion import cartesian_frames, joint_frames, solve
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
    raise RuntimeError("No separated-height hover route " + json.dumps(reports))
