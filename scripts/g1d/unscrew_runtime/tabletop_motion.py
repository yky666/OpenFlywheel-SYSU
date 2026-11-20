"""Fail-closed fixed-base/inactive-arm and joint-rate checks for desktop policies.

A rejected command is never silently clipped or credited as a successful action.
Geometry clearance is supplied by the native collision planner, separately from
this command/state gate. This module alone does not certify collisions or IK.
"""

from dataclasses import dataclass

import numpy as np


class MotionViolation(ValueError):
    pass


@dataclass
class TabletopMotionGuard:
    initial_arms: dict
    limits: dict
    active_arms: tuple
    initial_base: list
    hz: float = 30.0
    velocity: float = 1.2
    acceleration: float = 4.0
    idle_drift: float = 0.035
    base_translation: float = 0.001
    base_rotation: float = 0.001
    margin: float = 0.025
    speed_scale: float = 1.0

    def __post_init__(self):
        if not np.isfinite(self.speed_scale) or not 1 <= self.speed_scale <= 2.5:
            raise MotionViolation("invalid_speed_scale")
        self.velocity *= self.speed_scale
        self.acceleration *= self.speed_scale**2
        self.home = {k: np.asarray(v, dtype=float).copy() for k, v in self.initial_arms.items()}
        self.prev = {k: v.copy() for k, v in self.home.items()}
        self.prev_velocity = {k: np.zeros_like(v) for k, v in self.home.items()}
        self.base = np.asarray(self.initial_base, dtype=float)
        if self.base.shape != (7,) or not np.isfinite(self.base).all():
            raise MotionViolation("invalid_initial_base")
        if not set(self.active_arms) <= set(self.home):
            raise MotionViolation("invalid_active_arm")
        for k, v in self.home.items():
            lim = np.asarray(self.limits[k], float)
            if lim.shape != (len(v), 2) or not np.isfinite(lim).all() or np.any(lim[:, 0] >= lim[:, 1]):
                raise MotionViolation("invalid_limits:" + k)
            if not np.isfinite(v).all():
                raise MotionViolation("nonfinite_initial_joints")

    def check(self, action, measured_arms, base_pose, geometry_clear=False):
        if any(k.startswith("base_") or "wheel" in k.lower() for k in action):
            raise MotionViolation("chassis_command_forbidden")
        if not geometry_clear:
            raise MotionViolation("geometry_clearance_failed")
        pose = np.asarray(base_pose, float)
        if pose.shape != (7,) or not np.isfinite(pose).all():
            raise MotionViolation("invalid_base_readback")
        if np.linalg.norm(pose[:3] - self.base[:3]) > self.base_translation:
            raise MotionViolation("base_translation")
        q0 = self.base[3:]
        q = pose[3:]
        if min(np.linalg.norm(q0), np.linalg.norm(q)) < 1e-9:
            raise MotionViolation("invalid_base_quaternion")
        angle = 2 * np.arccos(np.clip(abs(np.dot(q0, q) / np.linalg.norm(q0) / np.linalg.norm(q)), 0, 1))
        if angle > self.base_rotation:
            raise MotionViolation("base_rotation")
        pending = {}
        velocities = {}
        for key, home in self.home.items():
            actual = np.asarray(measured_arms[key], float)
            target = np.asarray(action.get(key, self.prev[key]), float)
            if actual.shape != home.shape or target.shape != home.shape or not np.isfinite(np.r_[actual, target]).all():
                raise MotionViolation("invalid_joints:" + key)
            lo, hi = np.asarray(self.limits[key], float).T
            if np.any(target < lo + self.margin) or np.any(target > hi - self.margin):
                raise MotionViolation("joint_limit:" + key)
            if np.any(actual < lo - 1e-3) or np.any(actual > hi + 1e-3):
                raise MotionViolation("measured_joint_limit:" + key)
            if key not in self.active_arms:
                if np.max(np.abs(target - home)) > 1e-8:
                    raise MotionViolation("idle_arm_command:" + key)
                if np.max(np.abs(actual - home)) > self.idle_drift:
                    raise MotionViolation("idle_arm_drift:" + key)
            v = (target - self.prev[key]) * self.hz
            if np.max(np.abs(v)) > self.velocity + 1e-8:
                raise MotionViolation("joint_velocity:" + key)
            if np.max(np.abs(v - self.prev_velocity[key])) * self.hz > self.acceleration + 1e-8:
                raise MotionViolation("joint_acceleration:" + key)
            pending[key] = target.copy()
            velocities[key] = v
        # Commit state only after EVERY check passes, including the other arm.
        self.prev = pending
        self.prev_velocity = velocities
        return True
