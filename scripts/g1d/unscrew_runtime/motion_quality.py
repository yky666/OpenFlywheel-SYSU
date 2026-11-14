"""Initial cap-grasp posture from native link readbacks, separate from physical success."""

import math

import numpy as np

from .tabletop_screw import task_spec


def initial_cap_grasp_quality(frames):
    cfg = task_spec()["data_quality"]
    target = cfg["cap_grasp_forearm_target_deg"]
    tolerance = cfg["cap_grasp_forearm_tolerance_deg"]
    needed = cfg["initial_stationary_grasp_controls"]
    window = []
    for frame in frames:
        metrics = frame["metrics"]
        if abs(metrics["cap"]["relative_turns"]) > 0.01:
            break
        velocity = np.asarray(metrics.get("raw", {}).get("arm_joint_velocity", []), float)
        stationary = (
            velocity.shape == (2, 7)
            and np.isfinite(velocity).all()
            and (np.max(np.abs(velocity)) <= cfg["stationary_joint_velocity_rad_s"])
        )
        if not (metrics["bottle"]["held"] and metrics["cap"]["held"] and stationary):
            window = []
            continue
        window.append(frame)
        if len(window) == needed:
            break
    result = dict(
        passed=False,
        target_deg=target,
        tolerance_deg=tolerance,
        required_controls=needed,
        observed_controls=len(window),
        forearm_definition=cfg["forearm_definition"],
    )
    if len(window) != needed:
        return dict(result, reason="missing_initial_stationary_bimanual_grasp")
    angles = {side: [] for side in ("left", "right")}
    for frame in window:
        poses = frame.get("native_link_poses", {})
        for side in angles:
            try:
                delta = np.asarray(poses[side + "_wrist_roll_link"][:3], float) - np.asarray(
                    poses[side + "_elbow_link"][:3], float
                )
            except (KeyError, TypeError, ValueError):
                return dict(result, reason="missing_native_forearm_readback")
            if delta.shape != (3,) or not np.isfinite(delta).all() or np.linalg.norm(delta) < 1e-6:
                return dict(result, reason="invalid_native_forearm_readback")
            angles[side].append(math.degrees(math.atan2(abs(delta[2]), np.linalg.norm(delta[:2]))))
    passed = all(abs(v - target) <= tolerance + 1e-9 for v in angles["right"])
    return dict(
        result,
        passed=passed,
        reason=None if passed else "cap_grasp_forearm_outside_target",
        control_steps=[window[0]["step"], window[-1]["step"]],
        measured_deg={side: dict(min=min(a), max=max(a), mean=sum(a) / len(a)) for side, a in angles.items()},
    )
