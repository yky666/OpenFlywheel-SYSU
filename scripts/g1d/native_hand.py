"""Read registered Wuji2.2 hand joints and physical contact identities."""

import json
from pathlib import Path

import numpy as np

from scripts.g1d.dexterous_contacts import build_finger_links
from scripts.g1d.hand_pinch_geometry import HandPinchGeometry


def array(value):
    return np.asarray(value.detach().cpu() if hasattr(value, "detach") else value, dtype=float)


class NativeHand:
    def __init__(self, env, robot, side):
        if robot.asset_name != "g1d_wuji_hand2_2":
            raise ValueError("Native full-task hand adapter is admitted only for Wuji2.2")
        self.robot, self.side = robot, side
        import os

        case = json.loads(os.environ.get("ROBORSR_CASE_JSON", "{}"))
        self.contact_digits = set(case.get("grasp_contact_groups", {}).get("target", ["thumb", "index"]))
        self.key = env.robot_manager.robot_key[env.robot_manager.robot_list.index(robot)]
        self.origin = array(env.scene_manager.env_origins[0])
        root = Path(__file__).resolve().parents[2] / "Assets/Robots" / robot.asset_name
        contract = json.loads((root / "model_contract.json").read_text())
        dynamics = json.loads((root / "vendor_dynamics.json").read_text())
        self.geometry = HandPinchGeometry(root / "robot.urdf", contract["hands"][side])
        self.links = build_finger_links(
            (root / "robot.urdf").read_text(), {s: d["rigid_bodies"] for s, d in dynamics.items()}
        )[side]

    def positions(self):
        return array(self.key.data.joint_pos[0, list(self.robot.gripper_joint_indices)])

    def gap(self):
        points = self.geometry.points(self.positions())
        return float(np.linalg.norm(points[1] - points[0]))

    def midpoint(self):
        from scripts.datagen.original_phone_geometry import rotation

        pose = array(self.key.data.body_link_pose_w[0, self.key.body_names.index(self.robot.ee_link_name)])
        return pose[:3] - self.origin + rotation(pose[3:]).apply(self.geometry.points(self.positions()).mean(0))

    def contact_groups(self, paths):
        return {
            path: self.links[path.rsplit("/", 1)[-1]]
            for path in paths
            if self.links.get(path.rsplit("/", 1)[-1]) in self.contact_digits
        }
