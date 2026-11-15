"""URDF FK and bounded IK; never writes simulator state or changes object dynamics."""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


class Chain:
    def __init__(self, urdf, base, tip, names):
        root = ET.parse(urdf).getroot()
        parents = {j.find("child").get("link"): j for j in root.findall("joint")}
        chain = []
        node = tip
        while node != base:
            j = parents[node]
            chain.append(j)
            node = j.find("parent").get("link")
        self.rows = []
        self.names = names
        for j in reversed(chain):
            origin = j.find("origin")
            matrix = np.eye(4)
            if origin is not None:
                matrix[:3, 3] = np.fromstring(origin.get("xyz", "0 0 0"), sep=" ")
                matrix[:3, :3] = Rotation.from_euler(
                    "xyz", np.fromstring(origin.get("rpy", "0 0 0"), sep=" ")
                ).as_matrix()
            axis = j.find("axis")
            axis = np.fromstring(axis.get("xyz", "1 0 0"), sep=" ") if axis is not None else np.array([1.0, 0, 0])
            name = j.get("name")
            self.rows.append((matrix, axis, names.index(name) if name in names else None, j.get("type")))
        active = {row[2] for row in self.rows if row[2] is not None}
        if active != set(range(len(names))):
            raise ValueError("URDF chain / native joint ordering mismatch")

    def fk(self, q):
        matrix = np.eye(4)
        for origin, axis, index, kind in self.rows:
            matrix = matrix @ origin
            if index is not None:
                motion = np.eye(4)
                if kind == "revolute" or kind == "continuous":
                    motion[:3, :3] = Rotation.from_rotvec(axis * q[index]).as_matrix()
                elif kind == "prismatic":
                    motion[:3, 3] = axis * q[index]
                else:
                    raise ValueError("Unexpected active joint")
                matrix = matrix @ motion
        return matrix

    def solve(self, q, point, rot, lower, upper, pad=0.12, restarts=True):
        seed = np.clip(q, lower + 1e-7, upper - 1e-7)

        def residual(candidate):
            pose = self.fk(candidate)
            position = pose[:3, 3] + pose[:3, :3] @ np.array([pad, 0, 0])
            angular = (rot * Rotation.from_matrix(pose[:3, :3]).inv()).as_rotvec()
            return np.r_[position - point, 0.15 * angular, 0.001 * (candidate - seed)]

        def fit(start):
            return least_squares(
                residual,
                np.clip(start, lower + 1e-7, upper - 1e-7),
                bounds=(lower, upper),
                max_nfev=80,
                ftol=1e-7,
                xtol=1e-7,
                gtol=1e-7,
            )

        result = fit(seed)
        # Local IK can remain on a saturated elbow/wrist branch. Deterministic
        # restarts change only the expert's optimization, never simulator state.
        if restarts and np.linalg.norm(residual(result.x)[:6]) > 0.008:
            rng = np.random.default_rng(20261025)
            for _ in range(5):
                candidate = fit(rng.uniform(lower, upper))
                if np.linalg.norm(residual(candidate.x)) < np.linalg.norm(residual(result.x)):
                    result = candidate
        return result.x, float(np.linalg.norm(residual(result.x)[:3]))
