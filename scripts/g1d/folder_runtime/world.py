"""Capture current room and task collision hulls from the native USD stage."""

import numpy as np
from scipy.spatial import ConvexHull

from scripts.g1d import scripted_demo as demo
from scripts.g1d.unscrew_runtime.tabletop_room_clearance import original_floor_path


def capture(env, labels=("folder", "folder_home"), scene=None):
    scene = env.folder_scene if scene is None else scene
    import omni.usd
    from pxr import Gf, UsdGeom, UsdPhysics

    stage = omni.usd.get_context().get_stage()
    lm = env.scene_manager.layout_manager
    objects = {label: lm.get_scene_object(0, lm.get_instance_name(0, label)) for label in labels}
    roots = {label: obj.usd_prim_path for label, obj in objects.items()}
    poses = {}
    for label in labels:
        p, q = lm.get_instance_pose(0, label=label)
        poses[label] = np.r_[demo.as_np(p), demo.as_np(q)]
    origin = demo.as_np(env.scene_manager.env_origins[0])
    cache = UsdGeom.XformCache()
    colliders = []
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if "/robot" in path.lower() or ("/envs/env_" in path and "/envs/env_0/" not in path):
            continue
        if not prim.HasAPI(UsdPhysics.CollisionAPI) or not prim.IsA(UsdGeom.Boundable):
            continue
        if UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get() is False:
            continue
        if prim.IsA(UsdGeom.Mesh):
            points = UsdGeom.Mesh(prim).GetPointsAttr().Get()
        elif prim.IsA(UsdGeom.Cube):
            s = float(UsdGeom.Cube(prim).GetSizeAttr().Get()) / 2
            points = [[x, y, z] for x in (-s, s) for y in (-s, s) for z in (-s, s)]
        elif prim.IsA(UsdGeom.Cylinder):
            cylinder = UsdGeom.Cylinder(prim)
            r = float(cylinder.GetRadiusAttr().Get()) / np.cos(np.pi / 64)
            h = float(cylinder.GetHeightAttr().Get()) / 2
            points = np.array(
                [
                    [r * np.cos(t), r * np.sin(t), z]
                    for t in np.linspace(0, 2 * np.pi, 64, endpoint=False)
                    for z in (-h, h)
                ]
            )
            axis = cylinder.GetAxisAttr().Get()
            if axis != "Z":
                points = points[:, [2, 0, 1] if axis == "X" else [0, 2, 1]]
        else:
            raise ValueError("Unsupported native collider: " + path)
        if points is None or len(points) < 4:
            raise ValueError("Incomplete native collider geometry: " + path)
        xf = cache.GetLocalToWorldTransform(prim)
        world = np.array([list(xf.Transform(Gf.Vec3d(*v))) for v in points]) - origin
        _, singular, vh = np.linalg.svd(world - world.mean(0), full_matrices=False)
        if singular[-1] < 1e-9:
            world = np.r_[world + vh[-1] * 5e-7, world - vh[-1] * 5e-7]
        label = next((label for label, root in roots.items() if path == root or path.startswith(root + "/")), "room")
        colliders.append(
            dict(
                name=label + path,
                label=label,
                vertices=world[ConvexHull(world).vertices].tolist(),
                intentional_floor=label == "room" and original_floor_path(path, scene["scene"]),
            )
        )
    if not colliders or any(not any(c["label"] == label for c in colliders) for label in labels):
        raise ValueError("Native task/room geometry missing")
    return dict(
        platform_scene=scene["scene"],
        env_cfg_type=scene["env_cfg"],
        table_top_m=scene["table_top_m"],
        colliders=colliders,
    ), dict(objects={k: v.tolist() for k, v in poses.items()})
