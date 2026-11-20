"""Material-coordinate checks for two orthogonal towel folds."""

import numpy as np


def measure(rest, now, fold_signs=(1, 1)):
    target = np.abs(rest[:, :2]) * np.asarray(fold_signs)
    translation = np.median(now[:, :2] - target, axis=0)
    error = np.linalg.norm(now[:, :2] - translation - target, axis=1)
    ratios = np.ptp(now[:, :2], axis=0) / np.ptp(rest[:, :2], axis=0)
    metrics = dict(
        fold_target_signs=list(fold_signs),
        p95_target_error_m=float(np.quantile(error, 0.95)),
        extent_ratio=ratios.tolist(),
        height_span_m=float(np.ptp(now[:, 2])),
    )
    passed = bool(
        np.isfinite(now).all()
        and metrics["p95_target_error_m"] < 0.03
        and np.all((ratios > 0.35) & (ratios < 0.65))
        and metrics["height_span_m"] < 0.05
    )
    return metrics, passed
