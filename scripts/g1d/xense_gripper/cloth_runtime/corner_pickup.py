"""Close selected corner grippers while retaining the other arm targets."""

import numpy as np

from .timing import controls


def close(env, arms, closing_arms, openings, pickup, envelopes, solve, body, closed=0.015):
    env.fold_phase = "second_close"
    seed = {arm: arm.q().copy() for arm in arms}
    count = controls(60)
    for index in range(count):
        grip = dict(openings)
        grip.update(
            {arm: max(closed, openings[arm] * (1 - min((index + 1) / (0.75 * count), 1.0))) for arm in closing_arms}
        )
        goals = dict(seed)
        for arm in closing_arms:
            hand_index = arms.index(arm)
            hand = env.grasp.hands[hand_index]
            actual = float(np.clip(float(env.grasp._openness(hand)[0]), 0.0, 1.0))
            effective = max(grip[arm], actual, env.contact_grasp.cap_open[hand_index] or 0.0)
            point = pickup[arm].copy()
            point[2] = max(point[2], envelopes[arm].floor(effective))
            seed[arm] = solve(arm, point, seed[arm])
            goals[arm] = seed[arm]
        yield {arm.arm_key: goals[arm] for arm in arms} | {arm.grip_key: [grip[arm]] for arm in arms} | body
