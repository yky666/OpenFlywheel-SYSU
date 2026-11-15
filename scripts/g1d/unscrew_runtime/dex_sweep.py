"""Bounded Cartesian plans with a conservative Dex1/other-arm collision screen.

Planning reads URDF colliders and measured link poses; it never writes simulator
state. Native contacts, safety and task judges remain the final authority.
"""

from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import linprog
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation, Slerp
import trimesh


def transform(row):
    matrix = np.eye(4)
    origin = row.find("origin")
    if origin is not None:
        matrix[:3, 3] = np.fromstring(origin.get("xyz", "0 0 0"), sep=" ")
        matrix[:3, :3] = Rotation.from_euler("xyz", np.fromstring(origin.get("rpy", "0 0 0"), sep=" ")).as_matrix()
    return matrix


class DexSweep:
    def __init__(self, urdf, margin=0.003, side="right"):
        if side not in ("left", "right"):
            raise ValueError("Unsupported moving hand")
        self.side = side
        self.other = "left" if side == "right" else "right"
        self.urdf = Path(urdf)
        self.margin = margin
        root = ET.parse(urdf).getroot()
        self.parents = {j.find("child").get("link"): j for j in root.findall("joint")}
        self.local = []
        self.obstacles = []
        self.right = []
        for link in root.findall("link"):
            name = link.get("name")
            if not name.startswith((self.other + "_", self.side + "_dex1_")):
                continue
            for collision in link.findall("collision"):
                g = collision.find("geometry")
                mesh = g.find("mesh")
                if mesh is not None:
                    shape = trimesh.load(self.urdf.parent / mesh.get("filename"), force="mesh")
                    v = np.asarray(shape.convex_hull.vertices) * np.fromstring(mesh.get("scale", "1 1 1"), sep=" ")
                elif g.find("box") is not None:
                    v = np.asarray(
                        trimesh.creation.box(extents=np.fromstring(g.find("box").get("size"), sep=" ")).vertices
                    )
                elif g.find("cylinder") is not None:
                    c = g.find("cylinder")
                    v = np.asarray(
                        trimesh.creation.cylinder(
                            radius=float(c.get("radius")) / np.cos(np.pi / 64),
                            height=float(c.get("length")),
                            sections=64,
                        ).vertices
                    )
                elif g.find("sphere") is not None:
                    v = np.asarray(
                        trimesh.creation.icosphere(
                            subdivisions=2, radius=float(g.find("sphere").get("radius")) * 1.03
                        ).vertices
                    )
                else:
                    raise ValueError("Unsupported robot collider: " + name)
                t = transform(collision)
                v = v @ t[:3, :3].T + t[:3, 3]
                self.local.append((name, v, ConvexHull(v).equations))

    def set_left_poses(self, poses):
        """Poses map native body names to env-relative position+wxyz quaternion.

        A missing fixed child can be reconstructed from its native ancestor;
        a missing moving joint is rejected rather than silently omitted.
        """
        self.obstacles = []
        cache = {}

        def pose(name):
            if name in cache:
                return cache[name]
            if name in poses:
                p = np.asarray(poses[name])
                t = np.eye(4)
                t[:3, 3] = p[:3]
                t[:3, :3] = Rotation.from_quat([*p[4:], p[3]]).as_matrix()
            else:
                joint = self.parents.get(name)
                if joint is None or joint.get("type") != "fixed":
                    raise ValueError("Missing measured collision link: " + name)
                t = pose(joint.find("parent").get("link")) @ transform(joint)
            cache[name] = t
            return t

        obstacles = []
        for name, v, eq in self.local:
            if not name.startswith(self.other + "_"):
                continue
            t = pose(name)
            r = t[:3, :3]
            p = t[:3, 3]
            world = v @ r.T + p
            n = eq[:, :3] @ r.T
            obstacles.append((name, world.min(0) - self.margin, world.max(0) + self.margin, np.c_[n, eq[:, 3] - n @ p]))
        if not obstacles:
            raise ValueError("No measured supporting-arm colliders")
        self.obstacles = obstacles

    def set_right_fingers(self, joint_positions):
        self.right = []
        cache = {self.side + "_dex1_base_link": np.eye(4)}

        def pose(name):
            if name in cache:
                return cache[name]
            j = self.parents[name]
            t = pose(j.find("parent").get("link")) @ transform(j)
            motion = np.eye(4)
            if j.get("type") == "prismatic":
                motion[:3, 3] = joint_positions[j.get("name")] * np.fromstring(j.find("axis").get("xyz"), sep=" ")
            elif j.get("type") != "fixed":
                raise ValueError("Unexpected moving gripper link")
            cache[name] = t @ motion
            return cache[name]

        right = []
        for name, v, eq in self.local:
            if not name.startswith(self.side + "_dex1_"):
                continue
            t = pose(name)
            right.append((name, v @ t[:3, :3].T + t[:3, 3]))
        if not right:
            raise ValueError("No Dex1 collision geometry")
        self.right = right

    def clear(self, chain, q, base_position, base_rotation):
        if not self.obstacles or not self.right:
            raise ValueError("Uninitialized sweep inputs")
        fk = chain.fk(q)
        r = base_rotation.as_matrix() @ fk[:3, :3]
        p = base_position + base_rotation.apply(fk[:3, 3])
        for name, v in self.right:
            world = v @ r.T + p
            lo = world.min(0)
            hi = world.max(0)
            right_eq = None
            for other, other_lo, other_hi, eq in self.obstacles:
                if np.any(hi < other_lo) or np.any(other_hi < lo):
                    continue
                if right_eq is None:
                    right_eq = ConvexHull(world).equations
                equations = np.r_[right_eq, eq]
                b = np.r_[-right_eq[:, 3], -eq[:, 3] + self.margin]
                result = linprog(np.zeros(3), A_ub=equations[:, :3], b_ub=b, bounds=[(None, None)] * 3, method="highs")
                if result.success:
                    return False, dict(right=name, left=other)
                if result.status != 2:
                    raise RuntimeError("Indeterminate collision feasibility: " + result.message)
        return True, None

    def plan(self, chain, q0, bp, br, limits, goals):
        """goals are (point,Rotation,samples); each motor delta<=.015rad."""
        q = np.asarray(q0).copy()
        fk = chain.fk(q)
        p0 = bp + br.apply(fk[:3, 3] + fk[:3, :3] @ [0.12, 0, 0])
        r0 = br * Rotation.from_matrix(fk[:3, :3])
        motor = []
        waypoints = []
        for leg, (target, rotation, count) in enumerate(goals):
            target = np.asarray(target)
            sl = Slerp([0, 1], Rotation.concatenate([r0, rotation]))
            for u in np.linspace(1 / count, 1.0, count):
                point = p0 + u * (target - p0)
                rot = sl(u)
                goal, error = chain.solve(
                    q, br.inv().apply(point - bp), br.inv() * rot, limits[:, 0], limits[:, 1], restarts=False
                )
                angle = float(np.rad2deg((rot * (br * Rotation.from_matrix(chain.fk(goal)[:3, :3])).inv()).magnitude()))
                if error > 0.002 or angle > 2:
                    return dict(
                        passed=False,
                        failure=dict(kind="unreachable", leg=leg, u=float(u), error_m=error, angle_deg=angle),
                    )
                steps = max(1, int(np.ceil(np.max(np.abs(goal - q)) / 0.015)))
                for v in np.linspace(1 / steps, 1, steps):
                    command = q + v * (goal - q)
                    ok, info = self.clear(chain, command, bp, br)
                    if not ok:
                        return dict(passed=False, failure=dict(kind="convex_collision", leg=leg, u=float(u), **info))
                    motor.append(command.tolist())
                waypoints.append(dict(leg=leg, u=float(u), q=goal.tolist(), error_m=error, angle_deg=angle))
                q = goal
            p0 = target
            r0 = rotation
        return dict(
            passed=True,
            motor=motor,
            waypoints=waypoints,
            collision_scope="complete Dex1 vs every measured left-arm collider +3mm; native safety judge authoritative",
        )
