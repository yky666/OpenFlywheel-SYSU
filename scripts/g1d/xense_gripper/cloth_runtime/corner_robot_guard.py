"""Whole-arm checks using the registered Aurora collision model and filters."""

from types import SimpleNamespace

import numpy as np

from scripts.g1d.unscrew_runtime.robot import source_geometry

from . import model


class RobotCollisionGuard:
    def __init__(self, kinematics, root, profile, geometry=None):
        self.kinematics = kinematics
        self.table = float(profile["table_height_m"])
        self.bounds = np.asarray(profile["table_bounds_xy_m"])
        self.geometry = (
            geometry
            if geometry is not None
            else source_geometry(SimpleNamespace(asset_name=model.asset_name()), margin=0.0001)
        )
        self.pairs = np.unique(np.concatenate(list(self.geometry.self_pairs.values())), axis=0)
        rotation = kinematics.ROOT[:3, :3]
        from scipy.spatial.transform import Rotation

        self.base = np.r_[kinematics.ROOT[:3, 3], Rotation.from_matrix(rotation).as_quat()[[3, 0, 1, 2]]]
        xmin, xmax, ymin, ymax = self.bounds
        vertices = np.array([[x, y, z] for x in (xmin, xmax) for y in (ymin, ymax) for z in (0, self.table)])
        self.table_hull = self.geometry.hull("table", vertices)

    def check(self, values, table_clearance=0.0002, pair_buffer=0.001, ignore_arm=None):
        values = dict(self.kinematics.DEFAULT, **values)
        world, _ = self.geometry.world(values, self.base)
        low, high = np.asarray([x["lo"] for x in world]), np.asarray([x["hi"] for x in world])
        for item in world:
            if item["name"].startswith(("left_", "right_")) and self.geometry.overlap(
                item, self.table_hull, table_clearance / 2
            ):
                return dict(passed=False, reason="registered arm or gripper enters table clearance", body=item["name"])
        possible = np.all(high[self.pairs[:, 0]] + pair_buffer >= low[self.pairs[:, 1]], axis=1)
        possible &= np.all(high[self.pairs[:, 1]] + pair_buffer >= low[self.pairs[:, 0]], axis=1)
        for first, second in self.pairs[possible]:
            a, b = world[first], world[second]
            if ignore_arm and any(item["name"].startswith(ignore_arm + "_") for item in (a, b)):
                continue
            cross_arm = a["name"].startswith("left_") and b["name"].startswith("right_")
            cross_arm |= a["name"].startswith("right_") and b["name"].startswith("left_")
            margin = pair_buffer / 2 if cross_arm else min(pair_buffer, 0.0002) / 2
            if self.geometry.overlap(a, b, margin):
                return dict(passed=False, reason="registered robot collision buffer", bodies=[a["name"], b["name"]])
        minimum = min(
            item["lo"][2] - self.table
            for item in world
            if any(item["name"].startswith(model.prefix(side)) for side in ("left", "right"))
        )
        return dict(passed=True, minimum_table_clearance_m=float(minimum), pair_buffer_m=pair_buffer)

    def validate(self, states, **options):
        minimum = np.inf
        for index, values in enumerate(states):
            result = self.check(values, **options)
            if not result["passed"]:
                return dict(result, frame=index)
            minimum = min(minimum, result["minimum_table_clearance_m"])
        return dict(passed=True, sampled_frames=len(states), minimum_table_clearance_m=float(minimum))
