"""Aurora Lite motor adapter for the registered cup-to-cup expert."""

import json
import math
import os
from pathlib import Path
import traceback
import xml.etree.ElementTree as ET

import numpy as np

from env.global_configs import ROBOTS_PATH
from env.robot_manager.aurora_contract import (
    MAX_OPENING_M,
    normalized_action,
    planning_collision_contract as planning_contract,
    registered_tcp_offset as tcp_offset,
)
from scripts.g1d import scripted_demo as demo
from scripts.g1d.bounded_cup_expert import retimed_expert
from scripts.g1d.cup_hold import finger_hold
from scripts.g1d.five_scene_tasks import cup_air_goal_y
from scripts.g1d.rate_bounds import braking_speed, float32_interior, interval
from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

CUP_GRASP_PITCH_DEG = 15.0


def jaw_gap_step_limit(urdf):
    joints = [joint for joint in ET.parse(urdf).getroot().findall("joint") if joint.get("name").endswith("_jaw_joint")]
    if len(joints) != 4:
        raise ValueError("Aurora adapter requires four registered jaw joints")
    speeds = [float(joint.find("limit").get("velocity")) for joint in joints]
    if not all(math.isfinite(speed) and speed > 0 for speed in speeds):
        raise ValueError("Invalid registered jaw velocity")
    return 2 * min(speeds) / 30


def opening_for_width(width_m):
    width = float(width_m)
    if not math.isfinite(width) or not 0 < width <= MAX_OPENING_M:
        raise ValueError("Object exceeds the Aurora Lite opening")
    return normalized_action(MAX_OPENING_M)


class AuroraArm(demo.Arm):
    def __init__(self, env, robot):
        if robot.asset_name != "g1d_aurora_lite_ws":
            raise ValueError("Aurora expert requires its registered full-body asset")
        super().__init__(env, robot)
        side = robot.ee_link_name.split("_")[0]
        self.chain_urdf = Path(ROBOTS_PATH) / robot.asset_name / (robot.asset_name + ".urdf")
        self.REACH = tcp_offset(self.chain_urdf, side)
        self.previous_goal = self.q().copy()
        self.previous_velocity = np.zeros_like(self.previous_goal)
        from scripts.g1d.xense_gripper.timing import speed_scale

        self.speed_scale = speed_scale(robot.asset_name)

    def ik(self, point, rotation):
        requested = super().ik(point, rotation)
        limits = demo.as_np(self.key.data.soft_joint_pos_limits[0, self.cols]).reshape(-1, 2) + [0.025, -0.025]
        scale = getattr(self, "speed_scale", 1.0)
        lower, upper = interval(
            self.previous_goal,
            self.previous_velocity,
            float32_interior(limits),
            velocity=0.6 * scale,
            acceleration=2 * scale**2,
        )
        displacement = requested - self.previous_goal
        speed = np.minimum(
            6 * scale * np.abs(displacement),
            braking_speed(np.abs(displacement), velocity=0.6 * scale, acceleration=1.8 * scale**2),
        )
        desired = self.previous_goal + np.sign(displacement) * speed / 30
        target = np.clip(desired, lower, upper)
        self.previous_velocity = (target - self.previous_goal) * 30
        self.previous_goal = target.copy()
        self.requested_point, self.requested_rotation = np.asarray(point).copy(), rotation
        self.position_error_m = float(np.linalg.norm(self.grasp_point() - point))
        self.rotation_error_deg = float(np.degrees((self.pose()[1] * rotation.inv()).magnitude()))
        self.pose_reached = (
            self.position_error_m < getattr(self, "position_tolerance_m", 0.002) and self.rotation_error_deg < 2
        )
        self.endpoint_reached = bool(self.pose_reached and np.abs(self.previous_velocity).max() < 0.03)
        return target


class SelfCollisionGuard:
    def __init__(self, env):
        self.env = env
        robot = next(item for item in env.robot_manager.robot_list if item.type == "target")
        self.key = env.robot_manager.robot_key[env.robot_manager.robot_list.index(robot)]
        from scripts.g1d.unscrew_runtime.robot import registered_urdf

        path = registered_urdf(robot)
        contract = planning_contract(path) if robot.asset_name == "g1d_aurora_lite_ws" else None
        self.geometry = RobotGeometry(path, margin=0, physics_contract=contract)
        self.arms = [demo.Arm(env, item) for item in env.robot_manager.robot_list if item.type == "target"]
        self.root_id = self.key.body_names.index("AGV_link")

    def check(self, action, compliant_closing=False):
        measured = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        target = dict(measured)
        for arm in self.arms:
            target.update(zip((self.key.joint_names[i] for i in arm.cols), map(float, action[arm.arm_key])))
            from scripts.g1d.unscrew_runtime.robot import planned_finger_positions

            fingers = demo.as_np(self.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)])
            positions = planned_finger_positions(
                arm.robot, fingers, float(action[arm.grip_key][0]), compliant=compliant_closing
            )
            target.update(zip((self.key.joint_names[i] for i in arm.robot.gripper_joint_indices), positions))
        target.update(zip(("torso_Joint", "Yaw_Joint"), action["waist_joint_state"]))
        target.update((name, float(action["lift_joint_state"][0]) / 2) for name in ("LZ_mt_Joint", "LZ_it_Joint"))
        root = demo.as_np(self.key.data.body_link_pose_w[0, self.root_id])
        resolution = {
            joint.get("name"): 0.0005 if joint.get("type") == "prismatic" else np.deg2rad(0.25)
            for joint in self.geometry.root.findall("joint")
        }
        steps = max(abs(target[name] - measured[name]) / resolution[name] for name in measured)
        samples = max(1, int(np.ceil(steps)))
        # This samples command sweeps. Recorded native contacts remain the
        # authority for physical collision acceptance throughout execution.
        for fraction in np.linspace(0, 1, samples + 1):
            pose = {name: measured[name] + fraction * (target[name] - measured[name]) for name in measured}
            for side in ("left", "right"):
                clear, reason = self.geometry.clear(pose, root, side)
                if not clear:
                    rejection = dict(
                        reason=reason,
                        control_step=int(self.env.take_action_cnt[0]),
                        fraction=float(fraction),
                        measured={name: float(value) for name, value in measured.items()},
                        target={name: float(value) for name, value in target.items()},
                        root_pose=root.tolist(),
                        dispatched=False,
                        expert_reference=getattr(self.env, "aurora_expert_reference", None),
                    )
                    destination = Path(os.environ["AURORA_EPISODE_DIR"]) / "guard_rejection.json"
                    temporary = destination.with_suffix(".pending")
                    temporary.write_text(json.dumps(rejection, indent=2))
                    temporary.replace(destination)
                    raise RuntimeError("Aurora sampled command self-collision rejected " + str(reason))
        return action


def bounded_grippers(env, action, gap_step_m=0.001):
    """Bound gap target lead from measured jaw positions."""
    result = dict(action)
    manager = env.robot_manager
    for robot in (item for item in manager.robot_list if item.type == "target"):
        key = manager.robot_key[manager.robot_list.index(robot)]
        command = manager.process_name(robot.gripper_name)
        actual = float(demo.as_np(key.data.joint_pos[0, list(robot.gripper_joint_indices)]).sum())
        if not math.isfinite(actual) or not -0.001 <= actual <= MAX_OPENING_M + 0.001:
            raise ValueError("Measured Aurora jaw positions outside the modeled range")
        goal = float(np.asarray(action[command]).reshape(-1)[0]) * MAX_OPENING_M
        limited = np.clip(goal, max(0, actual - gap_step_m), min(MAX_OPENING_M, actual + gap_step_m))
        result[command] = [normalized_action(limited)]
    return result


def marked_waypoints(point, rotation, keys):
    from scripts.g1d.xense_gripper.timing import speed_scale

    scale = speed_scale("g1d_aurora_lite_ws")
    keys = [(*key[:-1], max(1, math.ceil(key[-1] / scale))) for key in keys]
    for phase, key in enumerate(keys):
        for index, target in enumerate(demo.waypoints(point, rotation, [key])):
            yield (*target, phase > 0 or index == key[-1] - 1, index == key[-1] - 1)
        point, rotation = key[:2]


def native_bilateral_grip(env):
    monitor = env.cup_hold
    recorder = env.aurora_tactile_recorder
    if monitor.assignment is None:
        return False
    for label, actor in monitor.paths.items():
        side = monitor.assignment[label]
        if not finger_hold(
            monitor.contacts.active, actor, side, monitor.contacts.robot_paths, monitor.finger_prefixes[side]
        ):
            return False
        actor_index = recorder.labels.index(label)
        for pad in ("positive", "negative"):
            forces = demo.as_np(recorder.views[side + "_" + pad].get_contact_force_matrix(dt=recorder.dt)).reshape(
                -1, 3
            )
            if not np.isfinite(forces).all() or np.linalg.norm(forces[actor_index]) <= 1e-6:
                return False
    return True


def capture_native_rgb(env, terminal=False):
    writers = getattr(env, "video_writers", {}).get(0, {})
    previous = writers["cam_head"].n_frames if "cam_head" in writers else 0
    last_count = getattr(env, "aurora_last_rgb_count", None)
    if last_count is not None and previous > last_count and getattr(env, "end_flag", [False])[0]:
        # EvalEnv.take_action already appended its terminal observation.
        env.aurora_last_rgb_time_s = float(env.sim.sim.current_time)
        env.aurora_last_rgb_count = previous
        return
    env.get_obs_batch(env_idx_list=[0], last_frame=terminal)
    writers = getattr(env, "video_writers", {}).get(0, {})
    current = writers["cam_head"].n_frames if "cam_head" in writers else 0
    if current > previous:
        env.aurora_last_rgb_time_s = float(env.sim.sim.current_time)
        env.aurora_last_rgb_count = current


def actions(env, grasp_pitch_deg=CUP_GRASP_PITCH_DEG, closure_step_m=0.001):
    if env.task_name != "g1d_pour_beans_cup_to_cup":
        raise ValueError("Only the adapted cup task is executable in this revision")
    root = next(item for item in env.robot_manager.robot_list if item.type == "target")
    if root.asset_name != "g1d_aurora_lite_ws":
        raise ValueError("Registered Aurora body required")
    urdf = Path(ROBOTS_PATH) / root.asset_name / (root.asset_name + ".urdf")
    if not math.isfinite(closure_step_m) or not 0 < closure_step_m <= jaw_gap_step_limit(urdf):
        raise ValueError("Aurora gap step exceeds registered jaw velocity")
    manager = env.robot_manager
    key = manager.robot_key[manager.robot_list.index(root)]
    defaults = dict(zip(key.joint_names, demo.as_np(key.data.default_joint_pos[0])))
    body = dict(
        waist_joint_state=[defaults["torso_Joint"], defaults["Yaw_Joint"]],
        lift_joint_state=[defaults["LZ_mt_Joint"] + defaults["LZ_it_Joint"]],
    )
    driving_arms = []
    grip_acquired = False
    wait_at_endpoint = False
    require_stop = False

    def phase_hook(source, target):
        nonlocal wait_at_endpoint, require_stop
        for arm in driving_arms:
            arm.position_tolerance_m = demo.C2C_SETTLE_ERR if grip_acquired and len(source) > 3 else 0.002
        wait_at_endpoint = all(len(pose) == 3 or pose[3] for pose in (source, target))
        require_stop = all(len(pose) > 4 and pose[4] for pose in (source, target))
        env.aurora_expert_reference = {
            label: dict(
                point_env_m=np.asarray(pose[0]).tolist(),
                rotation_xyzw=pose[1].as_quat().tolist(),
                opening=float(pose[2]),
            )
            for label, pose in (("source", source), ("target", target))
        }
        env.aurora_expert_phase = "cup_waypoint_endpoint" if require_stop else "cup_reference_motion"

    def arm_factory(env, robot):
        arm = AuroraArm(env, robot)
        driving_arms.append(arm)
        return arm

    from scripts.g1d.xense_gripper.timing import speed_scale

    scale = speed_scale(root.asset_name)
    namespace = dict(demo.cup_to_cup_actions.__globals__)
    namespace.update(
        CUP_SLIDE=0.08,
        CUP_SPEED=demo.CUP_SPEED * scale,
        C2C_DRY_RATE=np.deg2rad(1) * scale,
        C2C_TILT_RATE=np.deg2rad(0.5) * scale,
        RETURN_RATE=np.deg2rad(1) * scale,
        STEP_MARGIN=90,
    )
    expert = retimed_expert(namespace)
    for action in expert(
        env,
        pour_share=0.65,
        arm_factory=arm_factory,
        opening=opening_for_width,
        grasp_pitches={"plastic_cup": grasp_pitch_deg},
        meet=(
            demo.C2C_MEET_X,
            float(cup_air_goal_y(float(key.data.root_pos_w[0, 1])) - float(key.data.root_pos_w[0, 1])),
        ),
        waypoint_factory=marked_waypoints,
        action_hook=phase_hook,
    ):
        yield bounded_grippers(env, action | body, closure_step_m)
        if not wait_at_endpoint:
            continue
        for _ in range(120):
            if all(arm.endpoint_reached if require_stop else arm.pose_reached for arm in driving_arms):
                break
            action = dict(action)
            for arm in driving_arms:
                action[arm.arm_key] = arm.ik(arm.requested_point, arm.requested_rotation)
            yield bounded_grippers(env, action | body, closure_step_m)
        else:
            errors = {
                arm.arm_key: dict(position_error_m=arm.position_error_m, rotation_error_deg=arm.rotation_error_deg)
                for arm in driving_arms
            }
            raise RuntimeError("Aurora waypoint did not converge within bounded retiming " + json.dumps(errors))
        if not grip_acquired and all(float(action[arm.grip_key][0]) == 0 for arm in driving_arms):
            for _ in range(120):
                if native_bilateral_grip(env):
                    grip_acquired = True
                    for arm in driving_arms:
                        arm.position_tolerance_m = demo.C2C_SETTLE_ERR
                    break
                yield bounded_grippers(env, action | body, closure_step_m)
            else:
                raise RuntimeError("Both cups must have bilateral gel contact and measured normal force before lifting")


def eval_one_episode(TASK_ENV, model_client):
    from scripts.g1d.xense_gripper.native_recording import NativeTactileRecorder, unintended_room_contacts

    output = Path(os.environ["AURORA_EPISODE_DIR"])
    pitch = float(os.environ.get("AURORA_CUP_GRASP_PITCH_DEG", str(CUP_GRASP_PITCH_DEG)))
    if not math.isfinite(pitch) or not 0 <= pitch <= 45:
        raise ValueError("Invalid Aurora cup grasp pitch")
    closure_step_m = float(os.environ.get("AURORA_CLOSURE_STEP_M", "0.001"))
    original_budget = int(TASK_ENV.step_lim)
    budget = int(os.environ.get("AURORA_CONTROL_BUDGET", str(max(original_budget, 2400))))
    maximum = int(os.environ.get("AURORA_MAX_FRAMES", str(budget)))
    if budget < original_budget or budget > maximum:
        raise ValueError("Aurora control budget must cover the original task and fit the recording limit")
    TASK_ENV.step_lim = budget
    recorder = NativeTactileRecorder(
        TASK_ENV,
        output / "recording",
        ("source_cup", "target_cup"),
        expert_parameters=dict(
            cup_grasp_pitch_deg=pitch,
            closure_step_m=closure_step_m,
            approach_slide_m=0.08,
            motor_velocity_bound_rad_s=0.6,
            motor_acceleration_bound_rad_s2=2.0,
            waypoint_retiming=True,
            waypoint_retiming_scope="pose tracking per manipulation reference; full stop at macro endpoints",
            full_opening_during_approach=True,
            native_bilateral_force_required_before_lift=True,
            pre_grasp_position_tolerance_m=0.002,
            post_grasp_position_tolerance_m=demo.C2C_SETTLE_ERR,
            pour_position_tolerance_m=0.002,
            pour_share_target=0.65,
            dry_tilt_deg_per_reference=1.0,
            pour_tilt_deg_per_reference=0.5,
            return_deg_per_reference=1.0,
            original_control_budget_frames=original_budget,
            control_budget_frames=budget,
        ),
    )
    TASK_ENV.aurora_tactile_recorder = recorder
    count = 0
    completed = False
    failure = None
    try:
        capture_native_rgb(TASK_ENV)
        collision_guard = SelfCollisionGuard(TASK_ENV)
        for action in actions(TASK_ENV, pitch, closure_step_m):
            abort = output / "abort.request.json"
            if abort.exists():
                raise RuntimeError("Aurora attempt interrupted " + abort.read_text())
            collision_guard.check(action)
            recorder.sample(action, getattr(TASK_ENV, "aurora_expert_phase", "cup_expert"))
            TASK_ENV.take_action(action)
            count += 1
            capture_native_rgb(TASK_ENV)
            room_contacts = unintended_room_contacts(TASK_ENV.cup_hold.last_payload, recorder.robot_link_names)
            if room_contacts:
                raise RuntimeError("Native robot-room contact rejected " + json.dumps(room_contacts[:4]))
            if TASK_ENV.is_episode_end() or count >= maximum:
                break
        if not TASK_ENV.end_flag[0]:
            TASK_ENV.success[0] = False
            TASK_ENV.end_flag[0] = True
        completed = True
    except Exception as error:
        failure = repr(error)
        TASK_ENV.success[0], TASK_ENV.end_flag[0] = False, True
        traceback.print_exc()
    finally:
        terminal_rgb_error = None
        try:
            last_rgb = getattr(TASK_ENV, "aurora_last_rgb_time_s", None)
            if last_rgb is None or abs(last_rgb - float(TASK_ENV.sim.sim.current_time)) > 1e-7:
                capture_native_rgb(TASK_ENV, terminal=True)
        except Exception as error:
            terminal_rgb_error = repr(error)
            traceback.print_exc()
        recorder.close(count)

        result = dict(
            frames=count,
            controller_completed=completed,
            controller_error=failure,
            terminal_rgb_error=terminal_rgb_error,
            task_end_flag=bool(TASK_ENV.end_flag[0]),
            native_task_success=bool(TASK_ENV.success[0]) if TASK_ENV.end_flag[0] else None,
        )
        (output / "native_outcome.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    demo.main(policy_module="scripts.g1d.xense_gripper.expert")
