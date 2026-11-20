"""Fold the near corners, then retreat through previously reached arm poses."""

import json

import numpy as np

from .gripper_envelope import GripperEnvelope
from .scene_runtime import profile
from .startup_route_guard import validate


def release_open(env, hold, phase, arms, target=1.0, increment=None):
    """Open at fixed arm targets with a smooth, bounded jaw stroke."""
    starts = [float(env.grasp._openness(hand)[0]) for hand in env.grasp.hands]
    ends = [target] * len(arms)
    if increment is not None:
        if not np.isfinite(increment) or not 0 < increment <= 1:
            raise ValueError("Release increment must be finite and positive within the normalized stroke")
        ends = [min(1.0, start + increment) for start in starts]
        target = dict(zip(arms, ends))
    if not all(np.isfinite(end) and start <= end <= 1.0 for start, end in zip(starts, ends)):
        raise ValueError("Release target must open both measured jaws within their stroke")
    strokes = [abs(hand["scale"][1] - hand["scale"][0]) for hand in env.grasp.hands]
    # The quintic profile peaks at 1.875 times its average velocity.
    # 40 mm/s stays below the Dex1 native 64 mm/s jaw limit.
    duration = 1.875 * max(stroke * (end - start) for stroke, start, end in zip(strokes, starts, ends)) / 0.04
    count = max(2, int(np.ceil(duration * 30)))
    for index in range(1, count + 1):
        u = index / count
        blend = u**3 * (10 + u * (-15 + 6 * u))
        # Use a common progress parameter so both jaws reach the requested release opening.
        openings = {arm: start + (end - start) * blend for arm, start, end in zip(arms, starts, ends)}
        yield from hold(1, openings, phase)
    yield from wait_for_open(env, hold, phase, target)
    yield from hold(15, target, phase)
    return target


def wait_for_open(env, hold, phase, target=1.0):
    # Per-arm targets retain the same ordered hand mapping as release_open.
    expected = list(target.values()) if isinstance(target, dict) else [target] * len(env.grasp.hands)
    if len(expected) != len(env.grasp.hands):
        raise ValueError("Release targets must cover every measured hand")
    for _ in range(30):
        openings = [float(env.grasp._openness(hand)[0]) for hand in env.grasp.hands]
        if all(opening >= end - 0.02 for opening, end in zip(openings, expected)):
            return
        yield from hold(2, target, phase)
    raise RuntimeError("Actual grippers did not reach the release opening")


def actions(env, demo, arms, rotations, origin, table, rest, path, joints, closed, root, kin, safe_goals):
    now = env.grasp.nodes(0).cpu().numpy()
    starts, offsets, radii, envelopes = {}, {}, {}, {}
    retreat_waypoints = []
    for hand, arm in enumerate(arms):
        ids = np.asarray(env.grasp.held_nodes(0)[hand])
        starts[arm] = np.median(now[ids], axis=0)
        if float(np.median(rest[ids, 1])) > -0.10:
            raise RuntimeError("Corner grasp is away from the near edge")
        radii[arm] = float(abs(np.median(rest[ids, 1])))
        offsets[arm] = rotations[arm].inv().apply(starts[arm] - arm.grasp_point())
        side = "left" if arm.arm_key.startswith("left") else "right"
        envelopes[arm] = GripperEnvelope(kin, side, rotations[arm], root, table, clearance=0.0002)

    arc_height = float(profile().get("first_corner_arc_height_m", 0.10))
    if not np.isfinite(arc_height) or not 0 < arc_height <= 0.20:
        raise ValueError("First-fold arc height must be finite and within0–0.20m")
    terminal_clearance = float(profile().get("first_corner_terminal_clearance_m", 0.0))
    if not np.isfinite(terminal_clearance) or terminal_clearance < 0:
        raise ValueError("First-fold terminal clearance must be finite and nonnegative")
    arc_points = 60
    for index in range(1, arc_points + 1):
        theta = np.pi * index / arc_points
        progress = max(0.0, (index / arc_points - 0.75) / 0.25)
        tail_lift = terminal_clearance * progress**3 * (10 + progress * (-15 + 6 * progress))
        targets = {}
        for arm in arms:
            floor = envelopes[arm].floor(closed) + rotations[arm].apply(offsets[arm])[2]
            targets[arm] = np.array(
                [
                    starts[arm][0],
                    origin[1] - radii[arm] * np.cos(theta),
                    max(table + 0.002 + min(radii[arm], arc_height) * np.sin(theta), floor) + tail_lift,
                ]
            )
        yield from path(targets, 6, closed, "first_corner_arc", offsets)
        if index in [20, 30, 40]:
            retreat_waypoints.append({arm: arm.q().copy() for arm in arms})

    yield from joints({arm: arm.q() for arm in arms}, 60, closed, "first_place")
    for arm in arms:
        if envelopes[arm].floor(1.0) > envelopes[arm].floor(closed) + 0.0002:
            raise RuntimeError("Stationary full opening needs additional table clearance")
    yield from joints({arm: arm.q() for arm in arms}, 30, 1.0, "first_release")
    if any(env.grasp.held_nodes(0)):
        raise RuntimeError("Corner release did not free both hands")
    yield from path({arm: arm.grasp_point() + [0, 0, 0.025] for arm in arms}, 15, 1.0, "first_release_lift")

    data = arms[0].key.data
    values = {name: float(data.joint_pos[0, index]) for index, name in enumerate(arms[0].key.joint_names)}
    clearance_plane = float(env.grasp.nodes(0)[:, 2].max()) + 0.002
    reports = []
    for waypoint in retreat_waypoints:
        stages = [waypoint]
        overrides = [
            {
                name: float(value)
                for arm in arms
                for name, value in zip(kin.arm_names("left" if arm.arm_key.startswith("left") else "right"), stage[arm])
            }
            for stage in stages
        ]
        report = validate(kin, root, values, overrides, clearance_plane, steps=180)
        reports.append(report)
        if report["passed"]:
            (env.run_dest / "corner_retreat_audit.json").write_text(
                json.dumps({"clearance_plane_m": clearance_plane, "routes": reports}, indent=2)
            )
            for stage in stages:
                yield from joints(stage, 180, 1.0, "first_retreat")
            break
    else:
        raise RuntimeError("Recorded corner retreat poses have no collision-clear transition " + json.dumps(reports))

    yield from joints({arm: arm.q() for arm in arms}, 90, 1.0, "first_settle")
    np.savez_compressed(
        env.run_dest / "first_settled_checkpoint.npz",
        nodes=env.grasp.nodes(0).cpu().numpy(),
        velocities=env.grasp.view(0)[0].get_velocities().cpu().numpy(),
        joint_positions=data.joint_pos.cpu().numpy(),
        joint_names=np.asarray(arms[0].key.joint_names),
    )
