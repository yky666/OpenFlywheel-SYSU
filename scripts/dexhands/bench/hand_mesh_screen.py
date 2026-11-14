"""Source hand collision hulls for precontact proposals; native checks remain final."""

from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation
import trimesh

from scripts.g1d.unscrew_runtime.kinematics import Chain
from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry


def native_table(expert):
    import omni.usd
    from pxr import Gf, UsdGeom, UsdPhysics

    stage = omni.usd.get_context().get_stage()
    meshes = []
    paths = []
    origin = np.asarray(expert.env.scene_manager.env_origins[0].detach().cpu())
    transforms = UsdGeom.XformCache()
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if "/env_0/" not in path or not path.endswith("/Table/Colliders/top"):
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
            raise ValueError("Unrecognized native tabletop collision primitive: " + path)
        transform = transforms.GetLocalToWorldTransform(prim)
        meshes.extend([np.asarray(transform.Transform(Gf.Vec3d(*point)), float) - origin for point in points])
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

    def clear(self, point, rotation, proposal, obstacles, allowed_label=None, reach=None):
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
                if obstacle["name"] == allowed_label and digit in ["thumb", "index"]:
                    continue
                if RobotGeometry.overlap(body, obstacle, 0.003):
                    return False, dict(hand_link=name, obstacle=obstacle["name"], margin_m=0.003)
        return True, None


def object_hull(expert, label):
    centre, rotation, extent, _, _ = expert.object(label)
    points = np.array(
        [
            [x, y, z]
            for x in [-extent[0] / 2, extent[0] / 2]
            for y in [-extent[1] / 2, extent[1] / 2]
            for z in [-extent[2] / 2, extent[2] / 2]
        ]
    )
    return RobotGeometry.hull(label, rotation.apply(points) + centre)
