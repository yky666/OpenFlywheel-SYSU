"""Bimanual dexterous-hand cup pour through the existing TaskEnv entry point."""

from collections import deque
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.datagen.collect import state_keys, write_trajectory
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.grasp_telemetry import GraspTelemetry
from scripts.dexhands.bench.pose_plan import PosePlanner
from scripts.dexhands.cup_grasp_demo import HANDS, HandArm, side_grasp
from scripts.g1d import scripted_demo as demo


class CupPour:
    def __init__(self, env):
        self.env = env
        self.manager = env.robot_manager
        self.layout = env.scene_manager.layout_manager
        self.robots = sorted(
            (robot for robot in self.manager.robot_list if robot.type == "target"),
            key=lambda robot: robot.arm_name,
        )
        self.model = self.robots[0].asset_name
        self.profile = HANDS[self.model]
        self.arms = []
        self.rotations = []
        self.objects = ["source_cup", "target_cup"]
        for robot, label, side in zip(self.robots, self.objects, [-1, 1]):
            _, _, extent, _, _ = self.object(label)
            rotation, reach = side_grasp(self.profile, side, max(extent[:2]) / 2)
            self.arms.append(HandArm(env, robot, reach))
            self.rotations.append(rotation)
        self.hold = {arm.arm_key: arm.q().copy() for arm in self.arms}
        self.hand = {arm.grip_key: self.profile.open.copy() for arm in self.arms}
        self.velocity = {arm.arm_key: np.zeros(7) for arm in self.arms}
        self.planners = {arm.arm_key: PosePlanner(arm, self.model) for arm in self.arms}
        self.grip_height = {label: 0.065 for label in self.objects}
        self.planning_reports = {}
        self.phase = "initial"
        self.gate = GraspGate()
        self.telemetry = GraspTelemetry(self, Path(os.environ["ROBORSR_EPISODE_DIR"]))
        self.telemetry.sample()  # Native reset baseline before any hand preshape.

    def object(self, label):
        return demo.Robot.object(SimpleNamespace(lm=self.layout), label)

    def command(self, arm, point, rotation, hand, joint_target=None):
        target = arm.ik(point, rotation) if joint_target is None else np.asarray(joint_target)
        limits = demo.as_np(arm.key.data.soft_joint_pos_limits[0, arm.cols]).reshape(-1, 2)
        target = np.clip(target, limits[:, 0] + 0.025, limits[:, 1] - 0.025)
        delta = target - self.hold[arm.arm_key]
        speed = getattr(self, "command_velocity_limit", 0.4)
        acceleration = getattr(self, "command_acceleration_limit", 0.6)
        desired = np.clip(getattr(self, "command_position_gain", 1.5) * delta, -speed, speed)
        velocity = np.clip(
            desired,
            self.velocity[arm.arm_key] - acceleration / 30,
            self.velocity[arm.arm_key] + acceleration / 30,
        )
        self.velocity[arm.arm_key] = velocity
        self.hold[arm.arm_key] = self.hold[arm.arm_key] + velocity / 30
        self.hand[arm.grip_key] = np.asarray(hand).copy()
        return {key: value.copy() for key, value in (self.hold | self.hand).items()}

    def move(self, arm, point, rotation, hand, frames, phase):
        self.phase = phase
        hand_start = self.hand[arm.grip_key].copy()
        waypoints = demo.waypoints(arm.grasp_point(), arm.pose()[1], [(np.asarray(point), rotation, None, frames)])
        for index, (position, orientation, _) in enumerate(waypoints, 1):
            fraction = index / frames
            blend = fraction * fraction * (3 - 2 * fraction)
            self.check_held()
            yield self.command(arm, position, orientation, hand_start + blend * (hand - hand_start))

    @property
    def grasp_validated(self):
        return self.gate.lifted == set(self.objects)

    def check_held(self):
        rows = self.telemetry.sample()
        for label, row in rows.items():
            self.gate.require_present(label, row)
        if not self.gate.acquired:
            return
        for label in self.gate.acquired:
            self.gate.require_held(label, rows[label], airborne=label in self.gate.lifted)

    def wait_for_grasp(self, arm, label, rotation, point, stage, frames=90):
        self.phase = ("verify_grip_" if stage == "grip" else "verify_lift_") + label
        for _ in range(frames):
            rows = self.telemetry.sample()
            step = int(self.env.take_action_cnt[0])
            if self.gate.sample(label, step, rows[label], stage):
                return
            self.check_held()
            yield self.command(arm, point, rotation, self.profile.closed)
        raise GraspFailure("native_grasp_not_confirmed_" + stage + "_" + label)

    def wait_pose(self, arm, label, point, rotation, frames=450):
        self.phase = "verify_pose_" + label
        stable = 0
        progress = deque(maxlen=90)
        planner = getattr(self, "planners", {}).get(getattr(arm, "arm_key", ""))
        joint_target = planner.solve(point, rotation) if planner is not None else None
        if planner is not None:
            self.planning_reports[label] = planner.last_report
            if joint_target is None:
                raise GraspFailure("grasp_pose_unreachable_" + label)
        position_error = angular_error = float("inf")
        position_tolerance = getattr(self, "pose_position_tolerance_m", 0.006)
        angle_tolerance = getattr(self, "pose_angle_tolerance_deg", 6)
        for _ in range(frames):
            position_error = float(np.linalg.norm(arm.grasp_point() - point))
            angular_error = float(np.degrees((rotation * arm.pose()[1].inv()).magnitude()))
            stable = stable + 1 if position_error <= position_tolerance and angular_error <= angle_tolerance else 0
            if stable >= 3:
                return
            self.check_held()
            progress.append(position_error + 0.3 * np.radians(angular_error))
            if len(progress) == progress.maxlen and min(list(progress)[-30:]) >= progress[0] - 0.0005:
                raise GraspFailure(f"pose_progress_stalled_{label}: {position_error:.4f}m {angular_error:.1f}deg")
            yield self.command(arm, point, rotation, self.hand[arm.grip_key], joint_target)
        raise GraspFailure(f"grasp_pose_not_reached_{label}: {position_error:.4f}m {angular_error:.1f}deg")

    def close_live(self, arm, label, rotation, target, frames, phase):
        self.phase = phase
        start = self.hand[arm.grip_key].copy()
        centre, _, _, bottom, _ = self.object(label)
        anchor = np.r_[centre[:2], bottom + getattr(self, "grip_height", {}).get(label, 0.065)]
        for index in range(1, frames + 1):
            centre, _, _, bottom, _ = self.object(label)
            if np.linalg.norm(centre[:2] - anchor[:2]) > 0.01:
                raise GraspFailure("cup_displaced_during_close_" + label)
            fraction = index / frames
            blend = fraction * fraction * (3 - 2 * fraction)
            self.check_held()
            yield self.command(arm, anchor, rotation, start + blend * (target - start))

    def actions(self):
        for index, (arm, label, rotation) in enumerate(zip(self.arms, self.objects, self.rotations)):
            self.phase = "plan_grasp_" + label
            yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
            centre, _, _, bottom, top = self.object(label)
            planned = self.planners[arm.arm_key].choose_grasp(centre, bottom, top, rotation, -1 if index == 0 else 1)
            self.planning_reports[label] = self.planners[arm.arm_key].last_report
            if planned is None:
                raise GraspFailure("no_reachable_grasp_candidate_" + label)
            point, rotation, self.grip_height[label] = planned
            self.rotations[index] = rotation
            approach = point + [-0.07 if index == 0 else 0.07, 0, 0]
            yield from self.move(arm, approach + [0, 0, 0.06], rotation, self.profile.preshape, 90, "hover_" + label)
            yield from self.wait_pose(arm, label, approach + [0, 0, 0.06], rotation)
            yield from self.move(arm, approach, rotation, self.profile.preshape, 60, "approach_" + label)
            yield from self.wait_pose(arm, label, approach, rotation)
            yield from self.move(arm, point, rotation, self.profile.preshape, 90, "slide_" + label)
            centre, _, _, bottom, _ = self.object(label)
            point = np.r_[centre[:2], bottom + getattr(self, "grip_height", {}).get(label, 0.065)]
            yield from self.wait_pose(arm, label, point, rotation)
            k = self.profile.thumb_first
            if k:
                thumb_first = np.r_[self.profile.closed[:k], self.profile.preshape[k:]]
                yield from self.close_live(arm, label, rotation, thumb_first, 30, "thumb_first_" + label)
            yield from self.close_live(arm, label, rotation, self.profile.closed, 90, "close_" + label)
            centre, _, _, bottom, _ = self.object(label)
            point = np.r_[centre[:2], bottom + getattr(self, "grip_height", {}).get(label, 0.065)]
            yield from self.wait_for_grasp(arm, label, rotation, point, "grip")
            lift = point + [0, 0, 0.12]
            yield from self.move(arm, lift, rotation, self.profile.closed, 120, "lift_" + label)
            yield from self.wait_for_grasp(arm, label, rotation, lift, "lift")
        self.gate.require_pour(self.telemetry.sample())
        source, receiver = self.arms
        receiver_point = receiver.grasp_point().copy()
        source_point = receiver_point + [-0.07, 0, 0.08]
        yield from self.move(source, source_point, self.rotations[0], self.profile.closed, 150, "align_pour")
        pour_rotation = Rotation.from_rotvec([0, np.radians(105), 0]) * self.rotations[0]
        yield from self.move(source, source_point, pour_rotation, self.profile.closed, 180, "pour")
        yield from self.move(source, source_point, pour_rotation, self.profile.closed, 60, "pour_hold")
        yield from self.move(source, source_point, self.rotations[0], self.profile.closed, 150, "return_upright")
        yield from self.move(source, source_point, self.rotations[0], self.profile.closed, 30, "final_hold")

    def finish_check(self):
        self.gate.require_pour(self.telemetry.sample())


def control_step_limit(case):
    limit = case.get("control_step_limit", 2700)
    if limit == "unlimited":
        import sys

        return sys.maxsize
    if isinstance(limit, bool) or not isinstance(limit, int) or not 2700 <= limit <= 5400:
        raise ValueError("Control step limit must be an integer between 2700 and 5400")
    return limit


def eval_one_episode(TASK_ENV, model_client):
    env = TASK_ENV
    from XPolicyLab.utils.process_data import encode_image_bit

    output = Path(os.environ["ROBORSR_EPISODE_DIR"])
    output.mkdir(parents=True, exist_ok=False)
    env.end_on_success = False
    env.step_lim = control_step_limit(json.loads(os.environ["ROBORSR_CASE_JSON"]))
    expert = CupPour(env)
    case = json.loads(os.environ["ROBORSR_CASE_JSON"])
    auxiliary = case.get("auxiliary_action_keys", [])
    keys = state_keys(env, auxiliary)
    units = {key: "m" if key == "lift_joint_state" else "rad" for key in keys}
    states = {key: [] for key in keys}
    actions = {key: [] for key in keys}
    images = {camera: [] for camera in ["cam_head", "cam_head_right"]}
    timestamps, phases, cup_poses = [], [], []
    observation = env.get_obs()
    replay_prefix = any(case.get(key) for key in ("archived_pour_prefix", "archived_rack_prefix", "exact_screw_replay"))
    if replay_prefix:
        expert.replay_observed_state = observation["state"]
    error = None
    previous_phase = None
    try:
        for action in expert.actions():
            if (output / "stop-request.json").is_file():
                raise RuntimeError("operator_stop_requested")
            if expert.phase != previous_phase:
                print(f"[RoboRSR phase] {len(timestamps)} {expert.phase}", flush=True)
                previous_phase = expert.phase
            timestamps.append(float(env.robot_manager.sim.sim.current_time))
            phases.append(expert.phase)
            for key in keys:
                states[key].append(np.asarray(observation["state"][key]).reshape(-1))
                actions[key].append(np.asarray(action[key]).reshape(-1))
            for camera in images:
                images[camera].append(
                    encode_image_bit(np.asarray(observation["vision"][camera]["color"], dtype=np.uint8))
                )
            cup_poses.append([expert.object(label)[0].tolist() for label in expert.objects])
            env.take_action(action)
            observation = env.get_obs()
            if replay_prefix:
                expert.replay_observed_state = observation["state"]
            if len(timestamps) >= env.step_lim or not env.success[0]:
                break
    except Exception as exception:
        error = repr(exception)
    finally:
        if error is None:
            try:
                expert.finish_check()
            except Exception as exception:
                error = repr(exception)
        native_success = bool(env.task_success[0]) and error is None and expert.grasp_validated
        dimension = sum(len(rows[0]) for rows in states.values()) if timestamps else 0
        cup_hold = getattr(env, "cup_hold", None)
        cup_hold_summary = (
            None
            if cup_hold is None
            else {key: getattr(cup_hold, key, None) for key in ["seen_airborne", "failed", "last_valid", "assignment"]}
        )
        result = {
            "task": env.task_name,
            "embodiment": expert.model,
            "frames": len(timestamps),
            "action_dimension": dimension,
            "requested_hz": 30,
            "native_task_success": native_success,
            "standard_qa_passed": False,
            "collection_qualified": False,
            "error": error,
            "last_phase": expert.phase,
            "native_cup_hold": cup_hold_summary,
            "grasp_gate_passed": bool(expert.grasp_validated and error is None),
            "guarded_expert": "native_grasp_v4_replanned_pose",
            "source_commit": json.loads(os.environ["ROBORSR_CASE_JSON"]).get("source_commit"),
            "expert_sha256": json.loads(os.environ["ROBORSR_CASE_JSON"]).get("expert_sha256"),
            "planning_reports": getattr(expert, "planning_reports", {}),
            "control_failure": error,
            "cameras": list(images),
            "action_semantics": (
                "absolute arm/finger targets in rad and lift height in m. State and RGB precede the action at time_s"
                if auxiliary
                else "absolute joint targets in rad; state and RGB precede the action at time_s"
            ),
            "action_units": units,
            "auxiliary_action_keys": auxiliary,
        }
        if hasattr(expert, "validation_scope"):
            result["validation_scope"] = expert.validation_scope
        if timestamps:
            write_trajectory(
                output / "episode_000000.hdf5",
                str(observation["instruction"]),
                dict(
                    frequency=30,
                    embodiment=expert.model,
                    action_dimension=dimension,
                    physics_dt=env.dt,
                    case=json.loads(os.environ["ROBORSR_CASE_JSON"]),
                    state_keys=keys,
                    action_semantics=result["action_semantics"],
                    **({"env_cfg": case["env_cfg"]} if case.get("env_cfg") else {}),
                    action_units=units,
                    auxiliary_action_keys=auxiliary,
                    **(
                        {
                            "lift_state_semantics": (
                                "height in metres is LZ_mt_Joint + LZ_it_Joint. "
                                "The absolute height target is split equally"
                            )
                        }
                        if "lift_joint_state" in auxiliary
                        else {}
                    ),
                    joint_names={
                        name: list(joints)
                        for robot in expert.robots
                        for name, joints in [
                            (expert.manager.process_name(robot.arm_name), robot.arm_joints_name),
                            (expert.manager.process_name(robot.gripper_name), robot.gripper_joints_name),
                        ]
                    }
                    | ({"lift_joint_state": ["lift_height"]} if "lift_joint_state" in auxiliary else {}),
                ),
                states,
                actions,
                images,
                {"time_s": timestamps, "cup_centres": cup_poses},
            )
        (output / "phases.json").write_text(json.dumps(phases))
        temporary = output / "result.tmp.json"
        temporary.write_text(json.dumps(result, indent=2))
        temporary.replace(output / "result.json")
        if getattr(expert, "telemetry", None) is not None:
            expert.telemetry.close()
        env.success[0], env.end_flag[0] = native_success, True


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.beans_demo",
    )
