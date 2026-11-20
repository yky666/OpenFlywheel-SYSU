"""Bounded free-space motor entry. Sampling proposes paths; full sweeps admit them."""

import time

import numpy as np


class JointEntryFailure(ValueError):
    pass


def certify_joint_path(planner, targets, previous_velocity=None, allowed_pairs=(), require_nonsingular=True):
    start = np.array([planner.q[n] for n in planner.names], float)
    previous = dict(planner.q)
    minimum, samples, motor = 1.0, 0, []
    for leg, target in enumerate(targets):
        target = np.asarray(target, float)
        if (
            target.shape != start.shape
            or not np.isfinite(target).all()
            or np.any(target < planner.limits[:, 0])
            or np.any(target > planner.limits[:, 1])
        ):
            raise JointEntryFailure("Endpoint outside measured joint bounds")
        scale = getattr(planner, "speed_scale", 1.0)
        count = max(
            int(np.ceil(60 / scale)),
            int(np.ceil(1.875 * np.abs(target - start).max() * planner.hz / min(1.1 * scale, planner.velocity))),
        )
        if count > 600:
            raise JointEntryFailure("Bounded free-space leg budget exceeded")
        u = np.arange(1, count + 1) / count
        s = u**3 * (10 + u * (-15 + 6 * u))
        values = start + s[:, None] * (target - start)
        for tick, q in enumerate(values):
            if tick % 5 == 0 or tick == len(values) - 1:
                sigma = planner.sigma_min(q)
                minimum = min(minimum, sigma)
                if require_nonsingular and sigma < 0.0015:
                    raise JointEntryFailure(str(dict(kind="near_singular", leg=leg, tick=tick)))
            current = dict(planner.q)
            current.update(zip(planner.names, map(float, q)))
            ok, why = planner.geometry.certify_segment(
                previous,
                current,
                planner.base,
                planner.side,
                planner.obstacles,
                allowed_pairs=allowed_pairs,
                carried=planner.carried,
            )
            samples += why.get("samples", 0)
            if not ok:
                raise JointEntryFailure(str(dict(leg=leg, tick=tick, **why)))
            previous = current
        motor.extend(values.tolist())
        start = target
    if not motor:
        raise JointEntryFailure("Empty motor path")
    first = np.array([planner.q[n] for n in planner.names])
    v = np.diff(np.vstack([first, motor]), axis=0) * planner.hz
    prior = np.zeros(len(first)) if previous_velocity is None else np.asarray(previous_velocity)
    a = np.diff(np.vstack([prior, v]), axis=0) * planner.hz
    if np.abs(v).max() > planner.velocity or np.abs(a).max() > planner.acceleration:
        raise JointEntryFailure("Motor entry exceeds native command rate contract")
    return dict(
        arm=planner.side,
        joint_names=planner.names,
        motor=motor,
        geometry_certified=True,
        geometry_samples=samples,
        min_jacobian_sigma=minimum,
        nonsingular_path_required=bool(require_nonsingular),
        max_velocity_rad_s=float(np.abs(v).max()),
        max_acceleration_rad_s2=float(np.abs(a).max()),
        joint_limits_used=planner.limits.tolist(),
        native_executed=False,
    )


def plan_joint_entry(
    planner,
    target,
    previous_velocity=None,
    allow_rrt=False,
    seed=20261028,
    max_iterations=3000,
    search_seconds=240.0,
    allowed_pairs=(),
    search_singularity=False,
    require_nonsingular=True,
):
    try:
        plan = certify_joint_path(
            planner, [target], previous_velocity, allowed_pairs, require_nonsingular=require_nonsingular
        )
        plan["search"] = dict(method="direct_joint_path")
        return plan
    except JointEntryFailure as exc:
        if not allow_rrt:
            raise
        direct_failure = str(exc)
    start = np.array([planner.q[n] for n in planner.names], float)
    target = np.asarray(target, float)
    if (
        target.shape != start.shape
        or not np.isfinite(target).all()
        or np.any(target < planner.limits[:, 0])
        or np.any(target > planner.limits[:, 1])
    ):
        raise JointEntryFailure("RRT goal outside measured joint bounds")
    queries = 0
    last_rejected_geometry = None
    certified_edges = {}

    def clear(q):
        nonlocal queries, last_rejected_geometry
        queries += 1
        if search_singularity and planner.sigma_min(q) < 0.0015:
            return False
        full = dict(planner.q)
        full.update(zip(planner.names, map(float, q)))
        ok, why = planner.geometry.clear(
            full, planner.base, planner.side, planner.obstacles, allowed_pairs=allowed_pairs, carried=planner.carried
        )
        if not ok:
            last_rejected_geometry = why
        return ok

    def coarse(a, b, full=False):
        nonlocal last_rejected_geometry
        # This is only a search heuristic. Every output is subsequently checked
        # at the source geometry's full displacement-bound sweep resolution.
        spacing = 0.005 if planner.carried else 0.025
        count = max(2, int(np.ceil(np.abs(b - a).max() / spacing)) + 1)
        if not all(clear(a + u * (b - a)) for u in np.linspace(0, 1, count)):
            return False
        if full:
            edge_key = (np.asarray(a, dtype=float).tobytes(), np.asarray(b, dtype=float).tobytes())
            if edge_key in certified_edges:
                return certified_edges[edge_key]
            before, after = dict(planner.q), dict(planner.q)
            before.update(zip(planner.names, map(float, a)))
            after.update(zip(planner.names, map(float, b)))
            ok, why = planner.geometry.certify_segment(
                before,
                after,
                planner.base,
                planner.side,
                planner.obstacles,
                allowed_pairs=allowed_pairs,
                carried=planner.carried,
            )
            if not ok:
                last_rejected_geometry = why
            certified_edges[edge_key] = ok
            return ok
        return True

    if not clear(start) or not clear(target):
        raise JointEntryFailure("RRT start or endpoint has forbidden contact: " + str(last_rejected_geometry))
    trees = [[[start, -1]], [[target, -1]]]
    rng = np.random.default_rng(seed)
    began, path = time.monotonic(), None

    def extend(tree, point):
        index = int(np.argmin([np.linalg.norm(n[0] - point) for n in tree]))
        old = tree[index][0]
        distance = np.linalg.norm(point - old)
        new = old + (point - old) * min(1.0, 0.18 / max(1e-12, distance))
        # A coarse edge can skip a thin cap or container wall. Admit tree
        # edges only after the same full sweep used by the final dispatcher.
        if not coarse(old, new, full=True):
            return None, False
        tree.append([new, index])
        return len(tree) - 1, distance <= 0.18

    def branch(tree, index):
        result = []
        while index >= 0:
            result.append(tree[index][0])
            index = tree[index][1]
        return result[::-1]

    for iteration in range(max_iterations):
        if time.monotonic() - began > search_seconds:
            break
        active = iteration % 2
        ta, tb = trees[active], trees[1 - active]
        if rng.random() < 0.15:
            sample = tb[0][0]
        elif rng.random() < 0.6:
            sample = np.clip(
                (start + target) / 2 + rng.normal(0, 0.65, len(start)), planner.limits[:, 0], planner.limits[:, 1]
            )
        else:
            sample = rng.uniform(planner.limits[:, 0], planner.limits[:, 1])
        ia, _ = extend(ta, sample)
        if ia is None:
            continue
        for _ in range(80):
            if time.monotonic() - began > search_seconds:
                break
            ib, reached = extend(tb, ta[ia][0])
            if ib is None:
                break
            if reached:
                aa, bb = branch(ta, ia), branch(tb, ib)
                path = aa + bb[-2::-1] if active == 0 else bb + aa[-2::-1]
                break
        if path is not None:
            break
    if path is None:
        detail = dict(
            iterations=iteration + 1,
            nodes=[len(tree) for tree in trees],
            collision_queries=queries,
            elapsed_seconds=time.monotonic() - began,
            direct_failure=direct_failure,
        )
        raise JointEntryFailure("Finite RRT search exhausted; " + str(detail))
    shortened, index = [path[0]], 0
    while index < len(path) - 1:
        last = len(path) - 1
        while last > index + 1 and not coarse(path[index], path[last], full=True):
            last -= 1
        if not coarse(path[index], path[last], full=True):
            raise JointEntryFailure("RRT candidate edge failed full collision sweep: " + str(last_rejected_geometry))
        shortened.append(path[last])
        index = last
    plan = certify_joint_path(
        planner, shortened[1:], previous_velocity, allowed_pairs, require_nonsingular=require_nonsingular
    )
    plan["search"] = dict(
        method="deterministic_bidir_rrt_then_full_sweeps",
        seed=seed,
        iterations=iteration + 1,
        nodes=[len(t) for t in trees],
        collision_queries=queries,
        elapsed_seconds=time.monotonic() - began,
        direct_failure=direct_failure,
        waypoints=[q.tolist() for q in shortened],
    )
    return plan
