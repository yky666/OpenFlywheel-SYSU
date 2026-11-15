"""Metre/radian geometry shared by the scene generator and independent evaluator."""

import itertools
import math


def rotation(q):
    if len(q) != 4 or any(not math.isfinite(v) for v in q):
        raise ValueError("Expected finite wxyz quaternion")
    norm = math.sqrt(sum(v * v for v in q))
    if norm < 1e-9:
        raise ValueError("Zero quaternion")
    w, x, y, z = (v / norm for v in q)
    return (
        (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
    )


def vertices(pose, half):
    if len(pose) != 7 or len(half) != 3 or any(not math.isfinite(v) for v in (*pose, *half)):
        raise ValueError("Invalid bounding box")
    if any(v <= 0 for v in half):
        raise ValueError("Nonpositive bounding box")
    r = rotation(pose[3:])
    return [
        tuple(pose[i] + sum(r[i][j] * v[j] for j in range(3)) for i in range(3))
        for v in itertools.product(*[(-h, h) for h in half])
    ]


def contained(pose, half, region, margin=0.002):
    """All eight oriented object corners inside an axis-aligned cavity; no centre-only checks."""
    return all(
        region["min"][i] + margin <= v[i] <= region["max"][i] - margin for v in vertices(pose, half) for i in range(3)
    )


def tilt_deg(q):
    return math.degrees(math.acos(max(-1.0, min(1.0, rotation(q)[2][2]))))
