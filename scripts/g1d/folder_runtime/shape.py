"""Independent source-bound A4 folder, support and release reconstruction.

Original-position variant: full geometry, 2 cm position and 5 degree orientation.
The rigid prop has an impulse damage proxy, not a paper-fracture simulation.
"""

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from scripts.g1d.unscrew_runtime.geometry import rotation

ROOT = Path(__file__).resolve().parents[3]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_profile(identity="synthetic_a4_hard_v2"):
    from env.global_configs import object_dir

    cfg = json.loads(Path(__file__).with_name("folder_assets.json").read_text())["profiles"][identity]
    assets = ROOT / "Assets"
    directory = Path(object_dir("Rigid/rsr_a4_folder/00000", assets))
    f = directory / "GEOMETRY.json"
    obj = directory / "object.usdz"
    for p in (f, obj):
        p.resolve().relative_to(directory.resolve())
    if sha(f) != cfg["geometry_sha256"] or sha(obj) != cfg["object_sha256"]:
        raise ValueError("Folder asset/geometry differs from profile")
    data = json.loads(f.read_text())
    points = np.asarray(data["points_local"], float)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 8 or not np.isfinite(points).all():
        raise ValueError("Invalid full folder geometry")
    return dict(id=identity, sha256=cfg["geometry_sha256"], source_object_sha256=cfg["object_sha256"], points=points)


def cloud(profile, pose):
    p = np.asarray(pose, float)
    if p.shape != (7,) or not np.isfinite(p).all():
        raise ValueError("Invalid folder pose")
    return profile["points"] @ np.asarray(rotation(p[3:])).T + p[:3]


def verify_substeps(raw, step):
    """Reject gaps, reordered physics samples and invented control summaries."""
    samples = raw["substep_contacts"]
    if raw["expected_physics_steps"] != 10 or not np.isclose(raw["physics_dt"], 1 / 300) or len(samples) != 10:
        raise ValueError("Incorrect native physics clock/coverage")
    if [r["physics_index"] for r in samples] != list(range(10)) or any(r["control_step"] != step for r in samples):
        raise ValueError("Duplicated or cross-frame physics samples")
    for key in ("target_net_impulse", "robot_target_impulse"):
        values = np.asarray([r[key] for r in samples], float)
        if (
            values.shape != (10, 3)
            or not np.isfinite(values).all()
            or not np.allclose(values.sum(0), raw[key], atol=1e-10, rtol=1e-8)
        ):
            raise ValueError("Native substep impulse summary differs")
    if raw["active_gripper_contacts"] != samples[-1]["active_gripper_contacts"]:
        raise ValueError("Last-substep grasp contacts differ")
    for key in ("max_forbidden_impulse", "target_max_impulse"):
        values = np.asarray([r[key] for r in samples], float)
        if not np.isfinite(values).all() or np.any(np.diff(values) < -1e-12) or not np.isclose(values[-1], raw[key]):
            raise ValueError("Native peak impulse summary differs")
    observed = any(np.linalg.norm(r["target_net_impulse"]) > 1e-7 or r["active_gripper_contacts"] for r in samples)
    if observed and raw["contact_reporting_seen"] is not True:
        raise ValueError("Observed native contact was erased")
    if any(r["contact_sensor_error"] is not None for r in samples) and raw["contact_sensor_error"] is None:
        raise ValueError("Native sensor error was erased")
    return True


def reconstruct(raw, profile=None):
    profile = profile or load_profile(raw["geometry_profile_id"])
    if profile["id"] != raw["geometry_profile_id"] or profile["sha256"] != raw["folder_geometry_sha256"]:
        raise ValueError("Folder geometry binding differs")
    p, h, initial = map(lambda k: np.asarray(raw[k], float), ("folder_pose", "folder_home_pose", "initial_folder_pose"))
    world = cloud(profile, p)
    start = cloud(profile, initial)
    hr = np.asarray(rotation(h[3:]))
    pr = np.asarray(rotation(p[3:]))
    local = (world - h[:3]) @ hr
    points = profile["points"]
    goal = np.array([0, 0, 0.00075 - points[:, 2].min()])
    centre_local = (p[:3] - h[:3]) @ hr
    relative = hr.T @ pr
    yaw = abs(math.degrees(math.atan2(relative[1, 0], relative[0, 0])))
    tilt = math.degrees(math.acos(float(np.clip(relative[2, 2], -1, 1))))
    position = float(np.linalg.norm(centre_local - goal))
    complete = bool(
        np.all(local >= points.min(0) + goal - 0.02)
        and np.all(local <= points.max(0) + goal + 0.02)
        and np.all(np.abs(local[:, :2]) <= [0.1275, 0.17])
    )
    links = [pair[0].split("/")[-1] for pair in raw["active_gripper_contacts"]]
    prefixes = raw.get("parallel_finger_prefixes", ("right_dex1_finger_link_1", "right_dex1_finger_link_2"))
    held = all(any(name.startswith(prefix) for name in links) for prefix in prefixes)
    released_hand = all(x < -0.009 for x in raw["finger_positions"]) if "dexterous_finger_groups" not in raw else False
    if "measured_gripper_openings" in raw:
        openings = np.asarray(raw["measured_gripper_openings"], float)
        if openings.shape != (2,) or not np.isfinite(openings).all():
            raise ValueError("Missing measured parallel-gripper release state")
        released_hand = bool(np.all(openings >= 0.9))
    if "dexterous_finger_groups" in raw:
        digits = {raw["dexterous_finger_groups"].get(pair[0]) for pair in raw["active_gripper_contacts"]}
        held = {"thumb", "index"} <= digits
        gaps = np.asarray(raw["measured_pinch_gaps_m"], float)
        if gaps.shape != (2,) or not np.isfinite(gaps).all():
            raise ValueError("Missing measured full-hand release geometry")
        released_hand = bool(np.all(gaps >= 0.035))
    # Pair forces are reported on the robot; Newton's third law removes its
    # contribution from the target's net contact impulse. This leaves support.
    support = np.asarray(raw["target_net_impulse"]) + np.asarray(raw["robot_target_impulse"])
    normal = float(np.dot(support, hr[:, 2]))
    bottom = float(local[:, 2].min())
    supported = bool(normal > 5e-5 and abs(bottom - 0.00075) <= 0.006)
    v = np.asarray(raw["linear_velocity"])
    w = np.asarray(raw["angular_velocity"])
    base = np.asarray(raw["base_pose"])
    initial_base = np.asarray(raw["initial_base_pose"])
    velocity = np.asarray(raw["active_joint_velocity"])
    acceleration = np.asarray(raw["active_joint_acceleration"])
    arms = raw["actual_arm_positions"]
    home = raw["initial_arm_positions"]
    idle = [np.asarray(arms[k]) - np.asarray(home[k]) for k in arms if k.startswith("left")]
    angle = 2 * np.arccos(
        np.clip(
            abs(np.dot(base[3:], initial_base[3:]) / np.linalg.norm(base[3:]) / np.linalg.norm(initial_base[3:])), 0, 1
        )
    )
    finite = np.r_[
        p,
        h,
        initial,
        v,
        w,
        np.asarray(raw["finger_positions"]).ravel(),
        support,
        raw["max_forbidden_impulse"],
        raw["target_max_impulse"],
        base,
        initial_base,
        velocity,
        acceleration,
        *[np.asarray(x) for x in arms.values()],
        *[np.asarray(x) for x in home.values()],
    ]
    return dict(
        folder=dict(
            held=held,
            lift_m=float(world[:, 2].min() - start[:, 2].min()),
            inside_target=bool(complete and position <= 0.02 and yaw <= 5 and tilt <= 5),
            released=bool(not raw["active_gripper_contacts"] and released_hand),
            supported=supported,
            stable=bool(np.linalg.norm(v) < 0.02 and np.linalg.norm(w) < 0.15),
            intact=bool(raw["target_max_impulse"] < 0.5),
        ),
        safety=dict(
            base_moved=bool(np.linalg.norm(base[:3] - initial_base[:3]) > 0.001 or angle > 0.001),
            idle_arm_moved=any(np.max(np.abs(x)) > 0.035 for x in idle),
            motion_limit_violation=bool(
                raw["motion_limit_latched"]
                or np.max(np.abs(velocity)) > raw.get("motion_rate_limits", {}).get("velocity", 1.2)
                or np.max(np.abs(acceleration)) > raw.get("motion_rate_limits", {}).get("acceleration", 4.0) + 0.001
            ),
            robot_collision=bool(raw["max_forbidden_impulse"] > 0.2),
            object_dropped=bool(world[:, 2].min() < raw["table_top_m"] - 0.05),
            solver_invalid=bool(not np.isfinite(finite).all() or raw["contact_sensor_error"] is not None),
        ),
        diagnostics=dict(
            position_error_m=position,
            yaw_error_deg=yaw,
            tilt_deg=tilt,
            whole_geometry_inside=complete,
            bottom_above_goal_mat_m=bottom - 0.00075,
            support_normal_impulse_ns=normal,
        ),
    )
