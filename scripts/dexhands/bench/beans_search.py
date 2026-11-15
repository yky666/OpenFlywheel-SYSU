"""Expanded bounded grasp orientation search; native arrival/contact gates unchanged."""

import os

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.beans_feedback import FeedbackPour
from scripts.dexhands.bench.pose_plan import PosePlanner


class SearchPlanner(PosePlanner):
    def choose_grasp(self, centre, bottom, top, rotation, side):
        attempts = []
        for height in [0.065, 0.075, 0.085, 0.095]:
            if bottom + height > top - 0.009:
                continue
            for pitch in [0, -12, 12, -24, 24, -36, 36]:
                for yaw in [0, -15, 15]:
                    candidate = Rotation.from_euler("zx", [yaw, pitch], degrees=True) * rotation
                    point = np.r_[centre[:2], bottom + height]
                    approach = point + [side * 0.07, 0, 0]
                    targets = [point, approach, approach + [0, 0, 0.06]]
                    accepted = all(self.solve(target, candidate) is not None for target in targets)
                    attempts.append(dict(height_m=height, pitch_deg=pitch, yaw_deg=yaw, **self.last_report))
                    if accepted:
                        self.last_report = dict(
                            grip_height_m=height,
                            pitch_deg=pitch,
                            yaw_deg=yaw,
                            native_validated=False,
                            attempted_candidates=len(attempts),
                        )
                        return point, candidate, height
        self.last_report = dict(rejected_candidates=attempts, native_validated=False)
        return None


class SearchPour(FeedbackPour):
    def __init__(self, env):
        super().__init__(env)
        self.planners = {arm.arm_key: SearchPlanner(arm, self.model) for arm in self.arms}


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = SearchPour
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.beans_search",
    )
