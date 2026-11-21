import os

from .timing import controls

"""Experimental gravity-assisted transverse fold; no authored cloth positions."""
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from .scene_runtime import body_lift, body_pitch, profile

ROOT = Path(os.environ["AURORA_CLOTH_PLAN_DIR"])


def actions(env, demo):
    robot = demo.Robot(env)
    arms = sorted(robot.arms, key=lambda a: a.arm_key)
    body = {"waist_joint_state": [0.0, body_pitch()], "lift_joint_state": [body_lift()]}
    env.fold_phase = "first_body"
    body_hold = {a: a.q() for a in arms}
    data0 = arms[0].key.data
    initial_lift = sum(
        float(data0.joint_pos[0, arms[0].key.joint_names.index(n)]) for n in ["LZ_mt_Joint", "LZ_it_Joint"]
    )
    body_steps = max(controls(90), int(np.ceil(1.5 * abs(body_lift() - initial_lift) * 30 / 0.0765)))
    for i in range(1, body_steps + 1):
        u = i / body_steps
        s = u * u * (3 - 2 * u)
        yield (
            {a.arm_key: body_hold[a] for a in arms}
            | {a.grip_key: [1.0] for a in arms}
            | {
                "waist_joint_state": [0.0, body_pitch() * s],
                "lift_joint_state": [initial_lift + (body_lift() - initial_lift) * s],
            }
        )
    from . import scan_workspace as kin

    data = arms[0].key.data
    kin.DEFAULT.update({n: float(data.joint_pos[0, j]) for j, n in enumerate(arms[0].key.joint_names)})
    for a in arms:
        for n, c in zip(kin.arm_names("left" if a.arm_key.startswith("left") else "right"), a.cols):
            kin.joints[n]["limit"] = demo.as_np(data.soft_joint_pos_limits[0, c]).tolist()
    tool_pitch = float(profile().get("first_tool_pitch_deg", 80))
    if not np.isfinite(tool_pitch) or not 45 <= tool_pitch <= 90:
        raise ValueError("First-fold tool pitch must be within the bounded forehand range")
    rotations = {
        a: Rotation.from_euler("z", 0 if a.arm_key.startswith("left") else 180, degrees=True)
        * Rotation.from_euler("y", tool_pitch, degrees=True)
        for a in arms
    }
    workspace = json.loads((ROOT / "midline_workspace.json").read_text())
    table = demo.table_top(env)
    record, pos, _ = demo.towel_layout(robot)
    rest = np.load(Path(record["usd_path"]).parent / "mesh.npz")["points"]
    now = env.grasp.nodes(0).cpu().numpy()
    origin = np.median(now[:, :2] - rest[:, :2], axis=0)
    trace = []

    def solve(a, point, seed, continuous=False):
        side = "left" if a.arm_key.startswith("left") else "right"
        q, error, angle = kin.solve(side, point, rotations[a], seed, continuity_weight=0.001 if continuous else 0.0)
        if not continuous and (error > 0.003 or angle > 0.04):
            # Old seed banks belong to a different TCP. Search only the initial
            # endpoint; swept startup routing still certifies the chosen branch.
            for alternate in (a.q(), np.array([0, 0, 0, -1, 0, 0, 0], float)):
                candidate = kin.solve(side, point, rotations[a], alternate)
                if candidate[1] <= 0.003 and candidate[2] <= 0.04:
                    q, error, angle = candidate
                    break
        if error > 0.003 or angle > 0.04:
            raise RuntimeError(f"midline IK unreachable {side}: {error}m {angle}rad")
        return q

    def joints(goals, steps, grip, phase):
        steps = controls(steps)
        env.fold_phase = phase
        start = {a: a.q() for a in arms}
        for i in range(1, steps + 1):
            u = i / steps
            s = u * u * (3 - 2 * u)
            yield (
                {a.arm_key: start[a] + s * (goals[a] - start[a]) for a in arms}
                | {a.grip_key: [grip(u) if callable(grip) else grip] for a in arms}
                | body
            )

    goals = {}
    for a in arms:
        side = "left" if a.arm_key.startswith("left") else "right"
        yaw = 0 if side == "left" else 180
        seed = next(d["joints"][0] for d in workspace if d["side"] == side and d["pitch"] == 0.3 and d["yaw"] == yaw)
        seed = np.asarray(profile().get("first_start_ik_seeds", {}).get(side, seed), float)
        if seed.shape != (7,) or not np.isfinite(seed).all():
            raise ValueError("Finite seven-joint first-fold startup seed required")
        goals[a] = solve(a, [origin[0] + (-0.14 if side == "left" else 0.14), origin[1] - 0.14, table + 0.085], seed)
    from .startup_route_guard import choose

    def side_of(a):
        return "left" if a.arm_key.startswith("left") else "right"

    initial = {side_of(a): a.q().copy() for a in arms}
    target = {side_of(a): goals[a] for a in arms}
    measured = {n: float(data.joint_pos[0, j]) for j, n in enumerate(arms[0].key.joint_names)}
    stages, route_reports = choose(kin, ROOT, measured, initial, target, kin.arm_names, table)
    (env.run_dest / "startup_route_audit.json").write_text(json.dumps(route_reports, indent=2))
    minimum = table + route_reports[-1]["minimum_table_clearance_m"]
    for number, stage in enumerate(stages):
        yield from joints({a: stage[side_of(a)] for a in arms}, 120, 1.0, "first_hover_staggered_" + str(number))
    pre_pinch = 0.10
    closed = 0.015
    env.contact_grasp.allow_capture = False
    yield from joints({a: a.q() for a in arms}, 60, pre_pinch, "first_pre_pinch")

    def path(targets, steps, grip, phase, node_offsets=None):
        env.fold_phase = phase
        start = {a: a.grasp_point() + (rotations[a].apply(node_offsets[a]) if node_offsets else 0) for a in arms}
        seed = {a: a.q() for a in arms}
        plans = {a: [] for a in arms}
        count = max(1, controls(steps) // 3)
        for u in np.linspace(0, 1, count + 1)[1:]:
            s = u * u * (3 - 2 * u)
            for a in arms:
                point = start[a] + s * (targets[a] - start[a])
                grasp = point - rotations[a].apply(node_offsets[a]) if node_offsets else point
                seed[a] = solve(a, grasp, seed[a], continuous=True)
                plans[a].append(seed[a])
        trace.append(
            dict(
                phase=phase,
                targets={a.arm_key: np.asarray(targets[a]).tolist() for a in arms},
                joints={a.arm_key: np.asarray(plans[a]).tolist() for a in arms},
            )
        )
        (env.run_dest / "first_midline_plan.json").write_text(
            json.dumps(dict(initial_min_gripper_height_m=float(minimum - table), phases=trace), indent=2)
        )
        previous = {a: a.q() for a in arms}
        for k in range(count):
            for u in [1 / 3, 2 / 3, 1.0]:
                yield (
                    {a.arm_key: previous[a] + u * (plans[a][k] - previous[a]) for a in arms}
                    | {a.grip_key: [grip] for a in arms}
                    | body
                )
            previous = {a: plans[a][k] for a in arms}

    from .gripper_envelope import GripperEnvelope

    envelopes = {
        a: GripperEnvelope(
            kin, "left" if a.arm_key.startswith("left") else "right", rotations[a], ROOT, table, clearance=0.0002
        )
        for a in arms
    }
    targets = {a: a.grasp_point() + [0, 0, -0.1] for a in arms}
    for a in arms:
        targets[a][2] = max(targets[a][2], envelopes[a].floor(pre_pinch))
    yield from path(targets, 60, pre_pinch, "first_approach")
    env.contact_grasp.allow_capture = True
    yield from joints(
        {a: a.q() for a in arms}, 60, lambda u: max(closed, pre_pinch * (1 - min(u / 0.75, 1.0))), "first_close"
    )
    yield from path({a: a.grasp_point() + [0, 0, 0.01] for a in arms}, 30, closed, "first_capture_lift")
    if not all(env.grasp.held_nodes(0)):
        raise RuntimeError("midline actual two-pad acquisition failed")
    from .corner_fold_finish import actions as finish_corners

    yield from finish_corners(env, demo, arms, rotations, origin, table, rest, path, joints, closed, ROOT, kin, goals)
    return
