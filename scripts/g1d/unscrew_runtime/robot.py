"""Measured-state bounded motor helpers."""

from pathlib import Path

import numpy as np

from env.global_configs import ASSETS_PATH
from scripts.g1d import scripted_demo as demo


class SafeArm(demo.Arm):
    """Task expert IK with shoulder abduction constrained away from the torso."""

    def ik(self, point, rot_t):
        from scripts.g1d.unscrew_runtime.kinematics import Chain

        torso_index = self.key.body_names.index("torso_link")
        torso = demo.as_np(self.key.data.body_link_pose_w[0, torso_index])
        base_position = torso[:3] - self.origin
        base_rotation = demo.from_wxyz(torso[3:])
        q = self.q()
        if not hasattr(self, "chain"):
            names = [self.key.joint_names[i] for i in self.cols]
            self.chain = Chain(
                Path(ASSETS_PATH) / "Robots/g1d/g1d_dex1.urdf", "torso_link", self.robot.ee_link_name, names
            )
            fk = self.chain.fk(q)
            native_position, native_rotation = self.pose()
            error = np.linalg.norm(base_position + base_rotation.apply(fk[:3, 3]) - native_position)
            angle = (base_rotation * demo.Rotation.from_matrix(fk[:3, :3]) * native_rotation.inv()).magnitude()
            if error > 1e-4 or angle > 1e-3:
                raise RuntimeError(f"URDF/native FK mismatch: {error}m {angle}rad")
        limits = demo.as_np(self.key.data.soft_joint_pos_limits[0, self.cols]).reshape(-1, 2) + [0.025, -0.025]
        if self.arm_key.startswith("left"):
            limits[1, 0] = max(limits[1, 0], 0.15)
        else:
            limits[1, 1] = min(limits[1, 1], -0.15)
        limits[6] = max(limits[6, 0], -1.1), min(limits[6, 1], 1.1)
        limits[5] = max(limits[5, 0], -1.2), min(limits[5, 1], 1.2)
        solution, error = self.chain.solve(
            q,
            base_rotation.inv().apply(point - base_position),
            base_rotation.inv() * rot_t,
            limits[:, 0],
            limits[:, 1],
            restarts=getattr(self, "allow_restarts", True),
        )
        delta = getattr(self, "max_joint_step", 0.05)
        return np.clip(solution, q - delta, q + delta)


class SafeRobot(demo.Robot):
    def __init__(self, env):
        super().__init__(env)
        self.arms = [SafeArm(env, a.robot) for a in self.arms]
