"""Reuse the registered arm implementation for the recovered cloth controller."""

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.scripted_demo import Arm as Arm, Limiter as BaseLimiter, Robot as Robot, as_np as as_np

# The Aurora TCP is the centre of the registered gel surfaces.
from .scene_runtime import profile

FINGER_TIPS = float(profile()["finger_tip_offset_m"])


def towel_layout(robot):
    garment = robot.env.grasp.view(0)[1]
    nodes = robot.env.grasp.nodes(0).detach().cpu().numpy()
    return {"usd_path": garment.usd_path}, np.median(nodes, axis=0), Rotation.identity()


def table_top(env):
    return float(env.scene_manager.layout_manager.table_info[0]["height"])


class Limiter(BaseLimiter):
    def __init__(self, env):
        import xml.etree.ElementTree as ET

        from scripts.g1d.unscrew_runtime.robot import registered_urdf

        from .timing import speed_scale

        super().__init__(env)
        root = ET.parse(registered_urdf(self.arms[0].robot)).getroot()
        names = {self.arms[0].key.joint_names[index] for arm in self.arms for index in arm.cols}
        maximum = min(
            float(joint.find("limit").get("velocity")) for joint in root.findall("joint") if joint.get("name") in names
        )
        self.dq_max = min(self.dq_max * speed_scale(), maximum / 30)
