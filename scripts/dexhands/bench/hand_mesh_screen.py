"""Source hand collision hulls for precontact proposals; native checks remain final."""

from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation
import trimesh

from scripts.g1d.unscrew_runtime.kinematics import Chain
from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry


def source_tabletop(path, points, table_height=None):
    """Recognize enabled room worktops by registered height and source geometry."""
    if "/env_0/" not in path or "/Rooms/" not in path:
        return False
    if path.endswith("/Table/Colliders/top"):
        return True
    if table_height is None or not any(group in path for group in ("/Table/", "/Counter/")):
        return False
    vertices = np.asarray(points, float)
    if vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 4 or not np.isfinite(vertices).all():
        return False
    extent = np.ptp(vertices, axis=0)
    return bool(
        np.isfinite(table_height)
        and abs(vertices[:, 2].max() - table_height) <= 0.002
        and extent[:2].min() >= 0.15
        and extent[:2].max() >= 0.3
    )


def native_table(expert):
    import omni.usd
    from pxr import Gf, UsdGeom, UsdPhysics

    stage = omni.usd.get_context().get_stage()
    meshes = []
    paths = []
    origin = np.asarray(expert.env.scene_manager.env_origins[0].detach().cpu())
    transforms = UsdGeom.XformCache()
    scene = getattr(expert.env, "folder_scene", getattr(expert.env, "phone_scene", {}))
    table_height = scene.get("table_top_m", getattr(expert.env, "unscrew_table_top", getattr(expert, "table", None)))
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if "/env_0/" not in path or "/Rooms/" not in path:
            continue
        if (
            not prim.HasAPI(UsdPhysics.CollisionAPI)
            or not UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get()
        ):
            continue
        if prim.IsA(UsdGeom.Mesh):
            points = np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get(), float)
        elif prim.IsA(UsdGeom.Cube):
            half = float(UsdGeom.Cube(prim).GetSizeAttr().Get()) / 2
            points = np.array([[x, y, z] for x in [-half, half] for y in [-half, half] for z in [-half, half]])
        else:
            if path.endswith("/Table/Colliders/top"):
                raise ValueError("Unrecognized native tabletop collision primitive: " + path)
            continue
        transform = transforms.GetLocalToWorldTransform(prim)
        world = np.asarray([np.asarray(transform.Transform(Gf.Vec3d(*point)), float) - origin for point in points])
        if source_tabletop(path, world, table_height):
            meshes.extend(world)
            paths.append(path)
    if not meshes:
        raise ValueError("Native source tabletop collider not found")
    return RobotGeometry.hull("native_table", np.asarray(meshes)), paths


class HandMeshScreen:
    def __init__(self, urdf, hand):
        urdf = Path(urdf)
        root = ET.parse(urdf).getroot()
        parents = {j.find("child").get("link"): j for j in root.findall("joint")}
        self.joints = hand["joints"]
        self.bodies = []
        prefix = "l_" if hand["root"].startswith("l_") else "r_"
        for link in root.findall("link"):
            name = link.get("name")
            if not name.startswith(prefix):
                continue
            digit = next(
                (d for d in ["thumb", "index", "middle", "ring", "pinky"] if name.startswith(prefix + d + "_")), None
            )
            if digit == "pinky":
                digit = "little"
            node = name
            names = []
            while node != hand["root"]:
                joint = parents[node]
                if joint.get("name") in self.joints:
                    names.append(joint.get("name"))
                node = joint.find("parent").get("link")
            names = [n for n in self.joints if n in names]
            chain = Chain(urdf, hand["root"], name, names)
            indices = [self.joints.index(n) for n in names]
            for collision in link.findall("collision"):
                mesh = collision.find("geometry/mesh")
                if mesh is None:
                    raise ValueError("Unsupported registered hand collider")
                points = np.asarray(trimesh.load(urdf.parent / mesh.get("filename"), force="mesh").vertices, float)
                scale = np.fromstring(mesh.get("scale", "1 1 1"), sep=" ")
                points = points * scale
                origin = collision.find("origin")
                if origin is not None:
                    points = Rotation.from_euler("xyz", np.fromstring(origin.get("rpy", "0 0 0"), sep=" ")).apply(
                        points
                    ) + np.fromstring(origin.get("xyz", "0 0 0"), sep=" ")
                self.bodies.append((name, digit, chain, indices, RobotGeometry.hull(name, points)))

    def clear(
        self, point, rotation, proposal, obstacles, allowed_label=None, reach=None, allowed_digits=("thumb", "index")
    ):
        q = np.asarray(proposal["positions_rad"])
        root = np.asarray(point) - rotation.apply(proposal["pinch_midpoint_hand_frame_m"] if reach is None else reach)
        for name, digit, chain, indices, local in self.bodies:
            pose = chain.fk(q[indices])
            r = rotation.as_matrix() @ pose[:3, :3]
            p = root + rotation.apply(pose[:3, 3])
            vertices = local["vertices"] @ r.T + p
            normal = local["eq"][:, :3] @ r.T
            body = dict(
                name=name,
                vertices=vertices,
                lo=vertices.min(0),
                hi=vertices.max(0),
                eq=np.c_[normal, local["eq"][:, 3] - normal @ p],
            )
            for obstacle in obstacles:
                if obstacle["name"] == allowed_label and digit in allowed_digits:
                    continue
                margin = getattr(self, "pair_margins", {}).get(frozenset((name, obstacle["name"])), 0.003)
                if RobotGeometry.overlap(body, obstacle, margin):
                    return False, dict(hand_link=name, obstacle=obstacle["name"], margin_m=margin)
        return True, None


def object_hull(expert, label, separate=False):
    import omni.usd
    from pxr import Gf, Usd, UsdGeom, UsdPhysics

    lm = expert.layout
    obj = lm.get_scene_object(0, lm.get_instance_name(0, label))
    stage = omni.usd.get_context().get_stage()
    root = stage.GetPrimAtPath(obj.usd_prim_path)
    transforms = UsdGeom.XformCache()
    root_world = transforms.GetLocalToWorldTransform(root)
    inverse_root = root_world.GetInverse()
    scale = np.asarray(Gf.Transform(root_world).GetScale(), float)
    native_p, native_q = lm.get_instance_pose(0, label=label)
    from scripts.g1d.scripted_demo import as_np, from_wxyz

    native_p = as_np(native_p).reshape(3)
    native_r = from_wxyz(as_np(native_q).reshape(4))
    vertices, pieces = [], []
    for prim in Usd.PrimRange(root, Usd.TraverseInstanceProxies()):
        if (
            not prim.HasAPI(UsdPhysics.CollisionAPI)
            or not UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get()
        ):
            continue
        if prim.IsA(UsdGeom.Mesh):
            points = UsdGeom.Mesh(prim).GetPointsAttr().Get()
        elif prim.IsA(UsdGeom.Cube):
            half = float(UsdGeom.Cube(prim).GetSizeAttr().Get()) / 2
            points = [[x, y, z] for x in [-half, half] for y in [-half, half] for z in [-half, half]]
        else:
            continue
        transform = transforms.GetLocalToWorldTransform(prim)
        piece = [
            native_p
            + native_r.apply(np.asarray(inverse_root.Transform(transform.Transform(Gf.Vec3d(*point))), float) * scale)
            for point in points
        ]
        vertices.extend(piece)
        if separate:
            pieces.append(RobotGeometry.hull(label, np.asarray(piece)))
    if not vertices:
        raise ValueError("No original native collider geometry for " + label)
    return pieces if separate else RobotGeometry.hull(label, np.asarray(vertices))
