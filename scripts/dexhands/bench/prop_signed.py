"""Search wrist swivel about the prop thickness axis before any approach motion."""

import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo as base, prop_probe
from scripts.dexhands.bench.grasp_gate import GraspFailure


def candidate_tangents(axis, tangent):
    axis = np.asarray(axis, float)
    axis /= np.linalg.norm(axis)
    return [
        (angle, Rotation.from_rotvec(axis * np.radians(angle)).apply(tangent))
        for angle in [0, 45, -45, 90, -90, 135, -135, 180]
    ]


class SignedPropProbe(prop_probe.PropProbe):
    def actions(self):
        original = prop_probe.wrist_target

        def searched(proposal, point, axis, tangent, hand_tangent):
            planner = self.planners[self.active_arm.arm_key]
            reports = []
            for sign in [-1, 1]:
                signed_axis = sign * np.asarray(axis, float)
                for angle, direction in candidate_tangents(signed_axis, tangent):
                    position, rotation = original(proposal, point, signed_axis, direction, hand_tangent)
                    approach = point + [0, -0.07, 0]
                    targets = [point, approach, approach + [0, 0, 0.07]]
                    valid = all(planner.solve(target, rotation) is not None for target in targets)
                    reports.append(dict(axis_sign=sign, swivel_deg=angle, accepted=valid, **planner.last_report))
                    if valid:
                        self.planning_reports["pinch_frame_search"] = dict(
                            selected_axis_sign=sign,
                            selected_swivel_deg=angle,
                            proposals=reports,
                            native_validated=False,
                        )
                        return position, rotation
            self.planning_reports["pinch_frame_search"] = dict(proposals=reports, native_validated=False)
            raise GraspFailure("no_reachable_prop_pinch_frame")

        try:
            prop_probe.wrist_target = searched
            yield from super().actions()
        finally:
            prop_probe.wrist_target = original


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = SignedPropProbe
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        path = Path(os.environ["ROBORSR_EPISODE_DIR"]) / "result.json"
        if path.exists():
            result = json.loads(path.read_text())
            case = json.loads(os.environ["ROBORSR_CASE_JSON"])
            result.update(
                task=case["task"],
                runtime_task=TASK_ENV.task_name,
                validation_scope="native_grasp_lift_probe",
                guarded_expert="native_prop_signed_frame_v1",
                native_task_success=False,
                standard_qa_passed=False,
                collection_qualified=False,
            )
            path.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.prop_signed",
    )
