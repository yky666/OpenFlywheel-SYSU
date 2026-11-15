"""Task-specific native thin-prop grasp/lift probes, never full-task certificates."""

import gzip
import json
import os
from pathlib import Path

import numpy as np

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.beans_feedback import FeedbackPour
from scripts.dexhands.bench.contact_control import ContactClosure, contact_patch_anchor, grasp_feature_relative
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.pose_plan import PosePlanner
from scripts.dexhands.cup_grasp_demo import HANDS, HandArm
from scripts.g1d.dexterous_contacts import build_finger_links, finger_contacts
from scripts.g1d.dexterous_prop_adapter import validate_hand_target, wrist_target


class PropTelemetry:
    def __init__(self, expert, output):
        from scripts.datagen.original_phone_contacts import NativeContacts

        self.expert = expert
        lm = expert.layout
        self.path = lm.get_scene_object(
            0, lm.get_instance_name(0, getattr(expert, "prop_label", "target"))
        ).usd_prim_path
        if expert.case["task"] == "g1d_bimanual_unscrew":
            self.path += "/cap"
        self.contacts = NativeContacts(expert.env, self.path, self.path, "/no_cradle")
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / expert.model
        dynamics = json.loads((root / "vendor_dynamics.json").read_text())
        self.mapping = build_finger_links(
            (root / "robot.urdf").read_text(), {side: data["rigid_bodies"] for side, data in dynamics.items()}
        )
        self.robot_root = str(Path(self.contacts.robot_paths[0]).parent)
        key = expert.active_arm.key
        self.finger_body_names = [
            name for name in key.body_names if self.mapping["right"].get(name) in {"thumb", "index"}
        ]
        self.finger_body_indices = [key.body_names.index(name) for name in self.finger_body_names]
        self.step, self.rows = None, None
        self.contact_anchor_local = None
        self.log = gzip.open(output / "native_grasp_measurements.jsonl.gz", "wt", compresslevel=1)

    def sample(self):
        step = int(self.expert.env.take_action_cnt[0])
        if step == self.step:
            return self.rows
        payload = self.contacts.sample()
        centre, rotation, _, bottom, _ = self.expert.object("target")
        arm = self.expert.active_arm
        point, hand_rotation = arm.pose()
        digits = finger_contacts(self.contacts.active, self.path, "right", self.robot_root, self.mapping)
        planned_feature = self.expert.case.get("pinch_plan", {}).get("object_point_local_m", [0, 0, 0])
        if self.contact_anchor_local is None and self.expert.phase.startswith("verify_grip_"):
            anchor = contact_patch_anchor(self.contacts.active, self.path, self.mapping["right"], centre, rotation)
            if anchor is not None:
                if np.linalg.norm(anchor - planned_feature) > 0.04:
                    raise ValueError("Native contact position is inconsistent with the registered grasp region")
                self.contact_anchor_local = anchor.copy()
        local_feature = self.contact_anchor_local.tolist() if self.contact_anchor_local is not None else planned_feature
        feature_relative = grasp_feature_relative(centre, rotation, local_feature, point, hand_rotation)
        row = dict(
            cup_centre_world=centre.tolist(),
            tcp_world=arm.grasp_point().tolist(),
            fingers=sorted(digits),
            sensor_error=payload["sensor_error"],
            height=float(bottom - self.expert.table),
            relative=feature_relative.tolist(),
            relative_centroid_to_hand=hand_rotation.inv().apply(centre - point).tolist(),
            grasp_feature_local_m=local_feature,
            planned_grasp_feature_local_m=planned_feature,
            grasp_feature_source="native_contact_patches"
            if self.contact_anchor_local is not None
            else "planned_feature",
            object_rotation_xyzw=rotation.as_quat().tolist(),
            upright_deg=float(np.degrees(np.arccos(np.clip(rotation.apply([0, 0, 1])[2], -1, 1)))),
        )
        body_poses = base.demo.as_np(arm.key.data.body_link_pose_w[0, self.finger_body_indices]).reshape(-1, 7)
        row["finger_body_poses_world_wxyz"] = dict(zip(self.finger_body_names, body_poses.tolist()))
        row["hand_root_pose_world_xyzw"] = np.r_[point, hand_rotation.as_quat()].tolist()
        self.rows, self.step = {"target": row}, step
        self.log.write(json.dumps(dict(step=step, measurements=self.rows, native_callbacks=payload)) + "\n")
        self.log.flush()
        return self.rows

    def close(self):
        self.contacts.close()
        self.log.close()


class PropProbe(FeedbackPour):
    def __init__(self, env):
        self.env, self.manager = env, env.robot_manager
        self.layout = env.scene_manager.layout_manager
        self.robots = sorted((r for r in self.manager.robot_list if r.type == "target"), key=lambda r: r.arm_name)
        self.model = self.robots[0].asset_name
        self.profile = HANDS[self.model]
        self.objects = ["target"]
        self.table = float(self.layout.table_info[0]["height"])
        self.case = json.loads(os.environ["ROBORSR_CASE_JSON"])
        proposal = self.case["hand_proposal"]
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / self.model
        contract = json.loads((root / "model_contract.json").read_text())["hands"]["right"]
        self.open_hand = validate_hand_target(proposal, contract)
        self.closed_hand = validate_hand_target(self.case["closed_proposal"], contract)
        self.arms = [HandArm(env, r, np.asarray(proposal["pinch_midpoint_hand_frame_m"])) for r in self.robots]
        self.active_arm = next(a for a in self.arms if a.arm_key.startswith("right"))
        self.hold = {a.arm_key: a.q().copy() for a in self.arms}
        self.hand = {a.grip_key: np.zeros(len(a.robot.gripper_joints_name)) for a in self.arms}
        self.bias = {a.arm_key: np.zeros(7) for a in self.arms}
        self.velocity = {a.arm_key: np.zeros(7) for a in self.arms}
        self.grasp_hand = {}
        self.profile = self.profile._replace(preshape=self.open_hand, closed=self.closed_hand, thumb_first=0)
        self.planners = {a.arm_key: PosePlanner(a, self.model) for a in self.arms}
        self.grip_height, self.planning_reports = {}, {}
        self.phase, self.gate = "initial", GraspGate()
        self.telemetry = PropTelemetry(self, Path(os.environ["ROBORSR_EPISODE_DIR"]))

    def actions(self):
        arm = self.active_arm
        self.phase = "plan_task_specific_pinch"
        yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
        centre, object_rotation, extent, bottom, _ = self.object("target")
        # Pinch the front edge, keeping both fingertips clear of the solid tabletop.
        cap_probe = self.case["task"] == "g1d_bimanual_unscrew"
        point = centre + object_rotation.apply([0, -extent[1] / 2 + 0.012, 0])
        if cap_probe:
            point = np.r_[centre[:2], self.object("target")[4] - 0.008]
        closing = [1, 0, 0] if cap_probe else [0, 0, 1]
        _, rotation = wrist_target(
            self.case["hand_proposal"],
            point,
            object_rotation.apply(closing),
            object_rotation.apply([0, 1, 0]),
            self.profile.palm,
        )
        approach = point + [0, -0.07, 0]
        for destination, frames, phase in [
            (approach + [0, 0, 0.07], 120, "hover_prop"),
            (approach, 90, "approach_edge"),
            (point, 90, "align_pinch"),
        ]:
            yield from self.move(arm, destination, rotation, self.open_hand, frames, phase)
            yield from self.wait_pose(arm, "target", destination, rotation)
        self.phase = "close_prop_native_contacts"
        closure = ContactClosure(arm.robot.gripper_joints_name)
        start = centre.copy()
        for index in range(90):
            now = self.object("target")[0]
            if np.linalg.norm(now - start) > 0.01:
                raise GraspFailure("prop_displaced_during_pinch")
            row = self.telemetry.sample()["target"]
            fraction = (index + 1) / 90
            hand = closure.update(
                self.open_hand + fraction * (self.closed_hand - self.open_hand),
                self.hand[arm.grip_key],
                row["fingers"],
                row["sensor_error"],
            )
            self.check_held()
            yield self.command(arm, point, rotation, hand)
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        yield from self.wait_for_grasp(arm, "target", rotation, point, "grip")
        if cap_probe:
            self.phase = "cap_contact_probe_complete_bimanual_stabilization_pending"
            return
        lift = point + [0, 0, 0.10]
        yield from self.move(arm, lift, rotation, self.grasp_hand[arm.arm_key], 150, "lift_prop")
        yield from self.wait_for_grasp(arm, "target", rotation, lift, "lift")
        self.phase = "native_grasp_lift_probe_complete"

    def finish_check(self):
        raise GraspFailure("grasp_probe_only_full_task_trajectory_pending")


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = PropProbe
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
                native_task_success=False,
                collection_qualified=False,
                standard_qa_passed=False,
            )
            path.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}",
        policy_module="scripts.dexhands.bench.prop_probe",
    )
