"""Table-safe G1-D pinch heights derived from the actual compound CAD geometry."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

from . import model


class GripperEnvelope:
    def __init__(self, kin, side, rotation, root, table, clearance=0.0002):
        self.table = table
        self.clearance = clearance
        self.openings = np.array([0.0, 0.006, 0.015, 0.03, 0.06, 0.08, 0.12, 0.2, 0.32, 0.5, 1.0])
        entries = [
            e
            for e in json.loads((Path(root) / "robot_collision_inputs.json").read_text())
            if e["body"].startswith(model.prefix(side))
        ]
        self.floor_heights = []
        self.y_min = []
        self.y_max = []
        self.inner_ranges = None
        for opening in self.openings:
            overrides = model.opening_joints(kin.joints, side, opening)
            fk = kin.fk(overrides)
            inverse = np.linalg.inv(fk[model.mount(side)])
            geometry = []
            tips = []
            for entry in entries:
                transform = inverse @ fk[entry["body"]]
                vertices = np.asarray(entry["vertices"])
                local = vertices @ transform[:3, :3].T + transform[:3, 3] - [model.tcp(), 0, 0]
                geometry.append(rotation.apply(local))
                if model.is_pad(entry["body"]):
                    tips.append((float(np.mean(local[:, 1])), vertices, transform))
            world_relative = np.concatenate(geometry)
            self.floor_heights.append(table + clearance - float(world_relative[:, 2].min()))
            self.y_min.append(float(world_relative[:, 1].min()))
            self.y_max.append(float(world_relative[:, 1].max()))
            if opening == 0.015:
                tips.sort(key=lambda item: item[0])
                ranges = []
                for sign, (_, vertices, transform) in zip([1, -1], tips):
                    hull = ConvexHull(vertices)
                    hand_normals = hull.equations[:, :3] @ transform[:3, :3].T
                    exposed_inner = hand_normals[:, 1] * sign > 0.85
                    face_points = []
                    for equation in hull.equations[exposed_inner]:
                        selected = np.abs(vertices @ equation[:3] + equation[3]) < 1e-6
                        face_points.append(vertices[selected])
                    if not face_points:
                        raise RuntimeError("No inward pad facets in the registered gripper geometry")
                    local = np.concatenate(face_points) @ transform[:3, :3].T + transform[:3, 3] - [model.tcp(), 0, 0]
                    z = rotation.apply(local)[:, 2]
                    ranges.append([float(z.min()), float(z.max())])
                self.inner_ranges = np.asarray(ranges)
        self.floor_heights = np.asarray(self.floor_heights)

    def floor(self, opening):
        # The support is a maximum of affine functions of the prismatic stroke.
        # Linear interpolation of its samples is a conservative upper bound.
        return float(np.interp(np.clip(opening, 0.0, 1.0), self.openings, self.floor_heights))

    def clearance_height(self, surface_top, opening=1.0, margin=0.005):
        """TCP height that clears the observed surface with the complete tool."""
        return float(surface_top + margin + self.floor(opening) - self.table - self.clearance)

    def pinch_height(self, layer_points, nominal):
        low, high = np.min(layer_points[:, 2]), np.max(layer_points[:, 2])
        upper = float(low - np.max(self.inner_ranges[:, 0]) - self.clearance)
        lower = max(self.floor(0.015), float(high - np.min(self.inner_ranges[:, 1]) + self.clearance))
        feasible = lower <= upper
        height = max(lower, min(float(nominal), upper)) if feasible else lower
        report = dict(
            nominal_grasp_z=float(nominal),
            selected_grasp_z=height,
            table_clearance_m=self.clearance,
            lower_bound_z=lower,
            upper_bound_z=upper,
            static_both_layer_face_coverage=bool(feasible),
            dynamic_gathering_required=not feasible,
            inward_pad_relative_z_ranges_m=self.inner_ranges.tolist(),
            openings=self.openings.tolist(),
            table_safe_grasp_z=self.floor_heights.tolist(),
        )
        return height, report
