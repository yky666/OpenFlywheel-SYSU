"""Joint-segment references with the existing conservative arm command limits."""

import math

import numpy as np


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


class JointSegments:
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
            measured = arm.q().copy()
            lower, upper = planner.lower.copy(), planner.upper.copy()
            planner.lower = np.maximum(lower, measured - 0.08)
            planner.upper = np.minimum(upper, measured + 0.08)
            admitted = None
            try:
                for scale in [1, 0.5, 0.25, 0.125]:
                    point = current + scale * (requested - current)
                    planner.preferred_seeds = [measured.copy()]
                    planner.previous_goal = measured.copy()
                    planner.goal_cache.clear()
                    target = planner.solve(point, orientation)
                    if target is not None and guard.certify_direct(arm, measured, target):
                        admitted = point, target
                        break
            finally:
                planner.lower, planner.upper = lower, upper
            self.planning_reports[phase + "_feedback"] = dict(
                frame=index,
                pose=planner.last_report,
                mesh=guard.report,
                object_height_m=row["height"],
            )
            if admitted is None:
                raise GraspFailure("no_certified_cartesian_lift_step_" + label)
            point, target = admitted
            yield self.command(arm, point, orientation, hand, joint_target=target)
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
