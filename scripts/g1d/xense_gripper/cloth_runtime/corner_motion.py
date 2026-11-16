from .timing import controls

"""Shared, bounded motion planning for the two corner-fold operations."""
import numpy as np

SIDES = ("left", "right")


def arm_targets(kinematics, values):
    return {side: np.array([values[name] for name in kinematics.arm_names(side)]) for side in SIDES}


def solve(kinematics, side, point, rotation, seed, continuity=0.001):
    joints, position_error, rotation_error = kinematics.solve(
        side,
        np.asarray(point),
        rotation,
        seed,
        continuity_weight=continuity,
    )
    if position_error > 0.003 or rotation_error > 0.04:
        raise RuntimeError(f"Corner IK unreachable for {side}: {position_error:.6f}m, {rotation_error:.6f}rad")
    return joints


def joint_frames(kinematics, initial, targets, steps):
    steps = controls(steps)
    change = max(
        abs(targets[name] - initial[name]) for side in SIDES for name in kinematics.arm_names(side) if name in targets
    )
    count = max(steps, int(np.ceil(1.5 * change * 30 / 0.7)))
    frames = []
    for index in range(1, count + 1):
        u = index / count
        fraction = u * u * (3 - 2 * u)
        frames.append(
            dict(
                initial,
                **{name: initial[name] + fraction * (target - initial[name]) for name, target in targets.items()},
            )
        )
    return frames


def cartesian_frames(kinematics, initial, targets, rotations, steps):
    kinematics.DEFAULT.update(initial)
    poses = kinematics.fk(initial)
    starts = {
        side: poses[side + "_aurora_mount_link"][:3, 3]
        + poses[side + "_aurora_mount_link"][:3, :3] @ [0.146276923397, 0, 0]
        for side in SIDES
    }
    seeds = arm_targets(kinematics, initial)
    count = max(1, controls(steps) // 3)
    frames = []
    previous = dict(initial)
    for index in range(1, count + 1):
        u = index / count
        fraction = u * u * (3 - 2 * u)
        goals = {}
        for side in SIDES:
            point = starts[side] + fraction * (targets[side] - starts[side])
            seeds[side] = solve(kinematics, side, point, rotations[side], seeds[side])
            goals.update(dict(zip(kinematics.arm_names(side), seeds[side])))
        largest = max(abs(goals[name] - previous[name]) for name in goals)
        substeps = max(3, int(np.ceil(largest * 30 / 0.7)))
        for part in range(1, substeps + 1):
            frames.append(
                dict(
                    previous,
                    **{
                        name: previous[name] + part / substeps * (target - previous[name])
                        for name, target in goals.items()
                    },
                )
            )
        previous = frames[-1]
    return frames


def body_frames(kinematics, initial, target_pitch, steps=90, target_yaw=0.0):
    steps = controls(steps)
    frames = []
    start_pitch = initial["Yaw_Joint"]
    for index in range(1, steps + 1):
        u = index / steps
        fraction = u * u * (3 - 2 * u)
        frames.append(
            dict(
                initial,
                Yaw_Joint=start_pitch + fraction * (target_pitch - start_pitch),
                torso_Joint=initial.get("torso_Joint", 0.0) + fraction * (target_yaw - initial.get("torso_Joint", 0.0)),
            )
        )
    return frames


def corner_arc_point(start, center, radius, angle, axis, moving_sign, table, floor, height=0.10):
    point = np.asarray(start).copy()
    point[axis] = center[axis] + moving_sign * radius * np.cos(angle)
    point[2] = max(table + 0.002 + min(radius, height) * np.sin(angle), floor)
    return point


def corner_arc_frames(
    kinematics,
    initial,
    starts,
    offsets,
    radii,
    center,
    rotations,
    envelopes,
    openings,
    moving_sign,
    table,
    height=0.10,
    yaw_amplitude=0.0,
    yaw_bias=0.0,
    placement_floor_m=0.002,
    waist_pitch_arc_delta_rad=0.0,
):
    seeds = arm_targets(kinematics, initial)
    frames = []
    previous = dict(initial)
    checkpoints = {}
    for index in range(1, 121):
        angle = np.pi * index / 120
        yaw = yaw_bias - yaw_amplitude * np.cos(angle)
        kinematics.DEFAULT.update(previous)
        kinematics.DEFAULT["torso_Joint"] = yaw
        pitch = initial["Yaw_Joint"] + waist_pitch_arc_delta_rad * np.sin(angle)
        kinematics.DEFAULT["Yaw_Joint"] = pitch
        goals = {"torso_Joint": yaw, "Yaw_Joint": pitch}
        for side in SIDES:
            offset = rotations[side].apply(offsets[side])
            floor = max(envelopes[side].floor(openings[side]) + offset[2], table + placement_floor_m)
            point = corner_arc_point(starts[side], center, radii[side], angle, 0, moving_sign, table, floor, height)
            seeds[side] = solve(kinematics, side, point - offset, rotations[side], seeds[side])
            goals.update(dict(zip(kinematics.arm_names(side), seeds[side])))
        largest = max(abs(goals[name] - previous[name]) for name in goals)
        count = max(3, int(np.ceil(largest * 30 / 0.7)))
        for part in range(1, count + 1):
            frames.append(
                dict(
                    previous,
                    **{
                        name: previous[name] + part / count * (target - previous[name])
                        for name, target in goals.items()
                    },
                )
            )
        previous = frames[-1]
        if index in (40, 60, 80):
            checkpoints[index] = dict(previous)
    return frames, checkpoints
