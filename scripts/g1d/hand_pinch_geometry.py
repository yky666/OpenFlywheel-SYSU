"""Manufacturer-frame thumb/index geometry for native hand telemetry and IK.

All points are FK of registered URDF joints. Grasp credit still requires native
contact and motion measurements; an IK proposal is never a certificate.
"""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import least_squares

from scripts.g1d.unscrew_runtime.kinematics import Chain


class HandPinchGeometry:
    def __init__(self, urdf, hand):
        self.hand, self.joints = hand, list(hand["joints"])
        root = ET.parse(urdf).getroot()
        parents = {j.find("child").get("link"): j for j in root.findall("joint")}
        prefix = "l_" if hand["root"].startswith("l_") else "r_"
        self.chains, self.indices, self.tips = {}, {}, {}
        for digit in ["thumb", "index"]:
            tip = next(
                link.get("name")
                for link in root.findall("link")
                if link.get("name").startswith(prefix)
                and digit in link.get("name").split("_")
                and link.get("name").endswith(("_tip", "_fingertip"))
            )
            names, node = [], tip
            while node != hand["root"]:
                joint = parents[node]
                if joint.get("name") in self.joints:
                    names.append(joint.get("name"))
                node = joint.find("parent").get("link")
            names = [name for name in self.joints if name in names]
            self.chains[digit] = Chain(urdf, hand["root"], tip, names)
            self.indices[digit] = [self.joints.index(name) for name in names]
            self.tips[digit] = tip
        self.active = sorted(set(sum(self.indices.values(), [])))
        self.lower = np.array([hand["limits"][name]["lower"] for name in self.joints])
        self.upper = np.array([hand["limits"][name]["upper"] for name in self.joints])

    def points(self, positions):
        q = np.asarray(positions, float)
        if q.shape != (len(self.joints),) or not np.isfinite(q).all():
            raise ValueError("Finite measured full-hand joint vector required")
        return np.array([self.chains[digit].fk(q[self.indices[digit]])[:3, 3] for digit in ["thumb", "index"]])

    def solve(self, seed, gap, midpoint, axis=(-1, 0, 0)):
        seed = np.clip(np.asarray(seed, float), self.lower + 1e-6, self.upper - 1e-6)
        axis = np.asarray(axis, float)
        axis /= np.linalg.norm(axis)
        midpoint = np.asarray(midpoint, float)
        targets = midpoint + np.array([-0.5, 0.5])[:, None] * gap * axis

        def residual(values):
            q = seed.copy()
            q[self.active] = values
            return np.r_[(self.points(q) - targets).ravel(), 0.0001 * (values - seed[self.active])]

        result = least_squares(
            residual,
            seed[self.active],
            bounds=(self.lower[self.active] + 1e-6, self.upper[self.active] - 1e-6),
            max_nfev=200,
        )
        q = seed.copy()
        q[self.active] = result.x
        points = self.points(q)
        errors = np.linalg.norm(points - targets, axis=1)
        return dict(
            joints=self.joints,
            positions_rad=q.tolist(),
            query_links=self.tips,
            pinch_midpoint_hand_frame_m=points.mean(0).tolist(),
            pinch_axis_hand_frame=axis.tolist(),
            query_gap_m=float(np.linalg.norm(points[1] - points[0])),
            endpoint_errors_m=errors.tolist(),
            in_manufacturer_joint_limits=bool(((q >= self.lower) & (q <= self.upper)).all()),
            proposal_only=True,
            native_grasp_validated=False,
            collision_validated=False,
        )
