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


class JointSegments:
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
