"""Source-mesh pad-centre/normal proposals; native grasp validation is mandatory."""

import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import least_squares
import trimesh

from scripts.g1d.hand_pinch_geometry import HandPinchGeometry
from scripts.g1d.unscrew_runtime.kinematics import Chain


class HandPadGeometry(HandPinchGeometry):
    def __init__(self, urdf, hand, opposing_digits=("index",)):
        super().__init__(urdf, hand)
        self.digits = ("thumb", *opposing_digits)
        if (
            len(set(self.digits)) != len(self.digits)
            or not set(opposing_digits) <= {"index", "middle", "ring", "little"}
            or not opposing_digits
        ):
            raise ValueError("Unique opposing fingers required")
        urdf = Path(urdf)
        parents = {joint.find("child").get("link"): joint for joint in ET.parse(urdf).getroot().findall("joint")}
        links = {link.get("name"): link for link in ET.parse(urdf).getroot().findall("link")}
        prefix = "l_" if hand["root"].startswith("l_") else "r_"
        sign = -1 if prefix == "l_" else 1
        self.pad_chains = {}
        self.pad_offsets = []
        self.pad_normals = []
        self.pad_mesh_sha256 = {}
        for digit in self.digits:
            stem = "thumb" if digit == "thumb" else "pinky" if digit == "little" else digit + "_finger"
            name = prefix + stem + "_tip_sensor_frame"
            mesh = urdf.parent / links[name].find("collision/geometry/mesh").get("filename")
            collision = trimesh.load(mesh, force="mesh").convex_hull
            vertices = np.asarray(collision.vertices, float)
            reference = np.array(
                [
                    (vertices[:, 0].min() + vertices[:, 0].max()) / 2,
                    sign * (sign * vertices[:, 1]).max(),
                    (vertices[:, 2].min() + vertices[:, 2].max()) / 2,
                ]
            )
            # A bounding-box face centre can lie outside a curved pad. Use a
            # real collision-surface witness and its outward triangle normal.
            points, _, triangles = trimesh.proximity.closest_point_naive(collision, reference.reshape(1, 3))
            self.pad_offsets.append(points[0].tolist())
            self.pad_normals.append(collision.face_normals[triangles[0]].tolist())
            self.pad_mesh_sha256[name] = hashlib.sha256(mesh.read_bytes()).hexdigest()
            self.tips[digit] = name
            node, ancestors = name, []
            while node != hand["root"]:
                joint = parents[node]
                ancestors.append(joint.get("name"))
                node = joint.find("parent").get("link")
            names = [joint for joint in self.joints if joint in ancestors]
            self.indices[digit] = [self.joints.index(joint) for joint in names]
            self.pad_chains[digit] = Chain(urdf, hand["root"], name, names)
        self.active = sorted({i for digit in self.digits for i in self.indices[digit]})

    def pad_geometry(self, positions):
        q = np.asarray(positions, float)
        if q.shape != (len(self.joints),) or not np.isfinite(q).all():
            raise ValueError("Finite measured full-hand vector required")
        points = []
        normals = []
        for i, digit in enumerate(self.digits):
            pose = self.pad_chains[digit].fk(q[self.indices[digit]])
            points.append(pose[:3, 3] + pose[:3, :3] @ self.pad_offsets[i])
            normals.append(pose[:3, :3] @ self.pad_normals[i])
        return np.asarray(points), np.asarray(normals)

    def solve(self, seed, gap, midpoint):
        if len(self.digits) != 2:
            raise ValueError("Use explicit surface targets for a multi-finger group")
        seed = np.clip(np.asarray(seed, float), self.lower + 1e-6, self.upper - 1e-6)
        midpoint = np.asarray(midpoint, float)
        if midpoint.shape != (3,) or not np.isfinite(midpoint).all() or not 0 < gap < 0.15:
            raise ValueError("Finite physical pad target required")

        def residual(values):
            q = seed.copy()
            q[self.active] = values
            points, normals = self.pad_geometry(q)
            distance = np.linalg.norm(points[1] - points[0])
            axis = (points[1] - points[0]) / max(distance, 1e-9)
            return np.r_[
                points.mean(0) - midpoint,
                distance - gap,
                0.03 * (normals - np.array([axis, -axis])).ravel(),
                0.0001 * (values - seed[self.active]),
            ]

        fit = least_squares(
            residual,
            seed[self.active],
            bounds=(self.lower[self.active] + 1e-6, self.upper[self.active] - 1e-6),
            max_nfev=500,
        )
        q = seed.copy()
        q[self.active] = fit.x
        points, normals = self.pad_geometry(q)
        distance = np.linalg.norm(points[1] - points[0])
        axis = (points[1] - points[0]) / distance
        errors = np.degrees(np.arccos(np.clip(np.sum(normals * np.array([axis, -axis]), axis=1), -1, 1)))
        return dict(
            joints=self.joints,
            positions_rad=q.tolist(),
            query_links=self.tips,
            pinch_midpoint_hand_frame_m=points.mean(0).tolist(),
            pinch_axis_hand_frame=axis.tolist(),
            query_gap_m=float(distance),
            pad_normal_errors_deg=errors.tolist(),
            midpoint_error_m=float(np.linalg.norm(points.mean(0) - midpoint)),
            pad_mesh_sha256=self.pad_mesh_sha256,
            query_definition="source convex collision-mesh surface point and triangle normal",
            in_manufacturer_joint_limits=bool(((q >= self.lower) & (q <= self.upper)).all()),
            proposal_only=True,
            native_grasp_validated=False,
            collision_validated=False,
        )

    def solve_targets(self, seed, targets, normal_targets):
        """Fit every selected finger to explicit opposing object-surface targets."""
        seed = np.asarray(seed, float)
        targets, normal_targets = np.asarray(targets, float), np.asarray(normal_targets, float)
        shape = (len(self.digits), 3)
        if seed.shape != (len(self.joints),) or targets.shape != shape or normal_targets.shape != shape:
            raise ValueError("Complete group seed, surface points and normals required")
        if not np.isfinite(np.r_[seed, targets.ravel(), normal_targets.ravel()]).all():
            raise ValueError("Finite group geometry required")
        lengths = np.linalg.norm(normal_targets, axis=1)
        if np.any(lengths < 1e-8):
            raise ValueError("Nonzero contact normals required")
        normal_targets = normal_targets / lengths[:, None]
        seed = np.clip(seed, self.lower + 1e-6, self.upper - 1e-6)

        def residual(values):
            q = seed.copy()
            q[self.active] = values
            points, normals = self.pad_geometry(q)
            return np.r_[
                (points - targets).ravel(),
                0.005 * (normals - normal_targets).ravel(),
                0.00001 * (values - seed[self.active]),
            ]

        fit = least_squares(
            residual,
            seed[self.active],
            bounds=(self.lower[self.active] + 1e-6, self.upper[self.active] - 1e-6),
            max_nfev=800,
        )
        q = seed.copy()
        q[self.active] = fit.x
        points, normals = self.pad_geometry(q)
        other = points[1:].mean(0)
        axis = other - points[0]
        gap = np.linalg.norm(axis)
        return dict(
            joints=self.joints,
            positions_rad=q.tolist(),
            contact_digits=list(self.digits),
            query_links={digit: self.tips[digit] for digit in self.digits},
            pinch_midpoint_hand_frame_m=((points[0] + other) / 2).tolist(),
            pinch_axis_hand_frame=(axis / max(gap, 1e-9)).tolist(),
            query_gap_m=float(gap),
            contact_points_hand_frame_m=points.tolist(),
            contact_normals_hand_frame=normals.tolist(),
            surface_targets_hand_frame_m=targets.tolist(),
            endpoint_errors_m=np.linalg.norm(points - targets, axis=1).tolist(),
            pad_normal_errors_deg=np.degrees(
                np.arccos(np.clip(np.sum(normals * normal_targets, axis=1), -1, 1))
            ).tolist(),
            pad_mesh_sha256=self.pad_mesh_sha256,
            in_manufacturer_joint_limits=bool(((q >= self.lower) & (q <= self.upper)).all()),
            query_definition="source convex collision-mesh surface point and triangle normal",
            proposal_only=True,
            native_grasp_validated=False,
            collision_validated=False,
        )
