"""Independent screw geometry, native release and actual bimanual contact audit."""

import math

import numpy as np

from .geometry import rotation, tilt_deg
from .screw_profiles import profile

NAMES = ("bottle", "slider", "rotor", "cap")


def reconstruct(raw):
    geometry = profile(raw.get("mechanism_profile", "nongfu_original_pitch_v1"))
    if set(raw["bodies"]) != set(NAMES):
        raise ValueError("Incomplete screw mechanism bodies")
    poses = {name: np.asarray(part["pose"], float) for name, part in raw["bodies"].items()}
    if not all(np.isfinite(v).all() and len(v) == 7 and abs(np.linalg.norm(v[3:]) - 1) < 0.001 for v in poses.values()):
        raise ValueError("Invalid screw body pose")
    bottle = poses["bottle"]
    cap = poses["cap"]
    rotor = poses["rotor"]
    brot = np.asarray(rotation(bottle[3:]))
    axis = brot[:, 2]
    pose_rise = float(np.dot(rotor[:3] - bottle[:3], axis) - (geometry["cap_z"] - geometry["body_z"]))
    joints = raw.get("native_screw_joint_positions", {})
    if "thread_lift" not in joints:
        raise ValueError("Missing native prismatic thread state: " + str(sorted(joints)))
    rise = float(joints["thread_lift"])
    if not math.isfinite(rise) or abs(rise - pose_rise) > 0.00002:
        raise ValueError("Native thread joint/pose displacement disagree by more than 20 micrometres")
    sep = float(np.linalg.norm(cap[:3] - rotor[:3]))
    turns = raw["unwrapped_angle_rad"] / (2 * math.pi)
    held = {
        name: {
            side
            for side in ("left", "right")
            if any("/" + side + "_" in a and "_tip" in a and b == name for a, b in raw["gripper_pairs"])
        }
        for name in ("bottle", "cap")
    }
    events = raw["release_events"]
    disengaged = bool(events)
    if disengaged:
        if raw["cap_coupler_enabled"]:
            raise ValueError("Release ledger and native joint state disagree")
        event = events[0]
        if (
            event["angle_rad"] + 1e-5 < 2 * math.pi * geometry["release_turns"]
            or event["rise_m"] + 1e-6 < geometry["release_lift"]
            or abs(event["rise_m"] - geometry["pitch"] * event["angle_rad"] / (2 * math.pi)) > 0.0005
        ):
            raise ValueError("Cap released before real thread end")
    elif not raw["cap_coupler_enabled"]:
        raise ValueError("Coupler disabled without measured release event")
    # Conservative cap hull: includes the native top disk and all wall segments.
    r = np.asarray(rotation(cap[3:]))
    points = (
        np.asarray(
            [
                [x, y, z]
                for x in (-geometry["cap_half_xy"], geometry["cap_half_xy"])
                for y in (-geometry["cap_half_xy"], geometry["cap_half_xy"])
                for z in (-geometry["cap_half_z"], geometry["cap_half_z"])
            ]
        )
        @ r.T
        + cap[:3]
    )
    zone = np.asarray(raw["zone_pose"])
    local = (points - zone[:3]) @ np.asarray(rotation(zone[3:]))
    part = raw["bodies"]["cap"]
    bs = raw["bodies"]["bottle"]
    values = [x for b in raw["bodies"].values() for field in ("linear_velocity", "angular_velocity") for x in b[field]]
    if not all(math.isfinite(x) for x in values):
        raise ValueError("Nonfinite screw speed")
    return dict(
        bottle=dict(
            held=bool(held["bottle"]),
            stabilized=bool(
                np.linalg.norm(bs["linear_velocity"]) < 0.03 and np.linalg.norm(bs["angular_velocity"]) < 0.2
            ),
            tilt_deg=tilt_deg(bottle[3:]),
        ),
        cap=dict(
            held=bool(held["cap"]),
            relative_turns=round(float(turns), 6),
            axial_rise_m=round(rise, 6),
            pose_axial_rise_m=round(pose_rise, 9),
            thread_disengaged=disengaged,
            separation_m=sep,
            in_zone=bool(
                np.all(np.abs(local[:, :2]) <= [0.108, 0.078])
                and np.all(local[:, 2] >= -0.004)
                and np.all(local[:, 2] <= 0.06)
            ),
            released=not held["cap"] and all(x < -0.009 for x in raw["finger_positions"]),
            stable=bool(
                np.linalg.norm(part["linear_velocity"]) < 0.02 and np.linalg.norm(part["angular_velocity"]) < 0.15
            ),
        ),
        mechanism=dict(different_hands=any(a != b for a in held["bottle"] for b in held["cap"])),
        safety=dict(
            robot_collision=raw["max_forbidden_impulse"] > 0.2,
            object_dropped=bool(
                min(cap[2] - geometry["cap_half_z"] - 0.009, bottle[2] - geometry["bottle_half_z"]) < 0.6
            ),
            solver_invalid=raw["contact_sensor_error"] is not None,
        ),
    )


def verify_metrics(frame):
    derived = reconstruct(frame["raw"])
    for section, values in derived.items():
        for key, v in values.items():
            actual = frame[section][key]
            if isinstance(v, bool):
                if type(actual) is not bool or actual != v:
                    raise ValueError(f"Unscrew raw mismatch: {section}.{key}")
            elif not math.isclose(v, actual, abs_tol=1e-5):
                raise ValueError(f"Unscrew raw mismatch: {section}.{key}")
    return derived
