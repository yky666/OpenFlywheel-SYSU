"""Isolated Wuji thumb-first contact trial; all native gates stay in the base expert."""

import os

from scripts.dexhands.bench import beans_demo as base


def profile_for(model, profile):
    return profile._replace(thumb_first=4) if model in {"g1d_wuji_hand2_1", "g1d_wuji_hand2_2"} else profile


class ThumbFirst(base.CupPour):
    def __init__(self, env):
        super().__init__(env)
        self.profile = profile_for(self.model, self.profile)


def eval_one_episode(TASK_ENV, model_client):
    # Each trial runs in its own interpreter. Only the expert factory changes;
    # state measurement, native contact/lift gates and result computation stay
    # byte-identical to the base recorder and are restored after the episode.
    original = base.CupPour
    try:
        base.CupPour = ThumbFirst
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.beans_thumbfirst",
    )
