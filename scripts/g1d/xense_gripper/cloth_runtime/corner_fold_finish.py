"""Fold the near corners, then retreat through previously reached arm poses."""

from functools import partial
import json

import numpy as np

from .gripper_envelope import GripperEnvelope
from .startup_route_guard import validate


def release_open(env, hold, phase, arms):
    """Open at fixed arm targets with a smooth, bounded jaw stroke."""
    starts = [float(env.grasp._openness(hand)[0]) for hand in env.grasp.hands]
    strokes = [abs(hand["scale"][1] - hand["scale"][0]) for hand in env.grasp.hands]
    # The quintic profile peaks at 1.875 times its average velocity.
    # 40 mm/s stays below the Dex1 native 64 mm/s jaw limit.
    duration = 1.875 * max(strokes) * (1 - min(starts)) / 0.04
    count = max(2, int(np.ceil(duration * 30)))
    for index in range(1, count + 1):
        u = index / count
        blend = u**3 * (10 + u * (-15 + 6 * u))
        # Use a common progress parameter so both jaws finish before withdrawal.
        openings = {arm: start + (1 - start) * blend for arm, start in zip(arms, starts)}
        yield from hold(1, openings, phase)
    yield from wait_for_open(env, hold, phase)
    yield from hold(15, 1.0, phase)


def wait_for_open(env, hold, phase):
    for _ in range(30):
        openings = [float(env.grasp._openness(hand)[0]) for hand in env.grasp.hands]
        if min(openings) >= 0.98:
            return
        yield from hold(2, 1.0, phase)
    raise RuntimeError("Actual grippers did not fully open before retreat")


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

    arc_points = 60
    for index in range(1, arc_points + 1):
        theta = np.pi * index / arc_points
        targets = {}
        for arm in arms:
            floor = envelopes[arm].floor(closed) + rotations[arm].apply(offsets[arm])[2]
            targets[arm] = np.array(
                [
                    starts[arm][0],
                    origin[1] - radii[arm] * np.cos(theta),
                    max(table + 0.002 + min(radii[arm], 0.10) * np.sin(theta), floor),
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
    yield from wait_for_open(env, partial(joints, {arm: arm.q() for arm in arms}), "first_release")
    if any(env.grasp.held_nodes(0)):
        raise RuntimeError("Corner release did not free both hands")
    surface_top = float(env.grasp.nodes(0)[:, 2].max())
    retreat = {arm: arm.grasp_point().copy() for arm in arms}
    for arm in arms:
        retreat[arm][2] = max(retreat[arm][2], envelopes[arm].clearance_height(surface_top))
    yield from path(retreat, 15, 1.0, "first_release_lift")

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
