"""Recompute the registered 60%/90% cup criterion from actual particles and contacts."""

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from scripts.g1d.cup_hold import finger_hold, world_bottom


def rotation(q):
    q = np.asarray(q, dtype=float).reshape(-1)
    assert q.shape == (4,) and np.isfinite(q).all()
    return Rotation.from_quat(q[[1, 2, 3, 0]])


def particle_metrics(particles, poses, bboxes):
    particles = np.asarray(particles, dtype=float)
    if particles.ndim != 2 or particles.shape[1] != 3 or not len(particles) or not np.isfinite(particles).all():
        raise AssertionError("Missing or nonfinite native particles")

    def inside(label, floor_buffer):
        pose = np.asarray(poses[label], dtype=float)
        bbox = np.asarray(bboxes[label], dtype=float).reshape(-1, 3)
        assert pose.shape == (7,) and np.isfinite(pose).all() and np.isfinite(bbox).all()
        local = rotation(pose[3:]).inv().apply(particles - pose[:3])
        lo, hi = bbox.min(0), bbox.max(0)
        return np.all((local >= lo) & (local <= hi), axis=1) & (local[:, 2] - lo[2] >= floor_buffer)

    source = inside("source_cup", 0.0)
    target = inside("target_cup", 0.001) & ~source
    outside = np.flatnonzero(~(source | target))
    ignored = 0
    if len(outside):
        parents = np.arange(len(outside))

        def root(index):
            while parents[index] != index:
                parents[index] = parents[parents[index]]
                index = parents[index]
            return index

        pairs = cKDTree(particles[outside, :2]).query_pairs(0.012, output_type="ndarray")
        for a, b in pairs:
            parents[root(int(a))] = root(int(b))
        roots = np.array([root(i) for i in range(len(outside))])
        _, counts = np.unique(roots, return_counts=True)
        ignored = int(counts[counts < 7].sum())
    total = len(particles)
    effective = total - ignored
    residual, received = int(source.sum()), int(target.sum())
    departed = effective - residual
    passed = bool(
        ignored / total <= 0.02
        and effective > 0
        and departed > 0
        and residual / effective <= 0.4
        and received / departed >= 0.9
    )
    return dict(
        passed=passed,
        total=total,
        ignored=ignored,
        effective=effective,
        residual=residual,
        received=received,
        departed=departed,
        departed_fraction=departed / effective if effective else 0.0,
        received_fraction=received / departed if departed > 0 else 0.0,
    )


def accepted_frame(raw, active, identity, table, bboxes):
    held = all(
        finger_hold(active, path, identity["assignment"][label], identity["robot_paths"])
        for label, path in identity["paths"].items()
    )
    airborne = all(world_bottom(raw["poses"][label], bboxes[label]) > table + 0.01 for label in identity["paths"])
    upright = rotation(raw["poses"]["source_cup"][3:]).apply([0, 0, 1])[2] >= np.cos(np.deg2rad(30))
    particles = particle_metrics(raw["particles"], raw["poses"], bboxes)
    return bool(held and airborne and upright and particles["passed"]), dict(
        held=bool(held), airborne=bool(airborne), upright=bool(upright), **particles
    )


def forbidden_impulse(batches, identity, baseline):
    robots = set(identity["robot_paths"])
    allowed = set()
    for pair, row in baseline.items():
        a, b = row["actor0"], row["actor1"]
        floor = any(word in (row["collider0"] + row["collider1"]).lower() for word in ("floor", "ground"))
        if (a in robots and b in robots) or (bool({a, b} & robots) and floor):
            allowed.add(pair)
    maximum = 0.0
    for batch in batches:
        for row in batch["contacts"]:
            a, b = row["actor0"], row["actor1"]
            if row["event"] == "lost" or not ({a, b} & robots):
                continue
            if tuple(sorted((row["collider0"], row["collider1"]))) in allowed:
                continue
            intended = False
            for robot, other in ((a, b), (b, a)):
                for label, path in identity["paths"].items():
                    side = identity["assignment"][label]
                    intended |= (
                        robot in robots
                        and other == path
                        and any(
                            robot.split("/")[-1] == prefix or robot.split("/")[-1].startswith(prefix + "_")
                            for prefix in (f"{side}_dex1_finger_link_1", f"{side}_dex1_finger_link_2")
                        )
                    )
            if not intended:
                maximum = max(maximum, float(np.linalg.norm(np.asarray(row["impulses"]).reshape(-1, 3), axis=1).sum()))
    return maximum
