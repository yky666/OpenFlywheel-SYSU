"""Bounded arm replanning in the measured manufacturer hand-root frame.

The calibrated URDF solve proposes motor goals only. Native contact, lift,
collision and task gates remain independent and mandatory.
"""

from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from scripts.g1d.unscrew_runtime.kinematics import Chain


def array(value):
    return np.asarray(value.detach().cpu() if hasattr(value, "detach") else value, dtype=float)


class PosePlanner:
    def __init__(self, arm, model):
        self.arm = arm
        urdf = Path(__file__).resolve().parents[3] / "Assets/Robots" / model / "robot.urdf"
        root = ET.parse(urdf).getroot()
        joints = {j.get("name"): j for j in root.findall("joint")}
        names = list(arm.robot.arm_joints_name)
        base = joints[names[0]].find("parent").get("link")
        self.chain = Chain(urdf, base, arm.robot.ee_link_name, names)
        limits = array(arm.key.data.soft_joint_pos_limits[0, arm.cols]).reshape(-1, 2)
        self.lower, self.upper = limits[:, 0] + 0.025, limits[:, 1] - 0.025
        self.last_report = {}
        self.previous_goal = None
        self.preferred_seeds = []
        self.solution_filter = None
        self.goal_cache = {}
        self.posture_reference = None

    def solve(self, point, rotation):
        q = self.arm.q().copy()
        position, measured_rotation = self.arm.pose()
        measured = np.eye(4)
        measured[:3, :3], measured[:3, 3] = measured_rotation.as_matrix(), position
        frame = measured @ np.linalg.inv(self.chain.fk(q))
        seed = np.clip(q, self.lower + 1e-7, self.upper - 1e-7)
        posture = seed
        reference = getattr(self, "posture_reference", None)
        if reference is not None:
            reference = np.asarray(reference, float)
            if reference.shape != (7,) or not np.isfinite(reference).all():
                raise ValueError("Finite seven-joint posture reference required")
            posture = np.clip(reference, self.lower + 1e-7, self.upper - 1e-7)

        def residual(candidate):
            pose = frame @ self.chain.fk(candidate)
            r = Rotation.from_matrix(pose[:3, :3])
            error = np.r_[pose[:3, 3] + r.apply(self.arm.REACH) - point, 0.3 * (rotation * r.inv()).as_rotvec()]
            posture_weight = 0.0001 if reference is None else 0.001
            return np.r_[error, posture_weight * (candidate - posture)]

        best = None
        starts = [seed, np.clip(seed + np.array([0, 0, 0.3, -0.3, 0, 0, 0]), self.lower, self.upper)]
        if self.previous_goal is not None:
            starts.insert(0, self.previous_goal)
        starts = list(self.preferred_seeds) + starts
        if reference is not None:
            starts.insert(0, posture)
        # A previously admitted pose can have a different safe IK branch from
        # the current arm posture. Re-solve it and apply the live filter again.
        cache_key = tuple(np.round(np.r_[point, rotation.as_quat(), self.arm.REACH], 6))
        if reference is not None:
            cache_key += ("posture", *np.round(posture, 6))
        cache = getattr(self, "goal_cache", {})
        if cache_key in cache:
            starts.insert(0, cache[cache_key])
        rng = np.random.default_rng(601)
        starts.extend(rng.uniform(self.lower, self.upper) for _ in range(4))
        cached_goal = cache.get(cache_key)
        if cached_goal is not None and ((cached_goal >= self.lower) & (cached_goal <= self.upper)).all():
            cached_error = residual(cached_goal)
            if (
                np.linalg.norm(cached_error[:3]) <= 0.004
                and np.linalg.norm(cached_error[3:6]) <= 0.3 * np.radians(4)
                and (self.solution_filter is None or self.solution_filter(cached_goal))
            ):
                # Revalidate the measured frame and live geometry before reuse.
                # Optimizing an already valid solution can drift in null space.
                best = SimpleNamespace(x=cached_goal.copy(), fun=cached_error)
        reused_cached_goal = best is not None
        for start in [] if reused_cached_goal else starts:
            start = np.clip(start, self.lower + 1e-7, self.upper - 1e-7)
            result = least_squares(residual, start, bounds=(self.lower, self.upper), max_nfev=100)
            if best is None or np.linalg.norm(result.fun[:6]) < np.linalg.norm(best.fun[:6]):
                best = result
            valid_candidate = np.linalg.norm(result.fun[:3]) <= 0.004 and np.linalg.norm(
                result.fun[3:6]
            ) <= 0.3 * np.radians(4)
            if valid_candidate and (self.solution_filter is None or self.solution_filter(result.x)):
                best = result
                break
        error = residual(best.x)
        self.last_report = dict(
            position_error_m=float(np.linalg.norm(error[:3])),
            angle_error_deg=float(np.degrees(np.linalg.norm(error[3:6]) / 0.3)),
            goal_rad=best.x.tolist(),
            native_validated=False,
            calibrated_chain_frame=frame.tolist(),
            measured_seed_rad=q.tolist(),
            reused_cached_goal=reused_cached_goal,
            posture_reference_rad=None if reference is None else posture.tolist(),
        )
        valid = self.last_report["position_error_m"] <= 0.004 and self.last_report["angle_error_deg"] <= 4
        if valid and self.solution_filter is not None:
            valid = bool(self.solution_filter(best.x))
        if valid:
            self.previous_goal = best.x.copy()
            cache[cache_key] = best.x.copy()
            if len(cache) > 64:
                cache.pop(next(iter(cache)))
            self.goal_cache = cache
        return best.x.copy() if valid else None

    def choose_grasp(self, centre, bottom, top, rotation, side):
        """Search nearby grasp orientations/heights, never loosen arrival limits."""
        attempts = []
        for height in [0.065, 0.075, 0.085]:
            if bottom + height > top - 0.009:
                continue
            for pitch in [0, -12, 12]:
                candidate_rotation = Rotation.from_euler("x", pitch, degrees=True) * rotation
                point = np.r_[centre[:2], bottom + height]
                if self.solve(point, candidate_rotation) is None:
                    attempts.append(dict(height_m=height, pitch_deg=pitch, **self.last_report))
                    continue
                approach = point + [side * 0.07, 0, 0]
                if all(self.solve(p, candidate_rotation) is not None for p in [approach, approach + [0, 0, 0.06]]):
                    self.last_report = dict(grip_height_m=height, pitch_deg=pitch, native_validated=False)
                    return point, candidate_rotation, height
        self.last_report = dict(rejected_candidates=attempts, native_validated=False)
        return None
