"""Independent geometric acceptance for dexterous named-block demonstrations, SI units."""

import numpy as np
from scipy.spatial.transform import Rotation

LIFT_M = 0.06
DISTRACTOR_M = 0.02
HOLD_S = 1.0
ACCEPTANCE = "dexhand_named_block_v1"


def metrics(objects, sizes, start, table_z):
    """Objects store their local bounding-box centre and world orientation (wxyz)."""
    if set(objects) != set(start) or "target_block" not in objects:
        raise ValueError("Object labels differ from the recorded start")
    for label, pose in objects.items():
        if len(pose) != 7 or not np.isfinite(pose).all():
            raise ValueError(f"Invalid pose: {label}")
        q = np.asarray(pose[3:], float)
        if not np.isclose(np.linalg.norm(q), 1.0, atol=1e-4):
            raise ValueError(f"Invalid quaternion: {label}")
    target = np.asarray(objects["target_block"], float)
    rotation = Rotation.from_quat(target[[4, 5, 6, 3]]).as_matrix()
    half_height = np.abs(rotation[2]) @ np.asarray(sizes["target_block"], float) / 2
    lift = float(target[2] - half_height - table_z)
    moved = max(
        (
            float(np.linalg.norm(np.asarray(pose[:2]) - np.asarray(start[label][:2])))
            for label, pose in objects.items()
            if label != "target_block"
        ),
        default=0.0,
    )
    return dict(lift_m=lift, distractor_xy_m=moved, passed=lift >= LIFT_M and moved < DISTRACTOR_M)


def audit(report):
    """Recompute every frame, reject discontinuities, and require a continuous final hold."""
    fps = float(report["fps"])
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("Invalid recording frequency")
    required = int(np.ceil(HOLD_S * fps))
    stable = 0
    recomputed = []
    for index, frame in enumerate(report["trace"]):
        if frame["frame"] != index or abs(frame["time_s"] - (index + 1) / fps) > 1e-6:
            raise ValueError("Discontinuous recording")
        result = metrics(frame["objects"], report["sizes"], report["start"], report["table_z"])
        stable = stable + 1 if result["passed"] else 0
        recomputed.append(result)
    accepted = stable >= required and report.get("runtime_ok", True)
    if bool(report["accepted"]) != accepted:
        raise ValueError("Reported acceptance differs from the recorded object geometry")
    return dict(
        accepted=accepted,
        frames=len(recomputed),
        final_hold_frames=stable,
        required_hold_frames=required,
        min_hold_lift_m=min((r["lift_m"] for r in recomputed[-required:]), default=None),
        max_distractor_xy_m=max((r["distractor_xy_m"] for r in recomputed), default=None),
    )
