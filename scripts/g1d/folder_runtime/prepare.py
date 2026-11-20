"""Refit the source grasp and certify fresh entry/descent for each native reset."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.unscrew_runtime.robot import finger_prefixes, source_geometry
from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, certify_joint_path, plan_joint_entry
from scripts.g1d.unscrew_runtime.tabletop_planner import TabletopPlanner

from .alignment import joint_closing_axis, parallel_hand
from .world import capture


def alternate_entry_endpoint(
    planner, point, hand, joints, base, obstacles, tcp, allowed_pairs=(), *, active_side="right"
):
    """Search IK redundancy after the nominal endpoint fails full geometry."""
    measured = np.array([joints[name] for name in planner.names])
    neutral = measured.copy()
    neutral[4:] = 0.0
    rng = np.random.default_rng(20261117)
    seeds = [measured, neutral, *[measured + rng.normal(0, 0.8, len(measured)) for _ in range(12)]]
    for seed in seeds:
        goal, error = planner.chain.solve(
            seed,
            planner.br.inv().apply(point - planner.bp),
            planner.br.inv() * hand,
            planner.limits[:, 0],
            planner.limits[:, 1],
            pad=tcp,
            restarts=False,
        )
        position, rotation = planner.tcp(goal)
        if (
            error > 0.002
            or np.linalg.norm(position - point) > 0.002
            or (rotation * hand.inv()).magnitude() > np.deg2rad(2)
        ):
            continue
        candidate = dict(joints)
        candidate.update(zip(planner.names, goal))
        clear, _ = planner.geometry.clear(
            candidate, base, active_side, obstacles, allowed_pairs=allowed_pairs, carried=planner.carried
        )
        if clear:
            return goal
    return None


def plan_open_entry(planner, goal, profile):
    """Revalidate a shared joint guide against this reset before searching anew."""
    guides = profile.get("entry_joint_waypoints", []) if profile else []
    rejection = None
    if guides:
        try:
            plan = certify_joint_path(planner, [*guides, goal])
            plan["source_guide_revalidated"] = True
            return plan
        except JointEntryFailure as error:
            rejection = str(error)
    plan = plan_joint_entry(planner, goal, allow_rrt=True)
    if rejection is not None:
        plan["source_guide_rejection"] = rejection
    return plan


def prepare(env, out, *, goal_label="folder_home", top_edge_grasp=False):
    out = Path(out)
    world, reference = capture(env, labels=("folder", goal_label))
    robot = demo.Robot(env)
    arm = next(a for a in robot.arms if a.arm_key.startswith("right"))
    key = arm.key
    base = demo.as_np(key.data.body_link_pose_w[0, key.body_names.index("AGV_link")])
    joints = dict(zip(key.joint_names, demo.as_np(key.data.joint_pos[0])))
    limits = dict(zip(key.joint_names, demo.as_np(key.data.soft_joint_pos_limits[0]).reshape(-1, 2)))
    geometry = source_geometry(arm.robot)
    obstacles = [geometry.hull(c["name"], c["vertices"]) for c in world["colliders"]]
    prior = json.loads(Path(__file__).with_name("grasp_prior.json").read_text())
    pose = np.asarray(reference["objects"]["folder"])
    rotation = demo.from_wxyz(pose[3:])
    jaw_parent, jaw_axis_parent = joint_closing_axis(geometry.urdf)
    parent_pose = demo.as_np(key.data.body_link_pose_w[0, key.body_names.index(jaw_parent)])
    jaw_axis_hand = arm.pose()[1].inv().apply(demo.from_wxyz(parent_pose[3:]).apply(jaw_axis_parent))
    folder_normal = rotation.apply([0, 0, 1])
    nominal_hand = rotation * demo.from_wxyz(prior["hand_relative_wxyz"])
    nominal_grip = pose[:3] + rotation.apply(prior["tcp_local"])
    snapshot = dict(
        joint_names=key.joint_names,
        measured=demo.as_np(key.data.joint_pos[0]).tolist(),
        base_pose=base.tolist(),
        jaw_axis_hand=jaw_axis_hand.tolist(),
        native_limits={k: np.asarray(v).tolist() for k, v in limits.items()},
    )
    for name, value in [
        ("input_world.json", world),
        ("reference_preview.json", reference),
        ("reference_reset.json", snapshot),
    ]:
        (out / name).write_text(json.dumps(value, indent=2) + "\n")
    rack_motion = None
    if top_edge_grasp:
        from scripts.g1d.rack_native import motion_profile

        rack_motion = motion_profile()
        if rack_motion.get("entry_lift_m") is not None:
            height = rack_motion["entry_lift_m"]
            joints.update(LZ_mt_Joint=height / 2, LZ_it_Joint=height / 2)
    if rack_motion:
        nominal_grip = nominal_grip + rotation.apply([0, 0, rack_motion.get("grasp_vertical_offset_m", 0)])
    yaw_candidates = rack_motion["grasp_yaw_deg"] if rack_motion else (10, 0, -10, 15, -15, 30, -30, 45, -45, 90, -90)
    lateral_candidates = rack_motion["grasp_lateral_offsets_m"] if rack_motion else (-0.025, 0.0, -0.050, 0.025, 0.050)
    depth_candidates = (
        rack_motion.get("grasp_edge_insets_m", (-0.010, -0.015, -0.005, 0.0, 0.005))
        if rack_motion
        else (-0.010, -0.015, -0.005, 0.0, 0.005)
    )
    rows = []
    selected = None
    # Keep jaws parallel and first enter horizontally beyond the exposed edge.
    # At each
    # orientation, retain the source edge depth before deeper alternatives.
    # Each proposal keeps the same source model/physics and certifies its entire
    # open-finger approach/descent; native carry stability remains a separate gate.
    # A side-edge pinch reduces the gravity lever arm of the wide folder.
    # It changes only motor grasp proposals, never the object or its physics.
    edge_candidates = (
        [("front", flip) for flip in rack_motion.get("grasp_jaw_roll_flips_deg", [180, 0])]
        if top_edge_grasp
        else [("front", 180), ("front", 0), ("right_side", 180), ("right_side", 0)]
    )
    for edge_name, jaw_flip in edge_candidates:
        if edge_name == "right_side":
            turn = Rotation.from_euler("z", 90, degrees=True)
            edge_rotation = rotation * turn
            edge_hand = edge_rotation * demo.from_wxyz(prior["hand_relative_wxyz"])
            edge_grip = pose[:3] + rotation.apply([0.1125, 0.0, prior["tcp_local"][2]])
        else:
            edge_rotation, edge_hand, edge_grip = rotation, nominal_hand, nominal_grip
        edge_hand = edge_hand * Rotation.from_euler("x", jaw_flip, degrees=True)
        for yaw in yaw_candidates:
            for height in (0.0, 0.03, 0.06):
                for depth in depth_candidates:
                    # Keep the object clear of the waist without forcing the
                    # wrist to grasp only at the folder's width center.
                    for edge_x in lateral_candidates:
                        grip = edge_grip + edge_rotation.apply([edge_x, depth, 0])
                        hand = parallel_hand(edge_hand, jaw_axis_hand, folder_normal, yaw)
                        approach = grip if height == 0 else grip - hand.apply([0.065 + depth, 0, 0]) + [0, 0, height]
                        planner = TabletopPlanner(
                            geometry,
                            joints,
                            base,
                            "right",
                            obstacles,
                            tool_link=arm.robot.ee_link_name,
                            tcp_reach=float(arm.REACH[0]),
                            wrist_caps=None,
                            native_limits=limits,
                            velocity=0.45 if top_edge_grasp else 0.6,
                            acceleration=1.5 if top_edge_grasp else 2.0,
                        )
                        seed = np.asarray(
                            rack_motion.get("grasp_endpoint_seed", prior["endpoint_seed"])
                            if rack_motion
                            else prior["endpoint_seed"]
                        )
                        goal, error = planner.chain.solve(
                            seed,
                            planner.br.inv().apply(approach - planner.bp),
                            planner.br.inv() * hand,
                            planner.limits[:, 0],
                            planner.limits[:, 1],
                            pad=float(arm.REACH[0]),
                            restarts=True,
                        )
                        if arm.robot.asset_name == "g1d_aurora_lite_ws" and 0.002 < error < 0.004:
                            goal, error = planner.chain.solve(
                                goal,
                                planner.br.inv().apply(approach - planner.bp),
                                planner.br.inv() * hand,
                                planner.limits[:, 0],
                                planner.limits[:, 1],
                                pad=float(arm.REACH[0]),
                                restarts=False,
                            )
                        pp, rr = planner.tcp(goal)
                        row = dict(
                            grasp_edge=edge_name,
                            jaw_roll_flip_deg=jaw_flip,
                            pitch_deg=0,
                            in_plane_yaw_deg=yaw,
                            edge_inset_m=depth,
                            lateral_edge_offset_m=edge_x,
                            height_m=height,
                            approach=approach.tolist(),
                            position_error_m=float(np.linalg.norm(pp - approach)),
                            orientation_error_deg=float(np.degrees((rr * hand.inv()).magnitude())),
                        )
                        try:
                            if error > 0.002 or row["position_error_m"] > 0.002 or row["orientation_error_deg"] > 2:
                                raise RuntimeError("approach_endpoint_unreachable")
                            descended = dict(joints)
                            descended.update(zip(planner.names, goal))
                            clear, why = geometry.clear(descended, base, "right", obstacles)
                            if not clear:
                                alternate = alternate_entry_endpoint(
                                    planner, approach, hand, joints, base, obstacles, float(arm.REACH[0])
                                )
                                if alternate is None:
                                    raise RuntimeError("parallel_open_entry_endpoint_rejected: " + str(why))
                                goal = alternate
                                descended.update(zip(planner.names, goal))
                                pp, rr = planner.tcp(goal)
                                row.update(
                                    endpoint_strategy="collision-checked IK redundancy search",
                                    position_error_m=float(np.linalg.norm(pp - approach)),
                                    orientation_error_deg=float(np.degrees((rr * hand.inv()).magnitude())),
                                )
                            descent_planner = TabletopPlanner(
                                geometry,
                                descended,
                                base,
                                "right",
                                obstacles,
                                tool_link=arm.robot.ee_link_name,
                                tcp_reach=float(arm.REACH[0]),
                                wrist_caps=None,
                                native_limits=limits,
                                velocity=0.45 if top_edge_grasp else 0.6,
                                acceleration=1.5 if top_edge_grasp else 2.0,
                            )
                            # A direct joint-space entry can avoid a Cartesian
                            # descent's saturated branch while preserving the
                            # full open-finger geometry/rate certificate.
                            if height == 0:
                                descent = dict(motor=[goal.tolist() for _ in range(10)])
                                row["entry_mode"] = "certified_direct_joint_entry"
                            else:
                                descent = descent_planner.plan(
                                    [(grip - hand.apply([0.065 + depth, 0, 0]), hand, 100), (grip, hand, 70)]
                                )
                            prefix = plan_open_entry(planner, goal, rack_motion)
                            row["admitted"] = True
                            selected = row
                        except Exception as exc:
                            row.update(admitted=False, failure=repr(exc))
                        rows.append(row)
                        (out / "entry_proposals.json").write_text(json.dumps(rows, indent=2) + "\n")
                        if selected is not None:
                            break
                    if selected is not None:
                        break
                if selected is not None:
                    break
            if selected is not None:
                break
        if selected is not None:
            break
    if selected is None:
        raise RuntimeError("No fully certified folder entry among bounded grasp proposals")
    descent.update(
        allowed_pairs=[],
        grasp_allowed_pairs=[
            (name, c["name"])
            for name, _, _, _ in geometry.colliders
            for c in world["colliders"]
            if name.startswith(finger_prefixes(arm.robot.asset_name, "right")) and c["label"] == "folder"
        ],
        no_contact_during_motion=True,
    )
    effective_motion = dict(prior["motion_profile"])
    if rack_motion and rack_motion.get("lift_assist_m", 0):
        effective_motion["transport_raise_m"] = 0.0
    files = {
        "input_world.json": world,
        "reference_preview.json": reference,
        "reference_reset.json": snapshot,
        "input_approach.json": prefix,
        "input_descent.json": descent,
        "input_grip_profile.json": dict(
            preload_m=rack_motion.get("preload_m", prior["preload_m"]) if rack_motion else prior["preload_m"]
        ),
        "input_motion_profile.json": effective_motion,
    }
    for name, value in files.items():
        (out / name).write_text(json.dumps(value, indent=2) + "\n")
    return world


def prepare_observer(env, out, *, goal_label="folder_home"):
    """Capture the native replay reset; create no IK/RRT/expert trajectory."""
    out = Path(out)
    world, reference = capture(env, labels=("folder", goal_label))
    robot = demo.Robot(env)
    arm = next(a for a in robot.arms if a.arm_key.startswith("right"))
    key = arm.key
    geometry = source_geometry(arm.robot)
    prior = json.loads(Path(__file__).with_name("grasp_prior.json").read_text())
    # The constructor validates this observed initial pose, never dispatches it.
    # Every replayed motor target is taken exclusively from the saved HDF action.
    observer = dict(
        motor=[arm.q().tolist()],
        observer_only=True,
        allowed_pairs=[],
        grasp_allowed_pairs=[
            (name, c["name"])
            for name, _, _, _ in geometry.colliders
            for c in world["colliders"]
            if name.startswith(finger_prefixes(arm.robot.asset_name, "right")) and c["label"] == "folder"
        ],
        no_contact_during_motion=True,
    )
    files = {
        "input_world.json": world,
        "reference_preview.json": reference,
        "reference_reset.json": dict(
            joint_names=key.joint_names,
            measured=demo.as_np(key.data.joint_pos[0]).tolist(),
            base_pose=demo.as_np(key.data.body_link_pose_w[0, key.body_names.index("AGV_link")]).tolist(),
        ),
        "input_approach.json": observer,
        "input_descent.json": observer,
        "input_grip_profile.json": dict(preload_m=prior["preload_m"]),
        "input_motion_profile.json": prior["motion_profile"],
    }
    for name, value in files.items():
        (out / name).write_text(json.dumps(value, indent=2) + "\n")
    return world
