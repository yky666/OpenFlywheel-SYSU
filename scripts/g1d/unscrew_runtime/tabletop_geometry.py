"""Conservative URDF convex geometry for fixed-base desktop planning.

All arm links are screened against the other arm, torso and chassis, using the
same explicit collision filter contract as the native robot. Moving pairs are
checked with expanded convex halfspaces, not only bounding boxes. This is a
planning gate; native contact telemetry remains the final safety authority.
"""

import json
from pathlib import Path
import warnings
import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import OptimizeWarning, linprog
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
import trimesh

from scripts.g1d.unscrew_runtime.dex_sweep import transform


class GeometryViolation(ValueError):
    pass


def face_planes(equations):
    """Keep original supporting planes; omit duplicate triangulated faces.

    Omitting a redundant/nearly coincident plane only enlarges the feasibility
    polytope. Original coefficients are retained, never rounded for collision use.
    """
    eq = np.asarray(equations, float)
    _, indices = np.unique(np.round(eq, 10), axis=0, return_index=True)
    return eq[np.sort(indices)]


class RobotGeometry:
    def __init__(self, urdf, margin=0.003, physics_contract=None, active_prefixes=None, pair_margins=None):
        self.urdf = Path(urdf)
        self.margin = float(margin)
        self.active_prefixes = dict(active_prefixes or {})
        self.pair_margins = dict(pair_margins or {})
        if any(not np.isfinite(value) or value < 0 for value in self.pair_margins.values()):
            raise ValueError("Finite nonnegative source-pair clearance required")
        self.root = ET.parse(urdf).getroot()
        self.parents = {j.find("child").get("link"): j for j in self.root.findall("joint")}
        contract = (
            physics_contract
            if physics_contract is not None
            else json.loads((self.urdf.parent / "physics_contract.json").read_text())
        )
        self.filtered = {frozenset((a, b)) for a, bs in contract["filtered_pairs"].items() for b in bs}
        self.fixed = {}
        self.colliders = []

        def group(n):
            while n in self.parents and self.parents[n].get("type") == "fixed":
                n = self.parents[n].find("parent").get("link")
            return n

        for link in self.root.findall("link"):
            name = link.get("name")
            self.fixed[name] = group(name)
            for index, c in enumerate(link.findall("collision")):
                g = c.find("geometry")
                m = g.find("mesh")
                if m is not None:
                    path = self.urdf.parent / m.get("filename")
                    v = np.asarray(trimesh.load(path, force="mesh").vertices, float) * np.fromstring(
                        m.get("scale", "1 1 1"), sep=" "
                    )
                elif g.find("box") is not None:
                    v = np.asarray(
                        trimesh.creation.box(extents=np.fromstring(g.find("box").get("size"), sep=" ")).vertices
                    )
                elif g.find("cylinder") is not None:
                    c0 = g.find("cylinder")
                    v = np.asarray(
                        trimesh.creation.cylinder(
                            radius=float(c0.get("radius")) / np.cos(np.pi / 64),
                            height=float(c0.get("length")),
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
                    raise GeometryViolation("Unsupported source robot collider: " + name)
                t = transform(c)
                v = v @ t[:3, :3].T + t[:3, 3]
                h = ConvexHull(v)
                v = v[h.vertices]
                self.colliders.append((name, index, v, face_planes(h.equations)))
        if not self.colliders:
            raise GeometryViolation("No source robot colliders")
        self.self_pairs = {}
        self.active_indices = {}
        for side in ("left", "right"):
            prefix = (active_prefixes or {}).get(side, side + "_")
            pairs = []
            self.active_indices[side] = np.asarray(
                [i for i, c in enumerate(self.colliders) if c[0].startswith(prefix)], dtype=int
            )
            for i, a in enumerate(self.colliders):
                for j in range(i + 1, len(self.colliders)):
                    b = self.colliders[j]
                    if not (a[0].startswith(prefix) or b[0].startswith(prefix)):
                        continue
                    if a[0] == b[0] or self.fixed[a[0]] == self.fixed[b[0]] or frozenset((a[0], b[0])) in self.filtered:
                        continue
                    pairs.append((i, j))
            self.self_pairs[side] = np.asarray(pairs, dtype=int).reshape(-1, 2)

    def poses(self, joints, base_pose):
        p = np.asarray(base_pose, float)
        t = np.eye(4)
        t[:3, 3] = p[:3]
        t[:3, :3] = Rotation.from_quat([*p[4:], p[3]]).as_matrix()
        cache = {"AGV_link": t}

        def pose(n):
            if n in cache:
                return cache[n]
            j = self.parents.get(n)
            if j is None:
                raise GeometryViolation("Disconnected source link: " + n)
            t = pose(j.find("parent").get("link")) @ transform(j)
            kind = j.get("type")
            motion = np.eye(4)
            if kind != "fixed":
                q = float(joints[j.get("name")])
                axis = np.fromstring(j.find("axis").get("xyz", "1 0 0"), sep=" ")
                if kind in ("revolute", "continuous"):
                    motion[:3, :3] = Rotation.from_rotvec(axis * q).as_matrix()
                elif kind == "prismatic":
                    motion[:3, 3] = axis * q
                else:
                    raise GeometryViolation("Unsupported source joint: " + kind)
            cache[n] = t @ motion
            return cache[n]

        for name, _, _, _ in self.colliders:
            pose(name)
        return cache

    @staticmethod
    def overlap(a, b, margin):
        if np.any(a["hi"] + 2 * margin < b["lo"]) or np.any(b["hi"] + 2 * margin < a["lo"]):
            return False
        # A separating face plane proves a Euclidean gap greater than 2*margin.
        # This cheap certificate avoids invoking LP for most nearby robot links.
        for first, second in ((a, b), (b, a)):
            # Test the most promising outward faces first. A complete dense face x
            # vertex matrix for the detailed wrist meshes needlessly evaluates millions
            # of products even when one supporting plane proves separation.
            centre = (second["lo"] + second["hi"]) / 2
            order = np.argsort(-(first["eq"][:, :3] @ centre + first["eq"][:, 3]))
            for begin in range(0, len(order), 16):
                eq = first["eq"][order[begin : begin + 16]]
                gap = (second["vertices"] @ eq[:, :3].T + eq[:, 3]).min(axis=0)
                if np.any(gap > 2 * margin + 1e-9):
                    return False
        eq = np.r_[a["eq"], b["eq"]]
        # SciPy forwards this backend option to HiGHS. Keep the task-local solver
        # single-threaded instead of repeatedly starting a machine-wide worker pool.
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message="Unrecognized options detected:.*threads", category=OptimizeWarning
            )
            result = linprog(
                np.zeros(3),
                A_ub=eq[:, :3],
                b_ub=-eq[:, 3] + margin,
                bounds=[(None, None)] * 3,
                method="highs",
                options={"threads": 1},
            )
        if result.status not in (0, 2):
            raise GeometryViolation("Indeterminate convex feasibility: " + result.message)
        return bool(result.success)

    @staticmethod
    def hull(name, vertices):
        v = np.asarray(vertices, float)
        h = ConvexHull(v)
        v = v[h.vertices]
        return dict(name=name, vertices=v, lo=v.min(0), hi=v.max(0), eq=face_planes(h.equations))

    def world(self, joints, base_pose):
        poses = self.poses(joints, base_pose)
        result = []
        for name, index, v, eq in self.colliders:
            t = poses[name]
            r = t[:3, :3]
            p = t[:3, 3]
            w = v @ r.T + p
            n = eq[:, :3] @ r.T
            result.append(
                dict(name=name, index=index, vertices=w, lo=w.min(0), hi=w.max(0), eq=np.c_[n, eq[:, 3] - n @ p])
            )
        return result, poses

    def clear(self, joints, base_pose, active_side, obstacles=(), allowed_pairs=(), carried=()):
        if active_side not in ("left", "right"):
            raise GeometryViolation("No declared active arm")
        world, poses = self.world(joints, base_pose)
        allowed = {frozenset(x) for x in allowed_pairs}
        lo = np.asarray([c["lo"] for c in world])
        hi = np.asarray([c["hi"] for c in world])
        pairs = self.self_pairs[active_side]
        possible = np.all(hi[pairs[:, 0]] + 2 * self.margin >= lo[pairs[:, 1]], axis=1) & np.all(
            hi[pairs[:, 1]] + 2 * self.margin >= lo[pairs[:, 0]], axis=1
        )
        for i, j in pairs[possible]:
            a, b = world[i], world[j]
            margin = getattr(self, "pair_margins", {}).get(frozenset((a["name"], b["name"])), self.margin)
            if self.overlap(a, b, margin):
                return False, dict(kind="robot_self_clearance", a=a["name"], b=b["name"], margin_m=margin)
        if len(obstacles):
            oi = self.active_indices[active_side]
            elo = np.asarray([c["lo"] for c in obstacles])
            ehi = np.asarray([c["hi"] for c in obstacles])
            possible = np.all(hi[oi, None, :] + 2 * self.margin >= elo[None, :, :], axis=2) & np.all(
                ehi[None, :, :] + 2 * self.margin >= lo[oi, None, :], axis=2
            )
            for ai, bi in np.argwhere(possible):
                a, b = world[oi[ai]], obstacles[bi]
                if frozenset((a["name"], b["name"])) in allowed:
                    continue
                margin = getattr(self, "pair_margins", {}).get(frozenset((a["name"], b["name"])), self.margin)
                if self.overlap(a, b, margin):
                    return False, dict(kind="scene_clearance", a=a["name"], b=b["name"], margin_m=margin)
        for body in carried:
            anchor = poses[body["anchor_link"]]
            local = body.get("_local_hull")
            if local is None:
                local = self.hull(body["name"], body["vertices_local"])
                body["_local_hull"] = local
            r = anchor[:3, :3]
            p = anchor[:3, 3]
            v = local["vertices"] @ r.T + p
            n = local["eq"][:, :3] @ r.T
            item = dict(name=body["name"], vertices=v, lo=v.min(0), hi=v.max(0), eq=np.c_[n, local["eq"][:, 3] - n @ p])
            minimum = body.get("minimum_bottom_z")
            if minimum is not None:
                if not np.isfinite(minimum):
                    raise GeometryViolation("Finite carried-object height floor required")
                if item["lo"][2] < minimum:
                    return False, dict(
                        kind="carried_object_airborne_clearance",
                        a=body["name"],
                        bottom_z=float(item["lo"][2]),
                        minimum_bottom_z=float(minimum),
                    )
            for robot in world:
                if frozenset((robot["name"], body["name"])) in allowed:
                    continue
                if self.overlap(robot, item, self.margin):
                    return False, dict(
                        kind="carried_object_robot_clearance", a=body["name"], b=robot["name"], margin_m=self.margin
                    )
            for obstacle in obstacles:
                if frozenset((body["name"], obstacle["name"])) in allowed:
                    continue
                label = obstacle.get("label", obstacle["name"].split("/")[0])
                support = body.get("support_contacts", {}).get(
                    obstacle["name"], body.get("support_contacts", {}).get(label)
                )
                if (
                    support is not None
                    and support["initial_bottom_z"] - 0.0005 <= item["lo"][2] <= support["until_bottom_z"]
                    and np.linalg.norm(v.mean(0)[:2] - np.asarray(support["initial_center_xy"])) <= 0.002
                ):
                    continue
                if self.overlap(item, obstacle, self.margin):
                    return False, dict(
                        kind="carried_object_scene_clearance", a=body["name"], b=obstacle["name"], margin_m=self.margin
                    )
        return True, None

    def certify_segment(self, q0, q1, base_pose, active_side, obstacles=(), allowed_pairs=(), carried=()):
        """Linear motor segment; sample spacing bounds each link's travel by margin/2.

        The 1.5m lever bound exceeds this G1-D's arm reach. The expanded halfspaces
        contain Euclidean margins, so the displacement bound covers between samples.
        Objects in `obstacles` must be stationary for this certificate to apply.
        Native measured tracking/collision still has to be checked during execution.
        """
        prefixes = getattr(self, "active_prefixes", {}).get(active_side, active_side + "_")
        names = [name for name in q0 if name.startswith(prefixes) or q1[name] != q0[name]]
        # Count every moving native axis, including column-assisted rack motion.
        travel = 0.0
        for name in names:
            if name.startswith(prefixes):
                lever = 1.5 if name.startswith(active_side + "_") else 0.3
            else:
                body_types = {joint.get("name"): joint.get("type") for joint in self.root.findall("joint")}
                lever = 1.0 if body_types.get(name) == "prismatic" else 1.5
            travel += lever * abs(q1[name] - q0[name])
        count = max(1, int(np.ceil(travel / (self.margin / 2))))
        for u in np.linspace(0, 1, count + 1):
            q = {k: q0[k] + u * (q1[k] - q0[k]) for k in q0}
            ok, why = self.clear(q, base_pose, active_side, obstacles, allowed_pairs, carried)
            if not ok:
                return False, dict(u=float(u), samples=count + 1, **why)
        return True, dict(samples=count + 1, displacement_bound_m=travel / count)
