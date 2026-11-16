"""Measured-state bounded motor helpers."""

from pathlib import Path

import numpy as np

from env.global_configs import ASSETS_PATH
from scripts.g1d import scripted_demo as demo


def registered_urdf(robot):
    name = robot.asset_name
    filename = "g1d_dex1.urdf" if name == "g1d" else name + ".urdf"
    return Path(ASSETS_PATH) / "Robots" / name / filename


def source_geometry(robot, margin=0.003):
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    path = registered_urdf(robot)
    contract = None
    if robot.asset_name == "g1d_aurora_lite_ws":
        from env.robot_manager.aurora_contract import planning_collision_contract

        contract = planning_collision_contract(path)
    return RobotGeometry(path, margin=margin, physics_contract=contract)


def finger_prefixes(asset_name, side):
    if asset_name == "g1d_aurora_lite_ws":
        return tuple(f"{side}_aurora_{pad}_gel_link" for pad in ("positive", "negative"))
    return tuple(f"{side}_dex1_finger_link_{index}" for index in (1, 2))


def opening_for_gap(robot, width_m):
    if robot.asset_name == "g1d_aurora_lite_ws":
        from env.robot_manager.aurora_contract import MAX_OPENING_M

        opening = float(width_m) / MAX_OPENING_M
    else:
        opening = (float(width_m) - demo.PAD_CLOSED) / demo.PAD_TRAVEL
    if not np.isfinite(opening):
        raise ValueError("Invalid requested gripper gap")
    return float(np.clip(opening, 0, 1))


def bounded_grasp_opening(robot, fingers, opening):
    """Bound Aurora spring advance by the registered sensor/gel separation."""
    if getattr(robot, "asset_name", "g1d") != "g1d_aurora_lite_ws":
        return float(opening)
    from env.robot_manager.aurora_contract import GRASP_MOTOR_LEAD_M

    low, high = robot.gripper_scale
    minimum = (float(np.asarray(fingers).min()) - GRASP_MOTOR_LEAD_M - low) / (high - low)
    return float(np.clip(max(float(opening), minimum), 0, 1))


def force_grasp_opening(robot, fingers, opening):
    """Bound contact preload by the configured 40 N / 10 kN/m actuator model."""
    if getattr(robot, "asset_name", "g1d") != "g1d_aurora_lite_ws":
        return float(opening)
    low, high = robot.gripper_scale
    maximum_preload_m = 40.0 / 1e4
    minimum = (float(np.asarray(fingers).max()) - maximum_preload_m - low) / (high - low)
    return float(np.clip(max(float(opening), minimum), 0, 1))


def planned_finger_positions(robot, fingers, opening, compliant=False):
    """A loaded position target generates force; native geometry uses measured jaws."""
    low, high = robot.gripper_scale
    value = low + opening * (high - low) if robot.gripper_move["sign"] == 1 else high - opening * (high - low)
    positions = np.array([value, value * robot.gripper_move["mimic"][1] + robot.gripper_move["mimic"][2]])
    if (
        compliant
        and getattr(robot, "asset_name", "g1d") == "g1d_aurora_lite_ws"
        and positions.mean() < np.asarray(fingers).mean()
    ):
        return np.asarray(fingers).copy()
    return positions


def grasp_closing_steps(robot, source_steps):
    """Cover the registered free jaw stroke, then let bilateral contact end closing."""
    from scripts.g1d.xense_gripper.timing import controls, speed_scale

    if robot.asset_name != "g1d_aurora_lite_ws" and speed_scale(robot.asset_name) == 1:
        return source_steps
    low, high = robot.gripper_scale
    velocity = 0.07 if robot.asset_name == "g1d_aurora_lite_ws" else 0.064
    stroke_controls = int(np.ceil((high - low) / (velocity / 30)))
    return max(controls(source_steps, robot), stroke_controls)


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
            self.chain = Chain(registered_urdf(self.robot), "torso_link", self.robot.ee_link_name, names)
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
            pad=float(self.REACH[0]),
            restarts=getattr(self, "allow_restarts", True),
        )
        delta = getattr(self, "max_joint_step", 0.05)
        return np.clip(solution, q - delta, q + delta)


class SafeRobot(demo.Robot):
    def __init__(self, env):
        super().__init__(env)
        self.arms = [SafeArm(env, a.robot) for a in self.arms]
