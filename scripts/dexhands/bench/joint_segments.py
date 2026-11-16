"""Joint-segment references with the existing conservative arm command limits."""

import copy
import math

import numpy as np
from scipy.spatial.transform import Rotation, Slerp


def segment_references(start, goal, minimum_frames):
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    if start.shape != (7,) or goal.shape != (7,) or not np.isfinite([start, goal]).all():
        raise ValueError("Finite seven-joint segment required")
    # Exact cubic extrema retain the same 0.4 rad/s and 0.6 rad/s² bounds.
    # A fixed extra 40 frames made every tiny Cartesian lift unnecessarily slow.
    distance = float(np.max(np.abs(goal - start)))
    seconds = max(1.5 * distance / 0.4, math.sqrt(6 * distance / 0.6))
    frames = max(1, int(minimum_frames), math.ceil(seconds * 30))
    for index in range(1, frames + 1):
        fraction = index / frames
        blend = fraction * fraction * (3 - 2 * fraction)
        yield start + blend * (goal - start), blend


def lift_reference(current, origin_xy, ceiling_z, elapsed_s):
    current, origin_xy = np.asarray(current, float), np.asarray(origin_xy, float)
    if (
        current.shape != (3,)
        or origin_xy.shape != (2,)
        or not np.isfinite(np.r_[current, origin_xy, ceiling_z, elapsed_s]).all()
    ):
        raise ValueError("Finite measured lift pose required")
    # Invert the existing position-command gain (1.5/s). A one-frame
    # lookahead yielded only 1.5/30 of the intended Cartesian speed.
    speed = min(0.04, 0.04 * max(0, elapsed_s))
    return np.r_[origin_xy, min(float(ceiling_z), current[2] + speed / 1.5)]


def cartesian_references(start, start_rotation, goal, goal_rotation, max_translation=0.01, max_angle_deg=3.0):
    """Bound translation and rotation between measured-pose waypoint proposals."""
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    if start.shape != (3,) or goal.shape != (3,) or not np.isfinite([start, goal]).all():
        raise ValueError("Finite three-dimensional Cartesian endpoints required")
    if not 0 < max_translation <= 0.01 or not 0 < max_angle_deg <= 3.0:
        raise ValueError("Conservative Cartesian subdivision bounds required")
    angle = (goal_rotation * start_rotation.inv()).magnitude()
    count = max(
        1, math.ceil(np.linalg.norm(goal - start) / max_translation), math.ceil(angle / np.radians(max_angle_deg))
    )
    rotations = Slerp([0, 1], Rotation.from_quat([start_rotation.as_quat(), goal_rotation.as_quat()]))
    for fraction in np.linspace(0, 1, count + 1)[1:]:
        yield start + fraction * (goal - start), rotations(fraction)


def preview_motor_command(expert, arm, point, rotation, hand, target):
    trial = copy.copy(expert)
    for name in ["hold", "hand", "bias", "velocity"]:
        setattr(trial, name, {key: value.copy() for key, value in getattr(expert, name).items()})
    action = trial.command(arm, point, rotation, hand, joint_target=target)
    return action, trial


class JointSegments:
    def move_cartesian(self, arm, point, rotation, hand, frames, phase, label, refresh):
        """Certify short pose segments and wait for their measured execution."""
        references = list(cartesian_references(arm.grasp_point(), arm.pose()[1], point, rotation))
        minimum_frames = max(6, math.ceil(frames / len(references)))
        for index, (waypoint, orientation) in enumerate(references):
            self.check_held()
            planner = self.planners[arm.arm_key]
            planner.preferred_seeds = [arm.q().copy()]
            planner.previous_goal = arm.q().copy()
            planner.goal_cache.clear()
            refresh(arm)
            yield from self.move(arm, waypoint, orientation, hand, minimum_frames, phase + "_cartesian_" + str(index))
            yield from self.wait_pose(arm, label, waypoint, orientation, frames=120)

    def feedback_lift(self, arm, goal, hand, phase, label, refresh, minimum_height):
        """Follow short certified Cartesian steps without stopping at every waypoint."""
        from scripts.dexhands.bench.grasp_gate import GraspFailure

        self.phase = phase + "_feedback"
        start = arm.grasp_point().copy()
        orientation = arm.pose()[1]
        planner, guard = self.planners[arm.arm_key], self.arm_mesh_guard
        heights = []
        hand = self.grasp_hand.get(arm.arm_key, hand)
        for index in range(900):
            self.check_held()
            row = self.telemetry.sample()[label]
            if row["height"] >= minimum_height:
                self.lift_hold_poses = getattr(self, "lift_hold_poses", {})
                self.lift_hold_poses[label] = (arm.grasp_point().copy(), arm.pose()[1])
                return
            current = arm.grasp_point().copy()
            heights.append(float(current[2]))
            if len(heights) > 90 and heights[-1] - heights[-90] < 0.0005:
                raise GraspFailure("cartesian_lift_stalled_" + label)
            if current[2] >= goal[2] - 0.001 and row["height"] < minimum_height:
                raise GraspFailure("whole_object_lift_not_reached_" + label)
            refresh(arm)
            requested = lift_reference(current, start[:2], goal[2], (index + 1) / 30)
            if hasattr(self, "lift_pose_target"):
                requested, orientation = self.lift_pose_target(arm, requested, orientation)
            measured = arm.q().copy()
            lower, upper = planner.lower.copy(), planner.upper.copy()
            endpoint_filter = planner.solution_filter
            planner.lower = np.maximum(lower, measured - 0.08)
            planner.upper = np.minimum(upper, measured + 0.08)
            admitted = None
            guard.report = dict(passed=False, reason="no_motor_proposal_yet")
            # The lead pose is a velocity reference, not an executed waypoint.
            # Certify the actual rate-limited, bias-compensated motor target.
            planner.solution_filter = None
            try:
                for scale in [1, 0.5, 0.25, 0.125]:
                    point = current + scale * (requested - current)
                    planner.preferred_seeds = [measured.copy()]
                    planner.previous_goal = measured.copy()
                    planner.goal_cache.clear()
                    target = planner.solve(point, orientation)
                    if target is None:
                        continue
                    action, trial = preview_motor_command(self, arm, point, orientation, hand, target)
                    if guard.certify_direct(arm, measured, action[arm.arm_key]):
                        admitted = action, trial
                        break

                    # One pose has multiple IK solutions. If the nearest one
                    # steers a wrist link into itself, search the existing
                    # bounded seeds using the actual motor command as filter.
                    def motor_clear(candidate):
                        proposed, _ = preview_motor_command(self, arm, point, orientation, hand, candidate)
                        return guard.certify_direct(arm, measured, proposed[arm.arm_key])

                    planner.solution_filter = motor_clear
                    target = planner.solve(point, orientation)
                    planner.solution_filter = None
                    if target is not None:
                        action, trial = preview_motor_command(self, arm, point, orientation, hand, target)
                        if guard.certify_direct(arm, measured, action[arm.arm_key]):
                            admitted = action, trial
                            break
            finally:
                planner.lower, planner.upper = lower, upper
                planner.solution_filter = endpoint_filter
            self.planning_reports[phase + "_feedback"] = dict(
                frame=index,
                pose=planner.last_report,
                mesh=guard.report,
                object_height_m=row["height"],
            )
            if admitted is None:
                raise GraspFailure("no_certified_cartesian_lift_step_" + label)
            action, trial = admitted
            for name in ["hold", "hand", "bias", "velocity"]:
                setattr(self, name, getattr(trial, name))
            self.planning_reports[phase + "_feedback"]["motor_target_rad"] = action[arm.arm_key].tolist()
            yield action
        raise GraspFailure("cartesian_lift_budget_exhausted_" + label)

    def wait_for_grasp(self, arm, label, rotation, point, stage, frames=90):
        if stage == "lift" and label in getattr(self, "lift_hold_poses", {}):
            point, rotation = self.lift_hold_poses[label]
        yield from super().wait_for_grasp(arm, label, rotation, point, stage, frames)

    def move(self, arm, point, rotation, hand, frames, phase):
        self.phase = phase
        goal = self.planners[arm.arm_key].solve(point, rotation)
        self.planning_reports[phase] = self.planners[arm.arm_key].last_report
        if goal is None:
            from scripts.dexhands.bench.grasp_gate import GraspFailure

            raise GraspFailure("segment_endpoint_unreachable_" + phase)
        hand_start = self.hand[arm.grip_key].copy()
        guard = getattr(self, "arm_mesh_guard", None)
        try:
            goals = guard.path(arm, arm.q().copy(), goal) if guard is not None else [goal]
        except RuntimeError:
            self.planning_reports[phase + "_mesh_sweep"] = guard.report
            raise
        if guard is not None:
            self.planning_reports[phase + "_mesh_sweep"] = guard.report
        for waypoint in goals:
            for target, blend in segment_references(arm.q().copy(), waypoint, frames):
                self.check_held()
                yield self.command(arm, point, rotation, hand_start + blend * (hand - hand_start), target)
