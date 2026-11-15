"""Wuji2.2-only native trials: fixed joint segments and tucked unused fingers."""

import json
import os
from pathlib import Path

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.beans_search import SearchPour
from scripts.dexhands.bench.joint_segments import JointSegments
from scripts.dexhands.bench.prop_signed import SignedPropProbe
from scripts.dexhands.cup_grasp_demo import HANDS


class Wuji22Props(JointSegments, SignedPropProbe):
    def __init__(self, env):
        super().__init__(env)
        if self.model != "g1d_wuji_hand2_2":
            raise ValueError("Only Wuji Hand2.2 is admitted in this revision")
        # Preserve the solved thumb/index pinch geometry; park the other digits
        # in their existing nominal closed posture before approaching the prop.
        self.open_hand[8:] = HANDS[self.model].closed[8:]
        self.closed_hand[8:] = HANDS[self.model].closed[8:]
        self.profile = self.profile._replace(preshape=self.open_hand, closed=self.closed_hand)

    def actions(self):
        arm = self.active_arm
        yield from self.move(
            arm, arm.grasp_point().copy(), arm.pose()[1], self.open_hand, 60, "preshape_unused_fingers_at_home"
        )
        yield from super().actions()


class Wuji22Pour(JointSegments, SearchPour):
    def __init__(self, env):
        super().__init__(env)
        if self.model != "g1d_wuji_hand2_2":
            raise ValueError("Only Wuji Hand2.2 is admitted in this revision")


def eval_one_episode(TASK_ENV, model_client):
    case = json.loads(os.environ["ROBORSR_CASE_JSON"])
    is_pour = case["task"] == "g1d_pour_beans_cup_to_cup"
    original = base.CupPour
    try:
        base.CupPour = Wuji22Pour if is_pour else Wuji22Props
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        path = Path(os.environ["ROBORSR_EPISODE_DIR"]) / "result.json"
        if path.exists():
            result = json.loads(path.read_text())
            result["guarded_expert"] = "wuji22_joint_segments_v1"
            if not is_pour:
                result.update(
                    task=case["task"],
                    runtime_task=TASK_ENV.task_name,
                    validation_scope="native_grasp_lift_probe",
                    native_task_success=False,
                    standard_qa_passed=False,
                    collection_qualified=False,
                )
            path.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.wuji22_refine",
    )
