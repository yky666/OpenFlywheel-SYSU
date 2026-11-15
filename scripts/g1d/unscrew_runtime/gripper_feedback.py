"""Measured two-finger preload in the native gripper's common target coordinate."""

import numpy as np


def preload_opening(fingers, opening, scale, sign, mimic, preload=0.002, keep_target=True):
    """Maintain both contacts when one finger stalls before the other.

    The next target stays at least as closed as the existing target and both
    measured fingers. keep_target=False permits measured-force relief after a
    closing overshoot; the caller must recheck both native contacts. The result
    remains within the original native motor stroke.
    """
    f = np.asarray(fingers, float)
    bounds = np.asarray(scale, float)
    m, b = float(mimic[1]), float(mimic[2])
    if (
        f.shape != (2,)
        or bounds.shape != (2,)
        or not np.isfinite(np.r_[f, bounds, opening, sign, m, b, preload]).all()
        or bounds[1] <= bounds[0]
        or sign not in (-1, 1)
        or m == 0
        or not 0 <= opening <= 1
        or preload < 0
        or not isinstance(keep_target, bool)
    ):
        raise ValueError("Invalid measured gripper feedback")
    lo, hi = bounds
    current = lo + opening * (hi - lo) if sign == 1 else hi - opening * (hi - lo)
    equivalent = [float(f[0]), float((f[1] - b) / m)]
    if keep_target:
        equivalent.append(float(current))
    target = max(equivalent) + preload if sign == -1 else min(equivalent) - preload
    target = float(np.clip(target, lo, hi))
    return float((target - lo) / (hi - lo) if sign == 1 else (hi - target) / (hi - lo))
