"""Whole-robot room clearance, including the stationary base and body links."""

import numpy as np

FLOORS = ("room/Scene/Background/Colliders/floor",)
WHEELS = ("Left_Wheel_Link", "RIght_Wheel_Link")


def original_floor_path(path, scene_id):
    """Recognize only the registered background floor; keep the same wheel support gate."""
    return path.endswith("/Background/Colliders/floor") or (
        scene_id == "real_scene4_school"
        and any(
            f"/Rooms/{name}/" in path
            for name in ("real_scene4", "real_scene4_preview_recovered", "real_scene4_roborsr_current")
        )
        and path.endswith("/Background/Floor")
    )


def measured_robot_meshes(geometry, link_poses):
    """Use native poses; only unmeasured fixed children may inherit a transform."""
    from scipy.spatial.transform import Rotation

    from scripts.g1d.unscrew_runtime.dex_sweep import transform

    poses = {}
    for name, pose in link_poses.items():
        p = np.asarray(pose, float)
        if p.shape != (7,) or not np.isfinite(p).all():
            raise ValueError("Invalid native mesh pose")
        m = np.eye(4)
        m[:3, :3] = Rotation.from_quat(p[[4, 5, 6, 3]]).as_matrix()
        m[:3, 3] = p[:3]
        poses[name] = m

    def resolve(name):
        if name not in poses:
            joint = geometry.parents.get(name)
            if joint is None or joint.get("type") != "fixed":
                raise ValueError("Missing native active link pose: " + name)
            poses[name] = resolve(joint.find("parent").get("link")) @ transform(joint)
        return poses[name]

    result = []
    for name, index, v, eq in geometry.colliders:
        t = resolve(name)
        r = t[:3, :3]
        p = t[:3, 3]
        w = v @ r.T + p
        n = eq[:, :3] @ r.T
        result.append(dict(name=name, index=index, vertices=w, lo=w.min(0), hi=w.max(0), eq=np.c_[n, eq[:, 3] - n @ p]))
    return result


class RoomClearance:
    def __init__(self, geometry, colliders, floors=None):
        self.geometry = geometry
        if floors is None:
            floors = [c["name"] for c in colliders if c.get("intentional_floor", False)]
        self.floors = set(floors)
        self.obstacles = [geometry.hull(c["name"], c["vertices"]) for c in colliders if c["label"] == "room"]
        if not self.obstacles:
            raise ValueError("No source room colliders")
        self.lo = np.asarray([c["lo"] for c in self.obstacles])
        self.hi = np.asarray([c["hi"] for c in self.obstacles])

    def check(self, robot):
        lo = np.asarray([c["lo"] for c in robot])
        hi = np.asarray([c["hi"] for c in robot])
        margin = self.geometry.margin
        possible = np.all(hi[:, None, :] + 2 * margin >= self.lo[None, :, :], axis=2) & np.all(
            self.hi[None, :, :] + 2 * margin >= lo[:, None, :], axis=2
        )
        forbidden = []
        supports = []
        for ri, oi in np.argwhere(possible):
            link, item = robot[ri], self.obstacles[oi]
            if item["name"] in self.floors and link["name"] in WHEELS and link["lo"][2] >= item["hi"][2] - 0.003:
                supports.append([link["name"], item["name"]])
                continue
            if self.geometry.overlap(link, item, margin):
                forbidden.append(
                    dict(
                        link=link["name"],
                        obstacle=item["name"],
                        actual_solid_overlap=self.geometry.overlap(link, item, 0.0),
                    )
                )
        return dict(passed=not forbidden, forbidden=forbidden, intentional_wheel_floor_support=supports)
