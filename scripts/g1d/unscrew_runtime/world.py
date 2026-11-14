"""Read the current native reset and source geometry; never writes object poses."""

import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from scripts.g1d.unscrew_runtime.tabletop_room_clearance import original_floor_path


def capture(env):
    import omni.usd
    from pxr import Gf, UsdGeom, UsdPhysics

    from scripts.g1d import scripted_demo as demo

    stage = omni.usd.get_context().get_stage()
    lm = env.scene_manager.layout_manager
    obj = lm.get_scene_object(0, lm.get_instance_name(0, "bottle"))
    pose = demo.as_np(obj.body_view.get_transforms()).reshape(4, 7)
    origin = demo.as_np(env.scene_manager.env_origins[0])
    native = {n: np.r_[v[:3] - origin, v[6], v[3:6]] for n, v in zip(obj.names, pose)}
    zone_pos, zone_quat = lm.get_instance_pose(0, label="cap_zone")
    zone = np.r_[demo.as_np(zone_pos), demo.as_np(zone_quat)]
    table = float(env.unscrew_table_top)
    cache = UsdGeom.XformCache()
    body_points, colliders = {}, []
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if "/robot" in path or "/envs/env_" in path and "/envs/env_0/" not in path:
            continue
        collision = (
            prim.HasAPI(UsdPhysics.CollisionAPI)
            and UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get() is not False
        )
        is_target = path.startswith(obj.usd_prim_path + "/")
        visible = is_target and prim.IsA(UsdGeom.Mesh) and "/collision/" not in path
        if not collision and not visible:
            continue
        # CollisionAPI may also be authored on a container Xform. Its actual
        # geometric descendants are visited separately; the container has no hull.
        if collision and not prim.IsA(UsdGeom.Boundable):
            continue
        if prim.IsA(UsdGeom.Mesh):
            points = UsdGeom.Mesh(prim).GetPointsAttr().Get()
            if points is None:
                raise ValueError("Source mesh has no points: " + path)
        elif prim.IsA(UsdGeom.Cube):
            s = float(UsdGeom.Cube(prim).GetSizeAttr().Get()) / 2
            points = [[x, y, z] for x in (-s, s) for y in (-s, s) for z in (-s, s)]
        elif prim.IsA(UsdGeom.Cylinder):
            c = UsdGeom.Cylinder(prim)
            r, h = float(c.GetRadiusAttr().Get()) / np.cos(np.pi / 64), float(c.GetHeightAttr().Get()) / 2
            points = [
                [r * np.cos(t), r * np.sin(t), z]
                for t in np.linspace(0, 2 * np.pi, 64, endpoint=False)
                for z in (-h, h)
            ]
            axis = c.GetAxisAttr().Get()
            if axis != "Z":
                points = np.asarray(points)[:, [2, 0, 1] if axis == "X" else [0, 2, 1]]
        else:
            raise ValueError("Unsupported collision shape: " + path)
        xf = cache.GetLocalToWorldTransform(prim)
        ancestor = prim
        while ancestor and not ancestor.IsPseudoRoot() and not ancestor.HasAPI(UsdPhysics.RigidBodyAPI):
            ancestor = ancestor.GetParent()
        name = ancestor.GetName() if ancestor and not ancestor.IsPseudoRoot() else None
        if is_target:
            if name not in native:
                raise ValueError("Unbound native target body: " + path)
            inv = cache.GetLocalToWorldTransform(ancestor).GetInverse()
            local = np.array([list(inv.Transform(xf.Transform(Gf.Vec3d(*v)))) for v in points])
            body_points.setdefault(name, []).extend(local.tolist())
            body_pose = native[name]
            rot = Rotation.from_quat(body_pose[[4, 5, 6, 3]])
            world = rot.apply(local) + body_pose[:3]
            label = name
        else:
            world = np.array([list(xf.Transform(Gf.Vec3d(*v))) for v in points]) - origin
            local, body_pose = world, None
            label = "cap_zone" if "rsr_target_mat" in path else "room"
        if collision:
            _, singular, vh = np.linalg.svd(world - world.mean(0), full_matrices=False)
            if singular[-1] < 1e-9:
                world = np.r_[world + vh[-1] * 5e-7, world - vh[-1] * 5e-7]
                if is_target:
                    local = np.r_[local + vh[-1] * 5e-7, local - vh[-1] * 5e-7]
            keep = ConvexHull(world).vertices
            colliders.append(
                dict(
                    name=label + path,
                    intentional_floor=label == "room" and original_floor_path(path, env.unscrew_scene_id),
                    label=label,
                    native_body=name if is_target else None,
                    vertices=world[keep].tolist(),
                    vertices_body_local=local[keep].tolist(),
                    reference_pose=body_pose.tolist() if is_target else zone.tolist(),
                )
            )
    for name in ("bottle", "cap"):
        if len(body_points.get(name, [])) < 8:
            raise ValueError("Missing complete geometry for " + name)
    from .robot import SafeRobot

    key = SafeRobot(env).arms[0].key
    reference_joints = dict(zip(key.joint_names, demo.as_np(key.data.joint_pos[0]).tolist()))
    return dict(
        reference_robot_joints=reference_joints,
        scene=env.unscrew_scene,
        table_top_m=table,
        physics_override=0,
        env_cfg_type=env.unscrew_config,
        platform_scene=env.unscrew_scene_id,
        colliders=colliders,
        body_geometry={
            n: dict(points_body_local=np.unique(v, axis=0).tolist(), reference_pose=native[n].tolist())
            for n, v in body_points.items()
        },
    )
