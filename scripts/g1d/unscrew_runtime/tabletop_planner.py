"""Bounded, continuous-branch desktop arm plans; no simulator writes."""

import os
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from scripts.g1d.unscrew_runtime.kinematics import Chain


class PlanningFailure(ValueError):
    pass


def axial_orbit(point, rot, center, axis, angle_rad, rise_m, progress):
    """Rigid rotation about a measured axis with axial screw rise, in world space."""
    point = np.asarray(point, float)
    center = np.asarray(center, float)
    axis = np.asarray(axis, float)
    if (
        point.shape != (3,)
        or center.shape != (3,)
        or axis.shape != (3,)
        or not np.isfinite(np.r_[point, center, axis, angle_rad, rise_m, progress]).all()
        or np.linalg.norm(axis) < 1e-9
        or not 0 <= progress <= 1
    ):
        raise PlanningFailure("Invalid measured screw orbit")
    axis = axis / np.linalg.norm(axis)
    turn = Rotation.from_rotvec(axis * angle_rad * progress)
    return center + turn.apply(point - center) + axis * rise_m * progress, turn * rot


def joint_bounds(urdf_limits, names, native_limits=None, margin=0.025):
    bounds = np.asarray(urdf_limits, float).copy()
    if bounds.shape != (len(names), 2) or len(names) != len(set(names)) or not np.isfinite(bounds).all():
        raise ValueError("Invalid URDF joint bounds")
    padding = margin
    if native_limits is not None:
        try:
            native = np.asarray([native_limits[n] for n in names], float)
        except KeyError as exc:
            raise ValueError("Missing native joint bound: " + str(exc)) from exc
        if native.shape != bounds.shape or not np.isfinite(native).all():
            raise ValueError("Invalid measured native joint bounds")
        bounds[:, 0] = np.maximum(bounds[:, 0], native[:, 0])
        bounds[:, 1] = np.minimum(bounds[:, 1], native[:, 1])
        padding += 1e-6
    bounds += np.array([padding, -padding])
    if np.any(bounds[:, 0] >= bounds[:, 1]):
        raise ValueError("No joint range after native/URDF intersection and margin")
    return bounds


class TabletopPlanner:
    def __init__(
        self,
        geometry,
        joints,
        base_pose,
        side,
        obstacles=(),
        hz=30,
        velocity=1.19,
        acceleration=3.95,
        carried=(),
        wrist_caps=(1.2, 1.1),
        native_limits=None,
        tool_link=None,
        tcp_reach=0.12,
    ):
        self.carried = list(carried)
        self.geometry = geometry
        self.q = dict(joints)
        self.base = base_pose
        self.side = side
        self.obstacles = list(obstacles)
        self.hz = hz
        from scripts.g1d.xense_gripper.timing import speed_scale

        self.speed_scale = speed_scale(geometry.urdf.stem)
        self.velocity = velocity * self.speed_scale
        self.acceleration = acceleration * self.speed_scale**2
        self.names = [
            side + "_" + n + "_joint"
            for n in (
                "shoulder_pitch",
                "shoulder_roll",
                "shoulder_yaw",
                "elbow",
                "wrist_roll",
                "wrist_pitch",
                "wrist_yaw",
            )
        ]
        self.tcp_reach = float(tcp_reach)
        if not np.isfinite(self.tcp_reach) or self.tcp_reach <= 0:
            raise ValueError("Invalid tool TCP reach")
        self.chain = Chain(geometry.urdf, "torso_link", tool_link or side + "_dex1_base_link", self.names)
        root = ET.parse(geometry.urdf).getroot()
        defs = {j.get("name"): j for j in root.findall("joint")}
        registered_velocity = min(
            float(defs[name].find("limit").get("velocity", str(self.velocity))) for name in self.names
        )
        self.velocity = min(self.velocity, registered_velocity)
        self.limits = joint_bounds(
            [[float(defs[n].find("limit").get(k)) for k in ("lower", "upper")] for n in self.names],
            self.names,
            native_limits,
        )
        hardware_bounds = geometry.urdf.stem == "g1d_dex1" and os.environ.get("DEX1_HARDWARE_LIMITS") == "1"
        if not hardware_bounds:
            if side == "left":
                self.limits[1, 0] = max(self.limits[1, 0], 0.15)
            else:
                self.limits[1, 1] = min(self.limits[1, 1], -0.15)
        # Optional task heuristics narrow the URDF bounds; None still keeps the
        # complete URDF joint margin, dynamics, singularity and geometry checks.
        if wrist_caps is not None:
            for index, cap in zip((5, 6), wrist_caps):
                self.limits[index] = max(self.limits[index, 0], -cap), min(self.limits[index, 1], cap)
        poses = geometry.poses(self.q, self.base)
        torso = poses["torso_link"]
        self.bp = torso[:3, 3]
        self.br = Rotation.from_matrix(torso[:3, :3])
        self.prev_velocity = np.zeros(7)

    def tcp(self, q):
        fk = self.chain.fk(q)
        return self.bp + self.br.apply(fk[:3, 3] + fk[:3, :3] @ [self.tcp_reach, 0, 0]), self.br * Rotation.from_matrix(
            fk[:3, :3]
        )

    def sigma_min(self, q):
        p, r = self.tcp(q)
        jac = []
        for i in range(7):
            t = np.array(q)
            t[i] += 1e-5
            p1, r1 = self.tcp(t)
            jac.append(np.r_[(p1 - p) / 1e-5, 0.15 * (r1 * r.inv()).as_rotvec() / 1e-5])
        return float(np.linalg.svd(np.asarray(jac).T, compute_uv=False)[-1])

    def plan(self, goals, certify=True, allowed_pairs=(), orbit=None):
        if orbit is not None and len(goals) != 1:
            raise PlanningFailure("A screw orbit requires exactly one motion leg")
        full = dict(self.q)
        q = np.array([full[n] for n in self.names])
        motor = []
        legs = []
        prev_v = self.prev_velocity.copy()
        total_samples = 0
        for leg, (point, rot, count) in enumerate(goals):
            point = np.asarray(point, float)
            p0, r0 = self.tcp(q)
            start = q.copy()
            n = max(2, int(np.ceil(count / getattr(self, "speed_scale", 1.0))))
            planned = None
            if orbit is not None:
                pend, rend = axial_orbit(p0, r0, **orbit, progress=1.0)
                if np.linalg.norm(pend - point) > 0.002 or (rend * rot.inv()).magnitude() > np.deg2rad(2):
                    raise PlanningFailure("Screw orbit and requested endpoint disagree")
            for attempt in range(5):
                if n > 600:
                    raise PlanningFailure(
                        str(dict(kind="bounded_leg_budget_exceeded", leg=leg, requested_samples=n, limit=600))
                    )
                candidate = []
                errors = []
                sigma = []
                seed = start.copy()
                step_velocity = prev_v.copy()
                unreached = None
                interpolate = Slerp([0, 1], Rotation.concatenate([r0, rot]))
                for tick in range(1, n + 1):
                    u = tick / n
                    s = u * u * u * (10 + u * (-15 + 6 * u))
                    p = p0 + s * (point - p0)
                    r = interpolate(s)
                    if orbit is not None:
                        p, r = axial_orbit(p0, r0, **orbit, progress=s)
                    # Solve inside rate/acceleration bounds; do not clip an unconstrained IK
                    # answer afterwards (that can change branch and break the TCP constraint).
                    vlo = np.maximum(-self.velocity, step_velocity - self.acceleration / self.hz)
                    vhi = np.minimum(self.velocity, step_velocity + self.acceleration / self.hz)
                    lower = np.maximum(self.limits[:, 0], seed + vlo / self.hz)
                    upper = np.minimum(self.limits[:, 1], seed + vhi / self.hz)
                    if np.any(lower >= upper):
                        unreached = dict(kind="empty_dynamic_joint_bounds", leg=leg, tick=tick)
                        break
                    target, error = self.chain.solve(
                        seed,
                        self.br.inv().apply(p - self.bp),
                        self.br.inv() * r,
                        lower,
                        upper,
                        pad=self.tcp_reach,
                        restarts=False,
                    )

                    actual, actual_r = self.tcp(target)
                    angle = float((r * actual_r.inv()).magnitude() * 180 / np.pi)
                    if error > 0.002 or angle > 2:
                        unreached = dict(
                            kind="rate_constrained_tracking_failed", leg=leg, tick=tick, error_m=error, angle_deg=angle
                        )
                        break
                    if tick % 10 == 0 or tick == n:
                        sig = self.sigma_min(target)
                        sigma.append(sig)
                        if sig < 0.0015:
                            raise PlanningFailure(str(dict(kind="near_singular", leg=leg, tick=tick, sigma_min=sig)))
                    candidate.append(target)
                    errors.append([error, angle])
                    step_velocity = (target - seed) * self.hz
                    seed = target
                if unreached is not None:
                    print("[tabletop planner]", unreached, "retry samples", n, flush=True)
                    n = int(np.ceil(n * 1.5))
                    continue
                # Include the next stationary command in the certified rate
                # envelope. IK endpoint tolerance can leave a nonzero terminal
                # joint velocity even with a smooth Cartesian time law.
                candidate.append(candidate[-1].copy())
                values = np.vstack([start, candidate])
                vel = np.diff(values, axis=0) * self.hz
                acc = np.diff(np.vstack([prev_v, vel]), axis=0) * self.hz
                mv = float(np.abs(vel).max())
                ma = float(np.abs(acc).max())
                if mv <= self.velocity + 1e-8 and ma <= self.acceleration + 1e-8:
                    planned = (candidate, errors, sigma, vel[-1], mv, ma)
                    break
                n = max(n + 1, int(np.ceil(n * max(mv / self.velocity, np.sqrt(ma / self.acceleration)) * 1.15)))
            if planned is None:
                raise PlanningFailure(str(dict(kind="rate_retiming_failed", leg=leg, samples=n)))
            candidate, errors, sigma, last_v, mv, ma = planned
            previous = dict(full)
            print(
                "[tabletop planner] admitted kinematics",
                dict(leg=leg, commands=len(candidate), max_velocity=mv, max_acceleration=ma),
                flush=True,
            )
            for tick, target in enumerate(candidate):
                next_q = dict(full)
                next_q.update(dict(zip(self.names, map(float, target))))
                if certify:
                    ok, why = self.geometry.certify_segment(
                        previous, next_q, self.base, self.side, self.obstacles, allowed_pairs, self.carried
                    )
                    total_samples += why.get("samples", 0)
                    if not ok:
                        raise PlanningFailure(str(dict(kind="swept_geometry_rejected", leg=leg, tick=tick, detail=why)))
                motor.append(target.tolist())
                previous = next_q
                full = next_q
            q = np.array(candidate[-1])
            prev_v = last_v
            legs.append(
                dict(
                    leg=leg,
                    commands=len(candidate),
                    max_velocity_rad_s=mv,
                    max_acceleration_rad_s2=ma,
                    max_position_error_m=max(e[0] for e in errors),
                    max_orientation_error_deg=max(e[1] for e in errors),
                    min_jacobian_sigma=min(sigma),
                )
            )
        self.q = full
        self.prev_velocity = prev_v
        return dict(
            joint_limits_used=self.limits.tolist(),
            passed=True,
            arm=self.side,
            joint_names=self.names,
            motor=motor,
            legs=legs,
            geometry_samples=total_samples,
            geometry_certified=certify,
            orbit=orbit,
            scope=(
                "Offline motion proposal only; all other joints fixed, stationary obstacles, "
                "no native execution or task success"
            ),
            native_executed=False,
        )
