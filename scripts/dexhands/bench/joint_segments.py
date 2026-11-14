"""Joint-segment references with the existing conservative arm command limits."""

import math

import numpy as np


def segment_references(start, goal, minimum_frames):
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    if start.shape != (7,) or goal.shape != (7,) or not np.isfinite([start, goal]).all():
        raise ValueError("Finite seven-joint segment required")
    # Cubic blend peaks at 1.5; reserve acceleration/deceleration time too.
    frames = max(int(minimum_frames), math.ceil(1.6 * np.max(np.abs(goal - start)) / 0.4 * 30) + 40)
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
        goals = guard.path(arm, arm.q().copy(), goal) if guard is not None else [goal]
        if guard is not None:
            self.planning_reports[phase + "_mesh_sweep"] = guard.report
        for waypoint in goals:
            for target, blend in segment_references(arm.q().copy(), waypoint, frames):
                self.check_held()
                yield self.command(arm, point, rotation, hand_start + blend * (hand - hand_start), target)
