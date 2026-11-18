"""Joint-segment references with the existing conservative arm command limits."""

import copy
import math

import numpy as np


def segment_references(start, goal, minimum_frames, velocity_limit=0.4, acceleration_limit=0.6):
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    if start.shape != (7,) or goal.shape != (7,) or not np.isfinite([start, goal]).all():
        raise ValueError("Finite seven-joint segment required")
    if (
        not np.isfinite([velocity_limit, acceleration_limit]).all()
        or not 0 < velocity_limit <= 1.2
        or not 0 < acceleration_limit <= 4
    ):
        raise ValueError("Reference limits must fit the original native 1.2 rad/s and 4 rad/s² contract")
    # Exact cubic extrema retain the selected bounded reference profile.
    # A fixed extra 40 frames made every tiny Cartesian lift unnecessarily slow.
    distance = float(np.max(np.abs(goal - start)))
    seconds = max(1.5 * distance / velocity_limit, math.sqrt(6 * distance / acceleration_limit))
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


def preview_motor_command(expert, arm, point, rotation, hand, target):
    trial = copy.copy(expert)
    for name in ["hold", "hand", "bias", "velocity"]:
        setattr(trial, name, {key: value.copy() for key, value in getattr(expert, name).items()})
    action = trial.command(arm, point, rotation, hand, joint_target=target)
    return action, trial


class JointSegments:
    def feedback_lift(self, arm, goal, hand, phase, label, refresh, minimum_height):
        """Follow short certified Cartesian steps without stopping at every waypoint."""
        from scripts.dexhands.bench.grasp_gate import GraspFailure

        self.phase = phase + "_feedback"
        start = arm.grasp_point().copy()
        orientation = arm.pose()[1]
        planner, guard = self.planners[arm.arm_key], self.arm_mesh_guard
        heights = []
        height_seen = False
        hand = self.grasp_hand.get(arm.arm_key, hand)
        for index in range(900):
            self.check_held()
            row = self.telemetry.sample()[label]
            height_reached = row["height"] >= minimum_height
            height_seen |= height_reached
            ready = getattr(self, "lift_ready", None)
            if height_reached and (ready is None or ready(label, row)):
                self.lift_hold_poses = getattr(self, "lift_hold_poses", {})
                self.lift_hold_poses[label] = (arm.grasp_point().copy(), arm.pose()[1])
                return
            current = arm.grasp_point().copy()
            heights.append(float(current[2]))
            if not height_seen and len(heights) > 90 and heights[-1] - heights[-90] < 0.0005:
                raise GraspFailure("cartesian_lift_stalled_" + label)
            if current[2] >= goal[2] - 0.001 and row["height"] < minimum_height:
                raise GraspFailure("whole_object_lift_not_reached_" + label)
            refresh(arm)
            requested = (
                current.copy() if height_reached else lift_reference(current, start[:2], goal[2], (index + 1) / 30)
            )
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
                    # A measured pose seeds optimization. Admitting it as a
                    # preferred goal can erase a submillimeter Cartesian lead.
                    planner.preferred_seeds = []
                    planner.previous_goal = measured.copy()
                    planner.goal_cache.clear()

                    def motor_clear(candidate):
                        candidate_action, _ = preview_motor_command(self, arm, point, orientation, hand, candidate)
                        return guard.certify_direct(arm, measured, candidate_action[arm.arm_key])

                    # Search another IK branch when its actual rate-limited
                    # motor sweep fails. The lead endpoint is not executed.
                    planner.solution_filter = motor_clear
                    target = planner.solve(point, orientation)
                    if target is None:
                        continue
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
            for target, blend in segment_references(
                arm.q().copy(),
                waypoint,
                frames,
                velocity_limit=getattr(self, "command_velocity_limit", 0.4),
                acceleration_limit=getattr(self, "command_acceleration_limit", 0.6),
            ):
                self.check_held()
                yield self.command(arm, point, rotation, hand_start + blend * (hand - hand_start), target)
