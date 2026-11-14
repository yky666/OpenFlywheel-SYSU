"""Full Wuji2.2 folder candidate, using the original substep/geometry judge."""

import gzip
import json
import os
from pathlib import Path

import numpy as np

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.grasp_gate import GraspFailure
from scripts.dexhands.bench.wuji22_phone import PhoneTask


class FolderTask(PhoneTask):
    prop_label = "folder"
    expected_task = "g1d_folder_return"

    def __init__(self, env):
        env.ensure_folder_measurements()
        super().__init__(env)

    def move(self, *args, **kwargs):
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
        allow_target_contact = held or self.released
        guard.scene_allowed_pairs = [
            (name, "folder")
            for name, *_ in guard.geometry.colliders
            if allow_target_contact and name.startswith(("r_thumb_", "r_index_"))
        ]
        yield from super().move(*args, **kwargs)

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
        delta = home_rotation * object_rotation.inv()
        # Whole-geometry target and actual object/hand transform, with 30 mm
        # release clearance; the original support/impact judge remains decisive.
        minimum = self.env.rsr_telemetry.profile["points"][:, 2].min()
        goal_centre = home + home_rotation.apply([0, 0, 0.00075 - minimum + 0.03])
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
