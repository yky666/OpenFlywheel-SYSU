"""Conservative URDF convex geometry for fixed-base desktop planning.

All arm links are screened against the other arm, torso and chassis, using the
same explicit collision filter contract as the native robot. Moving pairs are
checked with expanded convex halfspaces, not only bounding boxes. This is a
planning gate; native contact telemetry remains the final safety authority.
"""

from itertools import groupby
import json
import os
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


def support_contact_allowed(body, support, current_pose=None):
    """Evaluate the original support bounds in its moving body's reference frame."""
    if not support:
        return False
    vertices = body["vertices"]
    if current_pose is not None and "reference_pose_wxyz" in support:
        reference = np.asarray(support["reference_pose_wxyz"], float)
        current = np.asarray(current_pose, float)
        initial_rotation = Rotation.from_quat(np.r_[reference[4:], reference[3]])
        current_rotation = Rotation.from_quat(np.r_[current[4:], current[3]])
        vertices = initial_rotation.apply(current_rotation.inv().apply(vertices - current[:3])) + reference[:3]
    return bool(
        support["initial_bottom_z"] - 0.0005 <= vertices[:, 2].min() <= support["until_bottom_z"]
        and np.linalg.norm(vertices.mean(0)[:2] - support["initial_center_xy"]) <= 0.002
    )


class RobotGeometry:
    def __init__(self, urdf, margin=0.003, physics_contract=None):
        self.urdf = Path(urdf)
        self.margin = float(margin)
        self.wrist_margin = self.margin
        if self.urdf.stem == "g1d_dex1":
            requested = float(os.environ.get("DEX1_WRIST_CLEARANCE_M", str(self.margin)))
            if not np.isfinite(requested) or requested <= 0:
                raise GeometryViolation("Invalid registered wrist clearance")
            self.wrist_margin = min(self.margin, requested)
        self.wrist_pairs = {
            frozenset((side + "_wrist_roll_link", side + "_wrist_yaw_link")) for side in ("left", "right")
        }
        self.root = ET.parse(urdf).getroot()
        self.parents = {j.find("child").get("link"): j for j in self.root.findall("joint")}
        contract = (
            physics_contract
            if physics_contract is not None
            else json.loads((self.urdf.parent / "physics_contract.json").read_text())
        )
        self.grasp_sensor_margin = min(self.margin, float(contract.get("grasp_sensor_margin_m", self.margin)))
        if not np.isfinite(self.grasp_sensor_margin) or not 0 <= self.grasp_sensor_margin <= self.margin:
            raise GeometryViolation("Invalid grasp sensor clearance")
        links = {link.get("name") for link in self.root.findall("link")}
        self.grasp_sensor_gels = {
            name: name.replace("_sensor_link", "_gel_link")
            for name in links
            if "_aurora_" in name
            and name.endswith("_sensor_link")
            and name.replace("_sensor_link", "_gel_link") in links
        }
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
            prefix = side + "_"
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

    def world(self, joints, base_pose, only_names=None):
        poses = self.poses(joints, base_pose)
        result = []
        cache = getattr(self, "_world_cache", {})
        for name, colliders in groupby(self.colliders, key=lambda collider: collider[0]):
            if only_names is not None and name not in only_names:
                continue
            t = poses[name]
            previous = cache.get(name)
            if previous is not None and np.array_equal(previous[0], t):
                result.extend(previous[1])
                continue
            r = t[:3, :3]
            p = t[:3, 3]
            transformed = []
            for _, index, v, eq in colliders:
                w = v @ r.T + p
                n = eq[:, :3] @ r.T
                transformed.append(
                    dict(name=name, index=index, vertices=w, lo=w.min(0), hi=w.max(0), eq=np.c_[n, eq[:, 3] - n @ p])
                )
            # Exact transform equality only. Keep one pose per link so moving
            # trajectories cannot grow the cache with every sampled state.
            cache[name] = (t.copy(), transformed)
            result.extend(transformed)
        self._world_cache = cache
        return result, poses

    def scene_pair_margin(self, robot_name, object_name, allowed):
        gel = getattr(self, "grasp_sensor_gels", {}).get(robot_name)
        if gel is not None and frozenset((gel, object_name)) in allowed:
            return self.grasp_sensor_margin
        return self.margin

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
            margin = self.wrist_margin if frozenset((a["name"], b["name"])) in self.wrist_pairs else self.margin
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
                margin = self.scene_pair_margin(a["name"], b["name"], allowed)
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
            for robot in world:
                if frozenset((robot["name"], body["name"])) in allowed:
                    continue
                margin = self.scene_pair_margin(robot["name"], body["name"], allowed)
                if self.overlap(robot, item, margin):
                    return False, dict(
                        kind="carried_object_robot_clearance", a=body["name"], b=robot["name"], margin_m=margin
                    )
            for obstacle in obstacles:
                label = obstacle.get("label", obstacle["name"].split("/")[0])
                support = body.get("support_contacts", {}).get(
                    obstacle["name"], body.get("support_contacts", {}).get(label)
                )
                if support_contact_allowed(item, support):
                    continue
                if self.overlap(item, obstacle, self.margin):
                    return False, dict(
                        kind="carried_object_scene_clearance", a=body["name"], b=obstacle["name"], margin_m=self.margin
                    )
        return True, None

    def sweep_margin(self, joints, base_pose, obstacles, allowed, carried, travel):
        sensors = getattr(self, "grasp_sensor_gels", {})
        fine_margin = getattr(self, "grasp_sensor_margin", self.margin)
        if not allowed or not sensors or fine_margin >= self.margin:
            return self.margin
        world, poses = self.world(joints, base_pose)
        targets = [(item, travel) for item in obstacles]
        for body in carried:
            anchor = poses[body["anchor_link"]]
            vertices = np.asarray(body["vertices_local"]) @ anchor[:3, :3].T + anchor[:3, 3]
            targets.append((dict(name=body["name"], lo=vertices.min(0), hi=vertices.max(0)), 2 * travel))
        for robot in world:
            gel = sensors.get(robot["name"])
            if gel is None:
                continue
            for target, displacement in targets:
                if frozenset((gel, target["name"])) not in allowed:
                    continue
                # A separated initial AABB, enlarged by the complete relative
                # displacement bound, proves this pair stays clear for the leg.
                padding = 2 * self.margin + displacement
                if np.all(robot["hi"] + padding >= target["lo"]) and np.all(target["hi"] + padding >= robot["lo"]):
                    return fine_margin
        return self.margin

    def grasp_sensor_clear(self, joints, base_pose, active_side, obstacles, allowed_pairs, carried):
        """Check exactly the pairs whose smaller clearance needs finer sampling."""
        allowed = {frozenset(pair) for pair in allowed_pairs}
        sensors, poses = self.world(joints, base_pose, only_names=self.grasp_sensor_gels)
        targets = [(item, False) for item in obstacles]
        for body in carried:
            anchor = poses[body["anchor_link"]]
            vertices = np.asarray(body["vertices_local"]) @ anchor[:3, :3].T + anchor[:3, 3]
            targets.append((self.hull(body["name"], vertices), True))
        for sensor in sensors:
            gel = self.grasp_sensor_gels[sensor["name"]]
            for target, is_carried in targets:
                if not is_carried and not sensor["name"].startswith(active_side + "_"):
                    continue
                if frozenset((gel, target["name"])) not in allowed:
                    continue
                if self.overlap(sensor, target, self.grasp_sensor_margin):
                    if is_carried:
                        return False, dict(
                            kind="carried_object_robot_clearance",
                            a=target["name"],
                            b=sensor["name"],
                            margin_m=self.grasp_sensor_margin,
                        )
                    return False, dict(
                        kind="scene_clearance", a=sensor["name"], b=target["name"], margin_m=self.grasp_sensor_margin
                    )
        return True, None

    def certify_segment(self, q0, q1, base_pose, active_side, obstacles=(), allowed_pairs=(), carried=()):
        """Certify source-clearance pairs and fine sensor pairs at their own spacing.

        The 1.5m lever bound exceeds this G1-D's arm reach. The expanded halfspaces
        contain Euclidean margins, so the displacement bound covers between samples.
        Objects in `obstacles` must be stationary for this certificate to apply.
        Native measured tracking/collision still has to be checked during execution.
        """
        names = [n for n in q0 if n.startswith(active_side + "_")]
        travel = 1.5 * sum(abs(q1[n] - q0[n]) for n in names)
        for joint in self.root.findall("joint"):
            name = joint.get("name")
            if name in names or name not in q0 or name not in q1:
                continue
            change = abs(q1[name] - q0[name])
            if joint.get("type") == "prismatic":
                travel += change
            elif name in {"Yaw_Joint", "torso_Joint"}:
                travel += 1.5 * change
        allowed = {frozenset(pair) for pair in allowed_pairs}
        coarse_margin = min(self.margin, getattr(self, "wrist_margin", self.margin))
        margin = min(coarse_margin, self.sweep_margin(q0, base_pose, obstacles, allowed, carried, travel))
        coarse_count = max(1, int(np.ceil(travel / (coarse_margin / 2))))
        fine_count = max(1, int(np.ceil(travel / (margin / 2))))
        for u in np.linspace(0, 1, coarse_count + 1):
            q = {k: q0[k] + u * (q1[k] - q0[k]) for k in q0}
            ok, why = self.clear(q, base_pose, active_side, obstacles, allowed_pairs, carried)
            if not ok:
                return False, dict(u=float(u), samples=coarse_count + 1, **why)
        if margin < coarse_margin:
            for u in np.linspace(0, 1, fine_count + 1):
                q = {k: q0[k] + u * (q1[k] - q0[k]) for k in q0}
                ok, why = self.grasp_sensor_clear(q, base_pose, active_side, obstacles, allowed_pairs, carried)
                if not ok:
                    return False, dict(u=float(u), samples=fine_count + 1, **why)
        return True, dict(
            samples=fine_count + 1,
            full_geometry_samples=coarse_count + 1,
            grasp_sensor_samples=fine_count + 1 if margin < coarse_margin else 0,
            displacement_bound_m=travel / fine_count,
            sampling_margin_m=margin,
        )
