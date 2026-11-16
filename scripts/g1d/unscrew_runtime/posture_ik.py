"""Bounded cap-grasp IK proposals; native posture/contact checks remain authoritative."""

import math

import numpy as np
from scipy.optimize import least_squares


def solve_grasp_posture(planner, seed, point, rotation, target_deg):
    lower, upper = planner.limits.T
    seed = np.clip(np.asarray(seed, float), lower + 1e-7, upper - 1e-7)
    side = planner.side

    def forearm(candidate):
        joints = dict(planner.q)
        joints.update(zip(planner.names, candidate))
        poses = planner.geometry.poses(joints, planner.base)
        return poses[side + "_wrist_roll_link"][:3, 3] - poses[side + "_elbow_link"][:3, 3]

    sign = 1.0 if forearm(seed)[2] >= 0 else -1.0
    slope = sign * math.tan(math.radians(target_deg))

    def residual(candidate):
        p, r = planner.tcp(candidate)
        delta = forearm(candidate)
        return np.r_[
            p - point,
            0.15 * (rotation * r.inv()).as_rotvec(),
            2 * (delta[2] - slope * np.linalg.norm(delta[:2])),
            1e-5 * (candidate - seed),
        ]

    measured = np.array([planner.q[name] for name in planner.names])
    rng = np.random.default_rng(20261117)
    starts = [seed, measured, *[seed + rng.normal(0, 0.5, len(seed)) for _ in range(4)]]
    for direction in (sign, -sign):
        slope = direction * math.tan(math.radians(target_deg))
        for start in starts:
            fit = least_squares(
                residual,
                np.clip(start, lower + 1e-7, upper - 1e-7),
                bounds=(lower, upper),
                max_nfev=150,
                ftol=1e-9,
                xtol=1e-9,
                gtol=1e-9,
            )
            position, actual_rotation = planner.tcp(fit.x)
            delta = forearm(fit.x)
            angle = math.degrees(math.atan2(abs(delta[2]), np.linalg.norm(delta[:2])))
            error = float(np.linalg.norm(position - point))
            if (
                np.isfinite(fit.x).all()
                and error <= 0.002
                and (rotation * actual_rotation.inv()).magnitude() <= math.radians(2)
                and abs(angle - target_deg) <= 0.25
            ):
                return fit.x, error
    raise ValueError("cap_grasp_posture_endpoint_unreachable")
