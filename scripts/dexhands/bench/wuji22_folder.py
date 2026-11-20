"""Full Wuji2.2 folder candidate, using the original substep/geometry judge."""

import gzip
import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.wuji22_phone import PhoneTask


def following_lift_pose(tcp, rotation, vertical_lead, anchor, desired):
    """Turn gently about the measured contact while lifting, preserving its material point."""
    turn = desired * rotation.inv()
    angle = turn.magnitude()
    if angle > np.radians(0.5):
        turn = Rotation.from_rotvec(turn.as_rotvec() * (np.radians(0.5) / angle))
    return np.asarray(anchor) + turn.apply(np.asarray(tcp) - anchor) + [0, 0, vertical_lead], turn * rotation


def placement_transform(points, home, home_rotation, local_rpy_deg):
    """Tilt the held prop while keeping its whole geometry 30 mm above support."""
    angles = np.asarray(local_rpy_deg, dtype=float)
    if angles.shape != (3,) or not np.isfinite(angles).all() or np.max(np.abs(angles)) > 30:
        raise ValueError("A finite bounded placement orientation is required")
    desired = home_rotation * Rotation.from_euler("xyz", angles, degrees=True)
    minimum = float((home_rotation.inv() * desired).apply(points)[:, 2].min())
    centre = home + home_rotation.apply([0, 0, 0.00075 - minimum + 0.03])
    return centre, desired


class FolderTask(PhoneTask):
    prop_label = "folder"
    expected_task = "g1d_folder_return"

    def __init__(self, env):
        env.ensure_folder_measurements()
        super().__init__(env)
        self.pose_position_tolerance_m = 0.001
        self.pose_angle_tolerance_deg = 1.0
        # The original folder lift requires real holding and full-shape clearance,
        # not the cup-only upright constraint. Final placement uses its native judge.
        from scripts.g1d.folder_runtime.protocol import load

        original = load(self.expected_task)
        lift = next(
            check["value"]
            for stage in original["stages"]
            for check in stage["all"]
            if check["metric"] == "folder.lift_m"
        )
        self.gate = GraspGate(
            min_lift=float(lift),
            max_upright_deg=None,
            required_digits=self.case.get("required_grasp_digits", self.case.get("grasp_contact_groups")),
            allowed_digits=self.case.get("grasp_contact_groups"),
            held_contact_field=(
                "contact_fingers" if self.case.get("allow_persistent_folder_hold", False) else "fingers"
            ),
        )
        # Redistribute orientation through shoulder/elbow before wrist meshes
        # approach each other. This is stricter than the nominal joint range.
        planner = self.planners[self.active_arm.arm_key]
        planner.upper[5] = min(planner.upper[5], 1.30)

    def wait_pose(self, arm, label, point, rotation, frames=450):
        # A cached solution may be 4 mm / 4 degrees away, larger than the
        # admissible alignment error for inserting a pad under the cover.
        planner = self.planners[arm.arm_key]
        planner.preferred_seeds = []
        planner.previous_goal = arm.q().copy()
        planner.goal_cache.clear()
        yield from super().wait_pose(arm, label, point, rotation, frames)

    def move(self, *args, **kwargs):
        phase = kwargs.get("phase", args[5] if len(args) > 5 else "")
        if phase == "align_folder_pinch" and self.pinch_plan.get("precurled_index"):
            self.inserting_index = True
        alias = {
            "hover_folder": "hover",
            "approach_folder_edge": "approach",
            "align_folder_pinch": "grip",
            "lift_verified_folder": "lift",
            "transfer_folder_to_home": "transfer",
            "lower_folder_above_home": "lower",
        }.get(phase)
        proposal = self.case.get("folder_arm_goals", {}).get(alias)
        if proposal is not None:
            self.planners[self.active_arm.arm_key].preferred_seeds = [np.asarray(proposal, dtype=float)]
        if phase in ["approach_folder_edge", "align_folder_pinch"]:
            arm, goal, rotation, hand = args[:4]
            start = arm.grasp_point().copy()
            step = float(self.case.get("folder_alignment_step_m", 0.015))
            if not np.isfinite(step) or step <= 0:
                raise ValueError("Positive finite folder alignment step required")
            count = max(1, int(np.ceil(np.linalg.norm(goal - start) / step)))
            for index, point in enumerate(np.linspace(start, goal, count + 1)[1:]):
                planner = self.planners[arm.arm_key]
                # The local mode follows the measured arm branch through contact.
                # Reusing a different endpoint branch can sweep fingers into the table.
                source_goals = self.case.get("forehand_grasp_frame", {}).get("goals", {})
                planner.preferred_seeds = (
                    []
                    if self.case.get("folder_local_ik", False)
                    else [arm.q().copy()] + [np.asarray(goal, dtype=float) for goal in source_goals.values()]
                )
                planner.previous_goal = arm.q().copy()
                planner.goal_cache.clear()
                self.refresh_folder_guard(arm)
                yield from super().move(arm, point, rotation, hand, 8, phase + "_cartesian_" + str(index))
                yield from self.wait_pose(arm, "target", point, rotation, frames=120)
            return
        if phase == "lift_verified_folder":
            arm, point, rotation, hand = args[:4]
            self.folder_lift_reference = (self.object("target")[1], arm.pose()[1])
            yield from self.feedback_lift(
                arm,
                point,
                hand,
                phase,
                "target",
                self.refresh_folder_guard,
                self.gate.min_lift + 0.01,
            )
            return
        self.refresh_folder_guard(self.active_arm)
        yield from super().move(*args, **kwargs)

    def lift_pose_target(self, arm, requested, initial_orientation):
        centre, object_rotation, *_ = self.object("target")
        reference_object, reference_hand = self.folder_lift_reference
        turn = object_rotation * reference_object.inv()
        gain = float(self.case.get("folder_lift_follow_gain", 0.5))
        if not np.isfinite(gain) or not 0 <= gain <= 1:
            raise ValueError("Folder wrist-follow gain must lie between zero and one")
        desired = Rotation.from_rotvec(turn.as_rotvec() * gain) * reference_hand
        row = self.telemetry.sample()["target"]
        anchor = centre + object_rotation.apply(row["grasp_feature_local_m"])
        tcp = arm.grasp_point().copy()
        return following_lift_pose(tcp, arm.pose()[1], requested[2] - tcp[2], anchor, desired)

    def refresh_folder_guard(self, arm):
        from scripts.dexhands.bench.hand_mesh_screen import object_hull

        guard = self.arm_mesh_guard
        folder = object_hull(self, "folder")
        supports = [self.table_hull, object_hull(self, "folder_home")]
        held = self.active_arm.arm_key in self.grasp_hand
        guard.scene_obstacles = supports if held else supports + [folder]
        guard.scene_carried = []
        if held:
            position, rotation = self.active_arm.pose()
            guard.scene_carried = [
                dict(
                    name="folder",
                    anchor_link=self.active_arm.robot.ee_link_name,
                    vertices_local=rotation.inv().apply(folder["vertices"] - position),
                    support_contacts={
                        body["name"]: dict(
                            initial_bottom_z=float(folder["lo"][2]),
                            until_bottom_z=float(body["hi"][2] + 2 * guard.geometry.margin),
                            initial_center_xy=folder["vertices"].mean(0)[:2].tolist(),
                        )
                        for body in supports
                    },
                )
            ]
        # The precurled index intentionally enters below its assigned folder.
        # Native forces and all other robot/object collision checks stay active.
        allow_target_contact = held or self.released or getattr(self, "inserting_index", False)
        guard.scene_allowed_pairs = [
            (name, "folder")
            for name, *_ in guard.geometry.colliders
            if allow_target_contact and self.telemetry.mapping["right"].get(name) in self.grasp_digits
        ]

    def finish_check(self):
        if not self.verified_lift or not self.native_passed() or not bool(self.env.task_success[0]):
            detail = self.env.rsr_telemetry.judge.result()
            raise GraspFailure("original_folder_complete_task_not_passed: " + str(detail))

    def native_safety(self):
        telemetry = self.env.rsr_telemetry
        telemetry.update()
        return "original_folder_judge_failed" if telemetry.judge.terminal and not telemetry.judge.success else None

    def native_passed(self):
        return self.env.rsr_telemetry.update()

    def actions(self):
        arm, lift, rotation = yield from self.grip_actions()
        centre, object_rotation, _, _, _ = self.object("target")
        home, home_rotation, _, _, top = self.object("folder_home")
        # Compensate the rotated whole geometry instead of increasing the drop.
        # Native impact, support, release and final orientation gates are unchanged.
        goal_centre, desired_rotation = placement_transform(
            self.env.rsr_telemetry.profile["points"],
            home,
            home_rotation,
            self.case.get("folder_place_rpy_deg", [0, 0, 0]),
        )
        delta = desired_rotation * object_rotation.inv()
        goal = goal_centre + delta.apply(arm.grasp_point() - centre)
        goal_rotation = delta * arm.pose()[1]
        yield from self.move(arm, goal + [0, 0, 0.08], goal_rotation, self.closed_hand, 150, "transfer_folder_to_home")
        yield from self.wait_pose(arm, "target", goal + [0, 0, 0.08], goal_rotation)
        yield from self.move(arm, goal, goal_rotation, self.closed_hand, 100, "lower_folder_above_home")
        yield from self.wait_pose(arm, "target", goal, goal_rotation)
        self.released = True
        self.gate.acquired.clear()
        self.gate.lifted.clear()
        self.grasp_hand.pop(arm.arm_key, None)
        start = self.hand[arm.grip_key].copy()
        self.phase = "open_folder_pinch_before_withdrawal"
        for i in range(30):
            self.check_held()
            yield self.command(arm, goal, goal_rotation, start + (i + 1) / 30 * (self.open_hand - start))
        retreat = goal + [0.12, 0, 0.06]
        yield from self.move(arm, retreat, goal_rotation, self.open_hand, 90, "withdraw_folder_fingers_from_edge")
        yield from self.wait_pose(arm, "target", retreat, goal_rotation)
        self.phase = "original_folder_support_release_stability"
        for _ in range(150):
            self.check_held()
            if self.native_passed():
                return
            yield self.command(arm, retreat, goal_rotation, self.open_hand)
        raise GraspFailure("original_folder_complete_task_not_passed")


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = FolderTask
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        telemetry = getattr(TASK_ENV, "rsr_telemetry", None)
        output = Path(os.environ["ROBORSR_EPISODE_DIR"])
        if telemetry is not None and output.exists():
            with gzip.open(output / "original_folder_native.jsonl.gz", "wt") as f:
                for row in telemetry.frames:
                    f.write(json.dumps(row, default=lambda x: x.tolist() if isinstance(x, np.ndarray) else x) + "\n")
            (output / "original_folder_judgement.json").write_text(json.dumps(telemetry.judge.result(), indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=(
            "--/app/extensions/fsWatcherEnabled=false --/app/settings/persistent=false "
            f"--/app/userConfigPath={os.environ['ROBORSR_KIT_USER_CONFIG']} "
            f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}"
        ),
        policy_module="scripts.dexhands.bench.wuji22_folder",
    )
