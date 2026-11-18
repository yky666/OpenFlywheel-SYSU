"""Wuji2.2 native folder insertion using the registered blue three-slot rack."""

import gzip
import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.grasp_gate import GraspFailure
from scripts.dexhands.bench.wuji22_folder import FolderTask


def initial_layout_report(layout, poses):
    """Compare settled body roots with the selected frozen layout."""
    checks = {}
    for label in ("folder", "file_rack"):
        entry = next(item for group in layout["Rigid"].values() for item in group if item["label"] == label)
        measured = np.asarray(poses[label], float)
        expected_rotation = Rotation.from_quat(entry["default_ori"], scalar_first=True)
        measured_rotation = Rotation.from_quat(measured[3:], scalar_first=True)
        distance = float(np.linalg.norm(measured[:3] - entry["default_pos"]))
        angle = float(np.degrees((measured_rotation * expected_rotation.inv()).magnitude()))
        checks[label] = dict(
            expected_pose_world_wxyz=[*entry["default_pos"], *entry["default_ori"]],
            measured_pose_world_wxyz=measured.tolist(),
            position_error_m=distance,
            angle_error_deg=angle,
            passed=bool(distance <= 0.003 and angle <= 2.0),
        )
    return dict(passed=all(check["passed"] for check in checks.values()), objects=checks)


def rack_folder_pose(rack_position, rack_rotation, points, clearance):
    """Keep the grasped near edge uppermost and the whole folder above the slot floor."""
    from scripts.objects.file_rack_geometry import FLOOR, HEIGHT, slot_bounds

    turn = Rotation.from_matrix([[0, 0, -1], [1, 0, 0], [0, -1, 0]])
    rotation = rack_rotation * turn
    lo, hi = np.asarray(slot_bounds(1), float)
    centre = (lo + hi) / 2
    centre[2] = FLOOR - HEIGHT / 2 - turn.apply(points)[:, 2].min() + clearance
    return np.asarray(rack_position) + rack_rotation.apply(centre), rotation


class RackTask(FolderTask):
    expected_task = "g1d_folder_return_to_rack"
    support_label = "file_rack"

    def refresh_folder_guard(self, arm):
        from scripts.dexhands.bench.hand_mesh_screen import object_hull
        from scripts.g1d.rack_native import rack_floor_contacts

        guard = self.arm_mesh_guard
        folder = object_hull(self, "folder")
        rack = object_hull(self, "file_rack", separate=True)
        for index, piece in enumerate(rack):
            piece.update(name="file_rack/" + str(index), label="file_rack")
        table = dict(self.table_hull, label="room")
        guard.scene_obstacles = [table, *rack]
        guard.scene_carried = []
        held = arm.arm_key in self.grasp_hand
        if held:
            position, rotation = arm.pose()
            supports = {}
            if not self.verified_lift:
                supports[table["name"]] = dict(
                    initial_bottom_z=float(folder["lo"][2]),
                    until_bottom_z=float(table["hi"][2] + 2 * guard.geometry.margin),
                    initial_center_xy=folder["vertices"].mean(0)[:2].tolist(),
                )
            if getattr(self, "rack_seating", False):
                rack_position, rack_rotation, *_ = self.object("file_rack")
                pose = np.r_[rack_position, rack_rotation.as_quat(scalar_first=True)]
                supports.update(
                    rack_floor_contacts(guard.scene_obstacles, pose, folder["vertices"], guard.geometry.margin)
                )
            guard.scene_carried = [
                dict(
                    name="folder",
                    anchor_link=arm.robot.ee_link_name,
                    vertices_local=rotation.inv().apply(folder["vertices"] - position),
                    support_contacts=supports,
                )
            ]
        else:
            guard.scene_obstacles.append(folder)
        allow_contact = held or self.released or getattr(self, "inserting_index", False)
        guard.scene_allowed_pairs = [
            (name, "folder")
            for name, *_ in guard.geometry.colliders
            if allow_contact and self.telemetry.mapping["right"].get(name) in self.grasp_digits
        ]

    def move_payload(self, arm, centre, orientation, phase, controls=120):
        actual_centre, actual_orientation, *_ = self.object("target")
        turn = orientation * actual_orientation.inv()
        point = np.asarray(centre) + turn.apply(arm.grasp_point() - actual_centre)
        hand_rotation = turn * arm.pose()[1]
        hand = self.grasp_hand[arm.arm_key]
        yield from self.move(arm, point, hand_rotation, hand, controls, phase)
        yield from self.wait_pose(arm, "target", point, hand_rotation)
        return point, hand_rotation

    def actions(self):
        self.phase = "check_settled_frozen_layout"
        yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
        layout = self.env.scene_manager.layout_manager.saved_layouts[0]
        poses = {label: self.env.rsr_telemetry.pose(label) for label in ("folder", "file_rack")}
        report = initial_layout_report(layout, poses)
        self.planning_reports["initial_layout_admission"] = report
        if not report["passed"]:
            raise GraspFailure("settled_objects_departed_frozen_layout")
        arm, _, _ = yield from self.grip_actions()
        rack_position, rack_rotation, *_ = self.object("file_rack")
        points = self.env.rsr_telemetry.profile["points"]
        centre, orientation = rack_folder_pose(rack_position, rack_rotation, points, 0.025)
        actual, actual_orientation, _, _, _ = self.object("target")
        # First raise without turning so the full folder can rotate above the table.
        radius = float(np.linalg.norm(points, axis=1).max())
        safe_z = max(actual[2], self.table + radius + 0.04)
        raised = np.array([actual[0], actual[1], safe_z])
        yield from self.move_payload(arm, raised, actual_orientation, "raise_folder_for_upright_turn")
        yield from self.move_payload(arm, raised, orientation, "turn_folder_near_edge_up")
        # Enter over the low front lip, keeping below the tall back panel.
        from scripts.objects.file_rack_geometry import DEPTH, FLOOR, FRONT_HEIGHT, HEIGHT

        local_points = rack_rotation.inv().apply(orientation.apply(points))
        local_front = rack_rotation.inv().apply(centre - rack_position)
        local_front[1] = -DEPTH / 2 - np.ptp(local_points[:, 1]) / 2 - 0.02
        local_front[2] = FLOOR - HEIGHT / 2 - local_points[:, 2].min() + FRONT_HEIGHT + 0.025
        front = rack_position + rack_rotation.apply(local_front)
        yield from self.move_payload(arm, front, orientation, "align_folder_at_front_opening", 150)
        local_inside = rack_rotation.inv().apply(centre - rack_position)
        local_inside[2] = local_front[2]
        inside = rack_position + rack_rotation.apply(local_inside)
        yield from self.move_payload(arm, inside, orientation, "enter_middle_slot_over_front_lip", 120)
        self.rack_seating = True
        goal, goal_rotation = yield from self.move_payload(
            arm, centre, orientation, "lower_folder_into_middle_slot", 150
        )
        floor_centre, orientation = rack_folder_pose(rack_position, rack_rotation, points, 0.0005)
        goal, goal_rotation = yield from self.move_payload(
            arm, floor_centre, orientation, "seat_folder_on_rack_floor", 90
        )
        self.phase = "rack_supported_release_dwell"
        for _ in range(20):
            self.check_held()
            yield self.command(arm, goal, goal_rotation, self.grasp_hand[arm.arm_key])
        self.released = True
        self.gate.acquired.clear()
        self.gate.lifted.clear()
        self.grasp_hand.pop(arm.arm_key, None)
        start = self.hand[arm.grip_key].copy()
        self.phase = "release_folder_in_middle_slot"
        for index in range(45):
            self.check_held()
            yield self.command(arm, goal, goal_rotation, start + (index + 1) / 45 * (self.open_hand - start))
        retreat = goal + [0, -0.10, 0.08]
        yield from self.move(arm, retreat, goal_rotation, self.open_hand, 90, "withdraw_from_middle_slot")
        yield from self.wait_pose(arm, "target", retreat, goal_rotation)
        self.phase = "rack_support_release_stability"
        for _ in range(150):
            self.check_held()
            if self.native_passed():
                return
            yield self.command(arm, retreat, goal_rotation, self.open_hand)
        raise GraspFailure("native_blue_rack_complete_task_not_passed")


def eval_one_episode(TASK_ENV, model_client):
    previous = base.CupPour
    try:
        base.CupPour = RackTask
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = previous
        telemetry = getattr(TASK_ENV, "rsr_telemetry", None)
        output = Path(os.environ["ROBORSR_EPISODE_DIR"])
        if telemetry is not None and output.exists():
            with gzip.open(output / "original_folder_native.jsonl.gz", "wt") as stream:
                for row in telemetry.frames:
                    stream.write(
                        json.dumps(
                            row, default=lambda value: value.tolist() if isinstance(value, np.ndarray) else value
                        )
                        + "\n"
                    )
            (output / "original_folder_judgement.json").write_text(json.dumps(telemetry.judge.result(), indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    base.demo.main(
        extra_kit_args=(
            "--/app/extensions/fsWatcherEnabled=false --/app/settings/persistent=false "
            f"--/app/userConfigPath={os.environ['ROBORSR_KIT_USER_CONFIG']} "
            f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu}"
        ),
        policy_module="scripts.dexhands.bench.wuji22_rack",
    )
