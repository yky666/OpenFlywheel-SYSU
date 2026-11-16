"""Record each active fingertip collision hull and its measured rigid-link pose."""

import json

import numpy as np
from pxr import Usd, UsdGeom
from scipy.spatial import ConvexHull


class ContactProbe:
    def __init__(self, env, dest):
        self.dest = dest
        self.poses = []
        self.links = []
        stage = env.grasp.view(0)[1].stage
        cache = UsdGeom.XformCache()
        hulls = []
        expected = {h["key"].body_names[i] for h in env.grasp.hands for i in h["tips"]}
        for prim in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
            path = str(prim.GetPath())
            if not prim.IsA(UsdGeom.Mesh) or "/collisions" not in path:
                continue
            body = prim
            while body and body.GetName() not in expected:
                body = body.GetParent()
            if not body:
                continue
            name = body.GetName()
            key = next((h["key"] for h in env.grasp.hands if name in h["key"].body_names), None)
            if key is None:
                continue
            transform = np.asarray(
                cache.GetLocalToWorldTransform(prim) * cache.GetLocalToWorldTransform(body).GetInverse()
            )
            points = np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get(), dtype=float)
            vertices = points @ transform[:3, :3] + transform[3, :3]
            hull = ConvexHull(vertices)
            hulls.append(
                dict(path=path, body=name, vertices=vertices[hull.vertices].tolist(), equations=hull.equations.tolist())
            )
            self.links.append((key, key.body_names.index(name)))
        bodies = {h["body"] for h in hulls}
        if bodies != expected:
            raise RuntimeError(f"Expected four registered gel links, recorded {len(bodies)}")
        (dest / "live_hulls.json").write_text(json.dumps(hulls))

    def record(self):
        self.poses.append(
            np.asarray([key.data.body_link_pose_w[0, index].detach().cpu().numpy().copy() for key, index in self.links])
        )

    def save(self):
        np.save(self.dest / "finger_poses.npy", np.asarray(self.poses))
