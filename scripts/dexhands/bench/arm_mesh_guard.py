"""Read-only arm/torso/idle-arm mesh screen and swept motor proposals.

This only screens planning self-clearance; native contact and task gates remain
mandatory. No USD filters, actuator settings or object states are changed.
"""

import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry


def source_filters(urdf, contract):
    root = ET.parse(urdf).getroot()
    parents = {j.find("child").get("link"): j for j in root.findall("joint")}

    def group(name):
        while name in parents and parents[name].get("type") == "fixed":
            name = parents[name].find("parent").get("link")
        return name

    adjacent = {
        frozenset([group(j.find("parent").get("link")), group(j.find("child").get("link"))])
        for j in root.findall("joint")
    }
    pairs = {frozenset(pair) for pair in contract["collision_exclusions"]}
    names = [link.get("name") for link in root.findall("link")]
    for index, a in enumerate(names):
        for b in names[index + 1 :]:
            if frozenset([group(a), group(b)]) in adjacent:
                pairs.add(frozenset([a, b]))
    result = {}
    for pair in pairs:
        if len(pair) == 2:
            a, b = sorted(pair)
            result.setdefault(a, []).append(b)
    return dict(filtered_pairs=result)


class ArmMeshGuard:
    def __init__(self, expert):
        self.expert = expert
        self.key = getattr(expert, "active_arm", expert.arms[0]).key
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / expert.model
        self.urdf = root / "robot.urdf"
        contract = json.loads((root / "model_contract.json").read_text())
        # Same-hand manufactured clearances use exact nonintersection.
        # The surrounding arm, head, torso and opposite hand use 3 mm clearance.
        hand_links = [link.get("name") for link in ET.parse(self.urdf).getroot().findall("link")]
        pair_margins = (
            {
                frozenset((first, second)): 0.0
                for prefix in ["l_", "r_"]
                for index, first in enumerate(hand_links)
                if first.startswith(prefix)
                for second in hand_links[index + 1 :]
                if second.startswith(prefix)
            }
            if expert.model == "g1d_wuji_hand2_2"
            else {}
        )
        self.geometry = RobotGeometry(
            self.urdf,
            physics_contract=source_filters(self.urdf, contract),
            active_prefixes={"left": ("left_", "l_"), "right": ("right_", "r_")},
            pair_margins=pair_margins,
        )
        self.report = {}
        self.planning_hand_targets = {}
        self.scene_obstacles = ()
        self.scene_allowed_pairs = ()
        self.scene_carried = ()
        # Both scene and self-pair coverage include registered l_/r_ hand links.

    def snapshot(self, arm):
        from scripts.g1d.scripted_demo import as_np

        joints = dict(zip(self.key.joint_names, as_np(self.key.data.joint_pos[0]).tolist()))
        base = as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index("AGV_link")]).copy()
        # Geometry is evaluated in the same world frame as the measured base.
        for other in self.expert.arms:
            if other.grip_key in self.planning_hand_targets:
                joints.update(zip(other.robot.gripper_joints_name, self.planning_hand_targets[other.grip_key].tolist()))
        return joints, base.tolist()

    def clear(self, arm, target):
        joints, base = self.snapshot(arm)
        joints.update(zip(arm.robot.arm_joints_name, np.asarray(target).tolist()))
        return self.geometry.clear(
            joints,
            base,
            "left" if arm.arm_key.startswith("left") else "right",
            obstacles=getattr(self, "scene_obstacles", ()),
            allowed_pairs=getattr(self, "scene_allowed_pairs", ()),
            carried=getattr(self, "scene_carried", ()),
        )

    def certify_direct(self, arm, start, goal):
        joints, base = self.snapshot(arm)
        names = arm.robot.arm_joints_name
        side = "left" if arm.arm_key.startswith("left") else "right"

        def state(q):
            return joints | dict(zip(names, np.asarray(q).tolist()))

        okay, report = self.geometry.certify_segment(
            state(start),
            state(goal),
            base,
            side,
            obstacles=self.scene_obstacles,
            allowed_pairs=self.scene_allowed_pairs,
            carried=self.scene_carried,
        )
        self.report = dict(passed=okay, scope="direct feedback step; native contact mandatory", **report)
        if not okay:
            self.report.update(
                snapshot_joints=joints,
                snapshot_base=base,
                start_rad=np.asarray(start).tolist(),
                goal_rad=np.asarray(goal).tolist(),
            )
        return okay

    def path(self, arm, start, goal):
        joints, base = self.snapshot(arm)
        names = arm.robot.arm_joints_name
        side = "left" if arm.arm_key.startswith("left") else "right"

        def state(q):
            return joints | dict(zip(names, np.asarray(q).tolist()))

        context = dict(
            obstacles=getattr(self, "scene_obstacles", ()),
            allowed_pairs=getattr(self, "scene_allowed_pairs", ()),
            carried=getattr(self, "scene_carried", ()),
        )

        rejections = []

        def coarse(a, b):
            for u in np.linspace(0, 1, 17):
                clear, why = self.geometry.clear(state(a + u * (b - a)), base, side, **context)
                if not clear:
                    rejections.append(dict(u=float(u), **(why or {})))
                    return False
            return True

        paths = [[np.asarray(goal)]]
        extra_pitches = tuple(getattr(self, "additional_bridge_pitches", ()))
        for roll in [-0.5, -0.9, -1.2]:
            for pitch in list(extra_pitches) + [-0.3, 0.3, -0.7]:
                bridge = np.asarray(start).copy()
                bridge[0] = pitch
                bridge[1] = -roll if side == "left" else roll
                if extra_pitches:
                    planner = self.expert.planners[arm.arm_key]
                    if np.any(bridge < planner.lower) or np.any(bridge > planner.upper):
                        continue
                paths.append([bridge, np.asarray(goal)])
        for path in paths:
            if not all(coarse(a, b) for a, b in zip([np.asarray(start)] + path, path)):
                continue
            reports = []
            for a, b in zip([np.asarray(start)] + path, path):
                ok, report = self.geometry.certify_segment(state(a), state(b), base, side, **context)
                reports.append(report)
                if not ok:
                    rejections.append(report)
                    break
            if ok:
                self.report = dict(
                    passed=True,
                    segments=reports,
                    waypoints_rad=[np.asarray(waypoint).tolist() for waypoint in path],
                    rejections=rejections[:12],
                    scope="source arm/hand self and configured scene mesh sweep; native contact mandatory",
                )
                return path
        self.report = dict(
            passed=False, reason="no_source_mesh_clear_arm_path", rejections=rejections[:12], scope="planning only"
        )
        raise RuntimeError("No source-mesh-clear arm path")
