"""Native tracking compensation and contact-latched cup grasp trial.

Manufacturer drives, limits and all base physical/QA gates stay unchanged.
"""

import os

import numpy as np

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.contact_control import ContactClosure, tracking_bias
from scripts.dexhands.bench.grasp_gate import GraspFailure


class FeedbackPour(base.CupPour):
    def __init__(self, env):
        super().__init__(env)
        self.bias = {arm.arm_key: np.zeros(7) for arm in self.arms}
        self.grasp_hand = {}
        self.profile = self.profile._replace(thumb_first=0)

    def command(self, arm, point, rotation, hand, joint_target=None):
        key = arm.arm_key
        measured = arm.q().copy()
        self.bias[key] = tracking_bias(self.bias[key], self.hold[key], measured)
        target = arm.ik(point, rotation) if joint_target is None else np.asarray(joint_target)
        if key in self.grasp_hand:
            hand = self.grasp_hand[key]
        # The base command still clips nominal joint bounds, velocity and acceleration.
        return super().command(arm, point, rotation, hand, target + self.bias[key])

    def close_live(self, arm, label, rotation, target, frames, phase):
        self.phase = phase
        start = self.hand[arm.grip_key].copy()
        centre, _, _, bottom, _ = self.object(label)
        anchor = np.r_[centre[:2], bottom + self.grip_height[label]]
        closure = ContactClosure(arm.robot.gripper_joints_name)
        for index in range(1, frames + 1):
            centre, _, _, _, _ = self.object(label)
            if np.linalg.norm(centre[:2] - anchor[:2]) > 0.01:
                raise GraspFailure("cup_displaced_during_close_" + label)
            fraction = index / frames
            blend = fraction * fraction * (3 - 2 * fraction)
            self.check_held()
            row = self.telemetry.sample()[label]
            hand = closure.update(
                start + blend * (target - start), self.hand[arm.grip_key], row["fingers"], row["sensor_error"]
            )
            yield self.command(arm, anchor, rotation, hand)
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = FeedbackPour
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.beans_feedback",
    )
