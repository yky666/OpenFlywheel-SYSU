"""Second fold from both corners of the first-folded moving edge."""

import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from . import model
from .corner_fold_finish import release_open
from .corner_pickup import close as close_grippers
from .scene_runtime import body_lift
from .timing import controls, speed_scale

ROOT = Path(os.environ["AURORA_CLOTH_PLAN_DIR"])


def place_hold_steps(config):
    """Keep the existing dwell, with an optional minimum measured in simulation seconds."""
    seconds = float(config.get("minimum_place_hold_seconds", 0.0))
    if not np.isfinite(seconds) or not 0 <= seconds <= 5:
        raise ValueError("Placement hold must be finite and between0 and5 seconds")
    return max(60, int(np.ceil(seconds * 30 * speed_scale())))


def actions(env, demo):
    import datetime
    import hashlib

    from . import scan_workspace as kin
    from .gripper_envelope import GripperEnvelope

    evidence = {
        str(Path(__file__).with_name(name)): hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ["second_fold_corners.py", "second_corner_patch_plan.py", "stack_grasp.py"]
    }
    (env.run_dest / "second_expert_imported_sources.json").write_text(
        json.dumps(dict(imported_utc=datetime.datetime.now(datetime.UTC).isoformat(), hashes=evidence), indent=2)
    )
    robot = demo.Robot(env)
    arms = sorted(robot.arms, key=lambda a: a.arm_key)
    left, right = arms
    data = left.key.data
    from .corner_motion import body_frames, corner_arc_frames
    from .corner_robot_guard import RobotCollisionGuard
    from .scene_runtime import profile

    config = profile().get("second_corner", {})
    target_pitch = float(config.get("body_pitch_rad", 0.55))
    yaw_amplitude = float(config.get("torso_yaw_amplitude_rad", 0.3))
    yaw_bias = float(config.get("torso_yaw_bias_rad", 0.0))
    target_yaw = yaw_bias - yaw_amplitude
    moving_edge = int(config.get("moving_edge", 1))
    tool_pitch = float(config.get("tool_pitch_deg", 70))
    env.fold_target_signs = (-moving_edge, 1)
    body = {"waist_joint_state": [target_yaw, target_pitch], "lift_joint_state": [body_lift()]}
    kin.DEFAULT.update({n: float(data.joint_pos[0, j]) for j, n in enumerate(left.key.joint_names)})
    for a in arms:
        side = "left" if a is left else "right"
        for n, c in zip(kin.arm_names(side), a.cols):
            kin.joints[n]["limit"] = demo.as_np(data.soft_joint_pos_limits[0, c]).tolist()
    current_values = {name: float(data.joint_pos[0, index]) for index, name in enumerate(left.key.joint_names)}
    guard = RobotCollisionGuard(kin, ROOT, profile())
    body_path = body_frames(kin, current_values, target_pitch, target_yaw=target_yaw)
    body_check = guard.validate(body_path)
    (env.run_dest / "second_corner_body_guard.json").write_text(json.dumps(body_check, indent=2))
    if not body_check["passed"]:
        raise RuntimeError("Corner body transition collision " + json.dumps(body_check))
    env.fold_phase = "second_corner_body"
    for values in body_path:
        yield (
            {a.arm_key: np.array([values[n] for n in kin.arm_names(side)]) for a, side in zip(arms, ["left", "right"])}
            | {a.grip_key: [1.0] for a in arms}
            | {"waist_joint_state": [values["torso_Joint"], values["Yaw_Joint"]], "lift_joint_state": [body_lift()]}
        )
    kin.DEFAULT.update({n: float(data.joint_pos[0, j]) for j, n in enumerate(left.key.joint_names)})
    planned_body = dict(
        Yaw_Joint=target_pitch,
        torso_Joint=target_yaw,
        LZ_mt_Joint=body_lift() / 2,
        LZ_it_Joint=body_lift() / 2,
    )
    kin.DEFAULT.update(planned_body)
    rotations = {
        left: Rotation.from_euler("y", float(config.get("left_tool_pitch_deg", tool_pitch)), degrees=True)
        * Rotation.from_euler("x", 90, degrees=True),
        right: Rotation.from_euler("z", float(config.get("right_tool_yaw_deg", 180)), degrees=True)
        * Rotation.from_euler("y", tool_pitch, degrees=True),
    }
    fk = kin.fk()
    calibration = {}
    for a in arms:
        side = "left" if a is left else "right"
        T = fk[model.mount(side)]
        error = float(np.linalg.norm(T[:3, 3] + T[:3, :3] @ [model.tcp(), 0, 0] - a.grasp_point()))
        calibration[side] = error
        if error > 0.002:
            raise RuntimeError(f"FK/live mismatch {side}: {error}m")
    record, _, _ = demo.towel_layout(robot)
    mesh = np.load(Path(record["usd_path"]).parent / "mesh.npz")
    rest, faces = mesh["points"], mesh["faces"]
    now = env.grasp.nodes(0).cpu().numpy()
    table = demo.table_top(env)
    origin_x = float(np.median(now[:, 0] - rest[:, 0]))
    corner_x = moving_edge * float(config.get("material_corner_x_m", 0.1375))
    near = np.array([origin_x + corner_x, now[:, 1].min() + 0.020])
    far_corner_x = moving_edge * float(config.get("far_material_corner_x_m", abs(corner_x)))
    far = np.array([origin_x + far_corner_x, now[:, 1].max() - float(config.get("far_edge_inset_m", 0.010))])
    from .second_corner_patch_plan import select_pair

    envelopes = {
        a: GripperEnvelope(
            kin,
            "left" if a is left else "right",
            rotations[a],
            ROOT,
            table,
            clearance=0.0005 if a is left else float(config.get("right_table_clearance_m", 0.001)),
        )
        for a in arms
    }
    offsets = {a: rotations[a].apply([demo.FINGER_TIPS, 0, 0]) for a in arms}
    required_span = (
        0.0035 - offsets[left][1] + offsets[right][1] - min(envelopes[right].y_min) + max(envelopes[left].y_max)
    )
    required_span = float(config.get("minimum_patch_span_m", required_span))
    if not np.isfinite(required_span) or required_span <= 0:
        raise ValueError("Corner patch separation must be finite and positive")
    left_point, right_point, left_report, right_report, patch_attempts = select_pair(
        rest, now, faces, near, far, required_span, corner_x, far_corner_x
    )
    points = {left: left_point, right: right_point}
    reports = {left.arm_key: left_report, right.arm_key: right_report}

    def pickup_for(points, reports):
        pickup = {}
        height_reports = {}
        for a in arms:
            nominal = points[a] - rotations[a].apply([demo.FINGER_TIPS, 0, 0])
            nominal[2], height_reports[a.arm_key] = envelopes[a].pinch_height(
                np.asarray(reports[a.arm_key]["observed_points"]), nominal[2]
            )
            if a is left and height_reports[a.arm_key]["static_both_layer_face_coverage"]:
                lower = height_reports[a.arm_key]["lower_bound_z"]
                upper = height_reports[a.arm_key]["upper_bound_z"]
                nominal[2] = lower + min(0.0005, (upper - lower) * 0.25)
                height_reports[a.arm_key].update(
                    selected_grasp_z=float(nominal[2]),
                    height_strategy="lower feasible inward-pad region; CAD table floor unchanged",
                )
            pickup[a] = nominal
        return pickup, height_reports

    pickup, height_reports = pickup_for(points, reports)
    guaranteed_gap = pickup[right][1] + min(envelopes[right].y_min) - pickup[left][1] - max(envelopes[left].y_max)
    # The Y projection can overlap for diagonal tools. Every delivered opening
    # and arm command still requires the complete three-dimensional CAD sweep.
    plan = dict(
        required_patch_span_m=float(required_span),
        patch_search_attempts=patch_attempts,
        fk_calibration_m=calibration,
        commanded_body_joints=planned_body,
        grasp_patches=reports,
        pickup_heights=height_reports,
        full_stroke_gripper_Y_clearance_m=float(guaranteed_gap),
        stages=[],
    )

    def save():
        (env.run_dest / "second_corner_plan.json").write_text(json.dumps(plan, indent=2))

    def solve(a, point, seed, continuity=0.0):
        side = "left" if a is left else "right"
        # IK and full command-CAD validation must use the same commanded waist
        # and column state. The measured waist can lag enough to hit the table.
        kin.DEFAULT.update(planned_body)
        q, error, angle = kin.solve(side, point, rotations[a], seed, continuity_weight=continuity)
        if error > 0.003 or angle > 0.04:
            raise RuntimeError(f"second gravity IK unreachable {side}: {error}m {angle}rad")
        return q

    last_commanded = None

    def validate_commands(commands, phase):
        nonlocal last_commanded
        values = {n: float(data.joint_pos[0, j]) for j, n in enumerate(left.key.joint_names)}
        states = []
        for command in commands:
            state = dict(values)
            state["Yaw_Joint"] = command.get("waist_joint_state", body["waist_joint_state"])[1]
            state["torso_Joint"] = command.get("waist_joint_state", body["waist_joint_state"])[0]
            for a, side in zip(arms, ["left", "right"]):
                state.update(dict(zip(kin.arm_names(side), map(float, command[a.arm_key]))))
                h = arms.index(a)
                opening = float(command[a.grip_key][0])
                if not env.grasp.held_nodes(0)[h] or opening > (env.contact_grasp.cap_open[h] or 0.0):
                    state.update(model.opening_joints(kin.joints, side, opening))
            states.append(state)
        result = guard.validate(states)
        plan.setdefault("path_guards", []).append(dict(phase=phase, **result))
        save()
        if not result["passed"]:
            raise RuntimeError(phase + " robot collision " + json.dumps(result))
        last_commanded = {a: np.asarray(commands[-1][a.arm_key]).copy() for a in arms}
        return commands

    def unchecked_joint_path(goals, steps, grip, phase):
        env.fold_phase = phase
        start = {a: a.q() for a in arms}
        steps = max(
            controls(steps),
            int(np.ceil(1.5 * max(np.max(abs(goals[a] - start[a])) for a in arms) * 30 / (0.7 * speed_scale()))),
        )
        for i in range(1, steps + 1):
            u = i / steps
            s = u * u * (3 - 2 * u)
            yield (
                {a.arm_key: start[a] + s * (goals[a] - start[a]) for a in arms}
                | {a.grip_key: [grip[a] if isinstance(grip, dict) else grip] for a in arms}
                | body
            )

    def joint_path(goals, steps, grip, phase):
        commands = list(unchecked_joint_path(goals, steps, grip, phase))
        yield from validate_commands(commands, phase)

    def hold(steps, grip, phase):
        goals = last_commanded if last_commanded is not None else {a: a.q() for a in arms}
        yield from joint_path(goals, steps, grip, phase)

    def check_pose(targets, phase):
        rows = {}
        for a in arms:
            error = float(np.linalg.norm(a.grasp_point() - targets[a]))
            angle = float((a.pose()[1] * rotations[a].inv()).magnitude())
            rows[a.arm_key] = dict(position_error_m=error, orientation_error_rad=angle)
            if error > 0.004 or angle > 0.025:
                plan["tracking_failure"] = dict(phase=phase, arms=rows)
                save()
                raise RuntimeError(f"{phase} measured pose not reached: {a.arm_key} {error}m {angle}rad")
        plan.setdefault("measured_pose_checks", {})[phase] = rows
        save()

    def unchecked_path(targets, steps, grip, phase, offsets=None, continuity=0.0):
        env.fold_phase = phase
        start = {a: a.grasp_point() + (rotations[a].apply(offsets[a]) if offsets else 0) for a in arms}
        seed = {a: a.q() for a in arms}
        plans = {a: [] for a in arms}
        count = max(1, controls(steps) // 3)
        for u in np.linspace(0, 1, count + 1)[1:]:
            s = u * u * (3 - 2 * u)
            for a in arms:
                point = start[a] + s * (targets[a] - start[a])
                grasp = point - rotations[a].apply(offsets[a]) if offsets else point
                seed[a] = solve(a, grasp, seed[a], continuity=continuity)
                plans[a].append(seed[a])
        plan["stages"].append(
            dict(
                phase=phase,
                targets={a.arm_key: np.asarray(targets[a]).tolist() for a in arms},
                joints={a.arm_key: np.asarray(plans[a]).tolist() for a in arms},
            )
        )
        save()
        previous = {a: a.q() for a in arms}
        for k in range(count):
            substeps = max(
                3, int(np.ceil(max(np.max(abs(plans[a][k] - previous[a])) for a in arms) * 30 / (0.7 * speed_scale())))
            )
            for u in np.linspace(0, 1, substeps + 1)[1:]:
                yield (
                    {a.arm_key: previous[a] + u * (plans[a][k] - previous[a]) for a in arms}
                    | {a.grip_key: [grip[a] if isinstance(grip, dict) else grip] for a in arms}
                    | body
                )
            previous = {a: plans[a][k] for a in arms}

    def path(targets, steps, grip, phase, offsets=None, continuity=0.0):
        commands = list(unchecked_path(targets, steps, grip, phase, offsets, continuity))
        yield from validate_commands(commands, phase)

    stagger_height = float(config.get("pickup_stagger_height_m", 0.0))
    if not np.isfinite(stagger_height) or stagger_height < 0:
        raise ValueError("Pickup stagger height must be finite and nonnegative")
    hover_opening = float(config.get("hover_opening", 1.0))
    if not np.isfinite(hover_opening) or not 0.18 <= hover_opening <= 1.0:
        raise ValueError("Hover opening exceeds the bounded approach range")
    if hover_opening < 1.0:
        env.contact_grasp.allow_capture = False
        yield from hold(60, hover_opening, "second_hover_pre_pinch")
    hover_points = {a: pickup[a] + [0, 0, 0.06] for a in arms}
    if stagger_height:
        wait_height = float(config.get("right_wait_height_m", 0.20))
        if not np.isfinite(wait_height) or wait_height <= 0:
            raise ValueError("Right waiting height must be finite and positive")
        hover_points[left] = pickup[left].copy()
        hover_points[right] = pickup[right] + [0, 0, wait_height]
    hover = {}
    approach_joints = {}
    for a in arms:
        side = "left" if a is left else "right"
        yaw, roll = (0, 90) if a is left else (180, 0)
        rng = np.random.default_rng(12)
        seeds = [np.asarray(config["ik_seeds"][side])] + [a.q()] + [a.q() + rng.normal(0, 0.8, 7) for _ in range(40)]
        trials = []
        for candidate in seeds:
            q, pe, re = kin.solve(
                side,
                approach_point := np.r_[pickup[a][:2], max(pickup[a][2], envelopes[a].floor(0.18))],
                rotations[a],
                candidate,
            )
            if pe > 0.001 or re > 0.01:
                continue
            pose_values = {name: float(data.joint_pos[0, j]) for j, name in enumerate(left.key.joint_names)}
            pose_values.update(planned_body)
            pose_values.update(dict(zip(kin.arm_names(side), q)))
            other = "right" if side == "left" else "left"
            geometry = guard.check(pose_values, ignore_arm=other)
            if not geometry["passed"]:
                continue
            errors = []
            ascent = [q.copy()]
            for z in np.linspace(approach_point[2], hover_points[a][2], 21)[1:]:
                q, pe, re = kin.solve(side, np.r_[pickup[a][:2], z], rotations[a], q)
                pose_values.update(dict(zip(kin.arm_names(side), q)))
                geometry = guard.check(pose_values, ignore_arm=other)
                errors.append([pe, re])
                if not geometry["passed"]:
                    break
                ascent.append(q.copy())
            if (
                len(errors) == 20
                and geometry["passed"]
                and np.max(errors, axis=0)[0] < 0.001
                and np.max(errors, axis=0)[1] < 0.01
            ):
                trials.append(q)
                approach_joints[a] = ascent
                break
        if not trials:
            raise RuntimeError(f"No table-to-hover IK branch for {side}")
        seed = trials[0]
        hover[a] = solve(a, hover_points[a], seed)
    from .second_corner_hover_route import plan as plan_hover_transition

    def side_of(arm):
        return "left" if arm is left else "right"

    current_values = {name: float(data.joint_pos[0, index]) for index, name in enumerate(left.key.joint_names)}
    initial = {side_of(arm): arm.q().copy() for arm in arms}
    goals = {side_of(arm): hover[arm] for arm in arms}
    plan["hover_initial_joints"] = {side: values.tolist() for side, values in initial.items()}
    plan["hover_target_joints"] = {side: values.tolist() for side, values in goals.items()}
    plan["hover_measured_joints"] = current_values
    save()
    stages, move_steps, route_reports = plan_hover_transition(kin, ROOT, current_values, initial, goals, table)
    plan["second_hover_route"] = route_reports
    save()
    for index, stage in enumerate(stages):
        yield from joint_path(
            {arm: stage[side_of(arm)] for arm in arms},
            route_reports[-1].get("stage_steps", [move_steps] * len(stages))[index],
            hover_opening,
            "second_hover_route_" + str(index),
        )
    descent = route_reports[-1].get("descent_targets")
    if descent:
        yield from path(
            {arm: np.asarray(descent[side_of(arm)]) for arm in arms}, 120, hover_opening, "second_hover_descend"
        )
    yield from hold(30, hover_opening, "second_hover_settle")
    check_pose(hover_points, "hover")
    pre_pinch = {left: float(os.environ.get("LEFT_PRE_PINCH", ".18")), right: 0.18}
    closed = 0.015
    plan["pre_pinch_openings"] = {a.arm_key: pre_pinch[a] for a in arms}
    plan["minimum_commanded_closure"] = closed
    save()
    env.contact_grasp.allow_capture = False
    yield from hold(60, pre_pinch, "second_pre_pinch")
    if config.get("refresh_pickup_at_hover", False):
        if stagger_height:
            raise ValueError("Hover pickup refresh requires both hands above the cloth")
        now = env.grasp.nodes(0).cpu().numpy()
        origin_x = float(np.median(now[:, 0] - rest[:, 0]))
        near = np.array([origin_x + corner_x, now[:, 1].min() + 0.020])
        far = np.array([origin_x + far_corner_x, now[:, 1].max() - float(config.get("far_edge_inset_m", 0.010))])
        left_point, right_point, left_report, right_report, attempts = select_pair(
            rest, now, faces, near, far, required_span, corner_x, far_corner_x
        )
        points = {left: left_point, right: right_point}
        reports = {left.arm_key: left_report, right.arm_key: right_report}
        pickup, height_reports = pickup_for(points, reports)
        refreshed_paths = {}
        for arm in arms:
            seed = solve(arm, pickup[arm], approach_joints[arm][0])
            ascent = [seed.copy()]
            for height in np.linspace(pickup[arm][2], pickup[arm][2] + 0.06, 21)[1:]:
                seed = solve(arm, np.r_[pickup[arm][:2], height], seed)
                ascent.append(seed.copy())
            refreshed_paths[arm] = ascent
        approach_joints = refreshed_paths
        hover_points = {arm: pickup[arm] + [0, 0, 0.06] for arm in arms}
        plan["initial_grasp_patches"] = plan["grasp_patches"]
        plan.update(
            grasp_patches=reports,
            pickup_heights=height_reports,
            pickup_refresh_attempts=attempts,
            pickup_refreshed_at_hover=True,
            full_stroke_gripper_Y_clearance_m=float(
                pickup[right][1] + min(envelopes[right].y_min) - pickup[left][1] - max(envelopes[left].y_max)
            ),
        )
        save()
        yield from joint_path({arm: approach_joints[arm][-1] for arm in arms}, 60, pre_pinch, "second_pickup_refresh")
        yield from hold(15, pre_pinch, "second_pickup_refresh_settle")
        check_pose(hover_points, "pickup_refresh")
    approach = {a: pickup[a].copy() for a in arms}
    for a in arms:
        approach[a][2] = max(approach[a][2], envelopes[a].floor(pre_pinch[a]))
    if stagger_height:
        yield from hold(15, pre_pinch, "second_approach_settle")
        check_pose(hover_points, "left_approach")
    else:
        if config.get("reuse_verified_approach", False):
            plan["verified_approach_joint_paths"] = {
                a.arm_key: [row.tolist() for row in approach_joints[a]] for a in arms
            }
            save()
            for index in range(20, -1, -1):
                yield from joint_path(
                    {a: approach_joints[a][index] for a in arms},
                    60 if index == 20 else 3,
                    pre_pinch,
                    "second_approach",
                )
        else:
            yield from path(approach, 90, pre_pinch, "second_approach")
        yield from hold(15, pre_pinch, "second_approach_settle")
        check_pose(approach, "approach")
    env.require_two_layers = True
    env.contact_grasp.allow_capture = True
    if stagger_height:
        # Lift the acquired left corner before the right tool enters the stack.
        yield from close_grippers(env, arms, [left], pre_pinch, pickup, envelopes, solve, body, closed)
        if not env.grasp.held_nodes(0)[0]:
            raise RuntimeError("Left corner did not acquire two independent layers before lifting")
        gripping = {left: closed, right: pre_pinch[right]}
        lifted = {left: left.grasp_point() + [0, 0, stagger_height], right: right.grasp_point().copy()}
        yield from path(lifted, 45, gripping, "second_capture_lift")
        check_pose(lifted, "left_lift")
        from .stack_grasp import choose_stack_patch

        observed = env.grasp.nodes(0).cpu().numpy()
        prior_ids = reports[right.arm_key]["selected_ids"]
        points[right], reports[right.arm_key] = choose_stack_patch(
            rest,
            observed,
            faces,
            np.mean(observed[prior_ids, :2], axis=0),
            rest_x_target=far_corner_x,
            min_normal_z=0.6,
            min_layer_rest_y=0.010,
        )
        pickup[right] = points[right] - offsets[right]
        pickup[right][2], height_reports[right.arm_key] = envelopes[right].pinch_height(
            np.asarray(reports[right.arm_key]["observed_points"]), pickup[right][2]
        )
        height = height_reports[right.arm_key]
        if height["static_both_layer_face_coverage"]:
            pickup[right][2] = height["lower_bound_z"] + min(
                0.0005, (height["upper_bound_z"] - height["lower_bound_z"]) * 0.25
            )
            height["selected_grasp_z"] = float(pickup[right][2])
        pickup[right][2] = max(pickup[right][2], envelopes[right].floor(pre_pinch[right]))
        plan["right_patch_refreshed_after_left_lift"] = True
        save()
        outside = np.asarray(config.get("right_approach_offset_m", [0.04, 0, 0]), dtype=float)
        if outside.shape != (3,) or not np.isfinite(outside).all():
            raise ValueError("Right approach offset must be a finite XYZ vector")
        env.contact_grasp.allow_capture = False
        parked = right.grasp_point().copy()
        fixed_left = left.grasp_point().copy()
        for target, steps in [(parked + outside, 40), (pickup[right] + outside, 60), (pickup[right], 40)]:
            yield from path({left: fixed_left, right: target}, steps, gripping, "second_approach")
        yield from hold(15, gripping, "second_approach_settle")
        check_pose({left: fixed_left, right: pickup[right]}, "right_approach")
        env.contact_grasp.allow_capture = True
        yield from close_grippers(env, arms, [right], gripping, pickup, envelopes, solve, body, closed)
    else:
        yield from close_grippers(env, arms, arms, pre_pinch, pickup, envelopes, solve, body, closed)
    yield from path({a: a.grasp_point() + [0, 0, 0.006] for a in arms}, 45, closed, "second_capture_lift")
    if not all(env.grasp.held_nodes(0)):
        raise RuntimeError("Two independent cloth layers were not retained by both grippers")
    spread = float(config.get("post_capture_spread_m", 0.0))
    if not np.isfinite(spread) or spread < 0:
        raise ValueError("Post-capture corner spread must be finite and nonnegative")
    if spread:
        spread_targets = {a: a.grasp_point().copy() for a in arms}
        spread_targets[right][1] += spread
        yield from path(spread_targets, 45, closed, "second_capture_lift")
        check_pose(spread_targets, "capture_spread")
    recovery = float(config.get("terminal_spread_recovery_m", 0.0))
    if not np.isfinite(recovery) or not 0 <= recovery <= spread:
        raise ValueError("Terminal corner recovery must remain within the acquired spread")
    now = env.grasp.nodes(0).cpu().numpy()
    offsets = {}
    corners = {}
    material = {}
    for h, a in enumerate(arms):
        ids = np.asarray(env.grasp.held_nodes(0)[h])
        corners[a] = np.median(now[ids], axis=0)
        offsets[a] = rotations[a].inv().apply(corners[a] - a.grasp_point())
        material[a] = float(np.median(rest[ids, 0]))
        if moving_edge * material[a] < 0.12:
            raise RuntimeError("Acquired material is outside the moving corner region")
    plan["held_corner_material_x_m"] = {a.arm_key: material[a] for a in arms}
    plan["fold_target_signs"] = list(env.fold_target_signs)
    save()

    def side_of(a):
        return "left" if a is left else "right"

    values = {n: float(data.joint_pos[0, j]) for j, n in enumerate(left.key.joint_names)}
    frames, _ = corner_arc_frames(
        kin,
        values,
        {side_of(a): corners[a] for a in arms},
        {side_of(a): offsets[a] for a in arms},
        {side_of(a): abs(material[a]) for a in arms},
        np.array([origin_x, 0.0, table]),
        {side_of(a): rotations[a] for a in arms},
        {side_of(a): envelopes[a] for a in arms},
        {side_of(a): env.contact_grasp.cap_open[h] for h, a in enumerate(arms)},
        moving_edge,
        table,
        height=float(config.get("arc_height_m", 0.10)),
        yaw_amplitude=yaw_amplitude,
        yaw_bias=yaw_bias,
        placement_floor_m=float(config.get("minimum_node_height_m", 0.008)),
        waist_pitch_arc_delta_rad=float(config.get("waist_pitch_arc_delta_rad", 0.0)),
        terminal_clearance_m=float(config.get("terminal_clearance_m", 0.0)),
        preserve_start=config.get("preserve_arc_start", False),
        terminal_right_y_recovery_m=recovery,
    )

    def commands_for(states, grip):
        commands = []
        for state in states:
            command = {a.arm_key: np.array([state[n] for n in kin.arm_names(side_of(a))]) for a in arms}
            command.update({a.grip_key: [grip[a] if isinstance(grip, dict) else grip] for a in arms})
            command.update(waist_joint_state=[state["torso_Joint"], state["Yaw_Joint"]], lift_joint_state=[body_lift()])
            commands.append(command)
        return commands

    env.fold_phase = "second_corner_arc"
    yield from validate_commands(commands_for(frames, closed), "second_corner_arc")
    body["waist_joint_state"] = [frames[-1]["torso_Joint"], frames[-1]["Yaw_Joint"]]
    yield from hold(place_hold_steps(config), closed, "second_place")
    # Both closing axes lie in the tabletop plane at these tool orientations.
    # Detach both measured corner grasps before clearing the stack vertically.
    for a in arms:
        if envelopes[a].floor(1.0) > envelopes[a].floor(0.015) + 0.0002:
            raise RuntimeError("Full opening needs additional table clearance")
    planned_body.update(torso_Joint=frames[-1]["torso_Joint"], Yaw_Joint=frames[-1]["Yaw_Joint"])

    def release_callback():
        if not config.get("compensate_release_opening", False):
            return hold
        if model.asset_name() != "g1d":
            raise ValueError("Opening compensation requires the registered symmetric Dex1 jaws")
        release_origins = {a: a.grasp_point().copy() for a in arms}
        release_openings = {a: float(env.grasp._openness(hand)[0]) for a, hand in zip(arms, env.grasp.hands)}
        release_strokes = {
            a: abs(float(hand["scale"][1]) - float(hand["scale"][0])) for a, hand in zip(arms, env.grasp.hands)
        }

        def moving_hold(steps, grip, phase):
            goals = {}
            for a in arms:
                opening = grip[a] if isinstance(grip, dict) else grip
                displacement = release_strokes[a] * (opening - release_openings[a])
                # Keep the inner finger at the cloth edge as the outer finger opens.
                point = release_origins[a] - rotations[a].apply([0.0, displacement, 0.0])
                seed = last_commanded[a] if last_commanded is not None else a.q()
                goals[a] = solve(a, point, seed, continuity=0.001)
            yield from joint_path(goals, steps, grip, phase)

        return moving_hold

    release_grip = float(config.get("release_opening", 1.0))
    release_increment = config.get("release_opening_increment")
    partial_release = release_increment is not None or release_grip < 1.0
    release_grip = yield from release_open(
        env, release_callback(), "second_release", arms, target=release_grip, increment=release_increment
    )
    if any(env.grasp.held_nodes(0)):
        raise RuntimeError("Release opening did not detach both corner grasps")
    # Retain the achieved waist pose and clear the stack vertically. Reversing
    # the low arc with open fingers swept through and unfolded the placed cloth.
    surface_top = float(env.grasp.nodes(0)[:, 2].max())
    retreat = {a: a.grasp_point().copy() for a in arms}
    retreat_lift = float(config.get("minimum_retreat_lift_m", 0.0))
    if not np.isfinite(retreat_lift) or retreat_lift < 0:
        raise ValueError("Minimum retreat lift must be finite and nonnegative")
    for a in arms:
        retreat[a][2] = max(retreat[a][2] + retreat_lift, envelopes[a].clearance_height(surface_top))
    yield from path(
        retreat,
        120,
        release_grip,
        "second_retreat",
        continuity=0.001 if config.get("compensate_release_opening", False) else 0.0,
    )
    check_pose(retreat, "retreat")
    if partial_release:
        clear_spread = float(config.get("clear_open_spread_m", 0.0))
        if not np.isfinite(clear_spread) or clear_spread < 0:
            raise ValueError("Clear-opening hand separation must be finite and nonnegative")
        if clear_spread:
            clear_targets = {a: a.grasp_point().copy() for a in arms}
            clear_targets[left][1] -= clear_spread
            clear_targets[right][1] += clear_spread
            yield from path(clear_targets, 60, release_grip, "second_retreat")
            check_pose(clear_targets, "clear_open_separation")
        yield from release_open(env, release_callback(), "second_clear_open", arms)
    observation_seconds = float(config.get("released_observation_seconds", 0.0))
    if not np.isfinite(observation_seconds) or observation_seconds < 0:
        raise ValueError("Released observation duration must be finite and nonnegative")
    observation_steps = max(90, int(np.ceil(observation_seconds * 30 * speed_scale())))
    yield from hold(observation_steps, 1.0, "released")
