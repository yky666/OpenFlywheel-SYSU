"""Source-geometry, bilateral-contact screw judgement for the fixed-base lab suite."""

import json
import math
from pathlib import Path

import numpy as np

from .geometry import rotation
from .unscrew_audit import reconstruct as mechanism_metrics

ROOT = Path(__file__).resolve().parent


def task_spec():
    return json.loads((ROOT / "configs/tabletop/unscrew_task.json").read_text())


def cloud(points, pose):
    p = np.asarray(pose, float)
    v = np.asarray(points, float)
    if p.shape != (7,) or v.ndim != 2 or v.shape[1] != 3 or len(v) < 8 or not np.isfinite(np.r_[p, v.ravel()]).all():
        raise ValueError("Incomplete measured screw geometry")
    return v @ np.asarray(rotation(p[3:])).T + p[:3]


def allowed_contact_pairs(robot_names, world, finger_groups=None):
    """Only fingers may contact task objects; cap fingers may brush its neck.

    The source neck lies inside the cap, separated radially by about 1.6 mm.
    Requiring the ordinary 6 mm expanded clearance there forbids a real cap
    pinch. The exception covers only source neck hulls in the initial cap's
    expanded bounds; barrel, wrist, palm, robot and room checks are unchanged.
    """
    cap = world["body_geometry"]["cap"]
    points = cloud(cap["points_body_local"], cap["reference_pose"])
    lo = points.min(0) - 0.006
    hi = points.max(0) + 0.006
    neck = set()
    for c in world["colliders"]:
        if c["label"] != "bottle":
            continue
        v = np.asarray(c["vertices"])
        if np.all(v.max(0) >= lo) and np.all(v.min(0) <= hi):
            neck.add(c["name"])

    def assigned(name, side):
        if finger_groups is None:
            return name.startswith(side + "_dex1_finger_link_")
        digits = {"thumb", "index", "middle", "ring", "little"} if side == "left" else {"thumb", "index"}
        return finger_groups[side].get(name) in digits

    return [
        (name, c["name"])
        for name in robot_names
        for c in world["colliders"]
        if (assigned(name, "left") and c["label"] == "bottle")
        or (assigned(name, "right") and (c["label"] == "cap" or c["name"] in neck))
    ]


def role_holds(pairs):
    """Both distinct fingers of the task's assigned hand must contact its body."""
    return {
        body: all(
            any(
                target == body and link.split("/")[-1].startswith(side + "_dex1_finger_link_" + str(i))
                for link, target in pairs
            )
            for i in (1, 2)
        )
        for body, side in (("bottle", "left"), ("cap", "right"))
    }


def reconstruct(raw, geometry):
    result = mechanism_metrics(raw)
    pairs = raw["gripper_pairs"]
    held = role_holds(pairs)
    for body in ("bottle", "cap"):
        result[body]["held"] = held[body]
    result["mechanism"]["different_hands"] = held["bottle"] and held["cap"]
    points = {
        name: cloud(geometry[name]["points_body_local"], raw["bodies"][name]["pose"]) for name in ("bottle", "cap")
    }
    zone = np.asarray(raw["zone_pose"])
    local = (points["cap"] - zone[:3]) @ np.asarray(rotation(zone[3:]))
    result["cap"]["in_zone"] = bool(
        np.all(np.abs(local[:, :2]) <= [0.108, 0.078]) and np.all(local[:, 2] >= -0.004) and np.all(local[:, 2] <= 0.06)
    )
    fingers = raw["finger_joint_positions"]
    result["cap"]["released"] = bool(
        not any(target == "cap" for _, target in pairs) and all(x < -0.009 for x in fingers["right"])
    )
    base = np.asarray(raw["base_pose"])
    initial = np.asarray(raw["initial_base_pose"])
    norm = np.linalg.norm(base[3:]) * np.linalg.norm(initial[3:])
    if norm < 1e-9:
        raise ValueError("Invalid native base quaternion")
    angle = 2 * math.acos(float(np.clip(abs(np.dot(base[3:], initial[3:])) / norm, 0, 1)))
    vel = np.asarray(raw["arm_joint_velocity"])
    acc = np.asarray(raw["arm_joint_acceleration"])
    side = raw["moving_side"]
    other = "right" if side == "left" else "left"
    actual = np.asarray(raw["arm_positions"][other])
    target = np.asarray(raw["arm_targets"][other])
    finite = np.r_[base, initial, vel.ravel(), acc.ravel(), actual, target, *[np.asarray(q) for q in fingers.values()]]
    result["safety"].update(
        base_moved=bool(np.linalg.norm(base[:3] - initial[:3]) > 0.001 or angle > 0.001),
        idle_arm_moved=bool(np.max(np.abs(actual - target)) > 0.035),
        motion_limit_violation=bool(np.max(np.abs(vel)) > 1.2 or np.max(np.abs(acc)) > 4.001),
        bottle_tipped=bool(result["bottle"]["tilt_deg"] > 15),
        object_dropped=bool(min(p[:, 2].min() for p in points.values()) < raw["table_top_m"] - 0.05),
        solver_invalid=bool(result["safety"]["solver_invalid"] or not np.isfinite(finite).all()),
    )
    return result
