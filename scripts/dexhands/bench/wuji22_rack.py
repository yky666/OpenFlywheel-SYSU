"""Wuji2.2 native folder insertion using the registered blue three-slot rack."""

import gzip
import hashlib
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

    def __init__(self, env):
        super().__init__(env)
        if self.case.get("rack_extended_horizon") is True:
            judge = env.rsr_telemetry.judge
            frozen_limit = judge.spec["max_steps"]
            if not frozen_limit < env.step_lim <= 5400:
                raise ValueError("Rack diagnostic horizon must extend the frozen limit up to 5400 controls")
            judge.spec = dict(judge.spec, max_steps=env.step_lim)
            self.validation_scope = "extended_horizon_debug"
            self.planning_reports["native_horizon"] = dict(
                frozen_protocol_max_steps=frozen_limit,
                configured_max_steps=env.step_lim,
            )
        self.column_height_m = float(self.case.get("rack_column_height_m", 0.0))
        if not np.isfinite(self.column_height_m) or not 0 <= self.column_height_m <= 0.42:
            raise ValueError("Native rack column height must stay within0..0.42metres")
        self.grip_column_assist_m = float(self.case.get("rack_grip_column_assist_m", 0.0))
        if (
            not np.isfinite(self.grip_column_assist_m)
            or not 0 <= self.grip_column_assist_m <= min(0.06, self.column_height_m)
            or (self.grip_column_assist_m and not self.case.get("archived_rack_prefix"))
        ):
            raise ValueError("Rack grip assist needs a verified replay and a bounded column target up to 0.06m")
        auxiliary = self.case.get("auxiliary_action_keys", [])
        if self.column_height_m and auxiliary != ["lift_joint_state"]:
            raise ValueError("Column-assisted rack episodes require the recorded native lift channel")
        if auxiliary:
            self.hold["lift_joint_state"] = np.array([self.column_position()])

    def column_position(self):
        key = self.active_arm.key
        indices = [key.joint_names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]
        return float(base.demo.as_np(key.data.joint_pos[0, indices]).sum())

    def lift_column(self, height):
        """Use the original G1-D lift interface and certify both arms and payload."""
        if not np.isfinite(height) or not 0 <= height <= 0.42:
            raise GraspFailure("native_column_height_out_of_bounds")
        from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance

        arm = self.active_arm
        self.refresh_folder_guard(arm)
        guard = self.arm_mesh_guard
        scene = RoomClearance(guard.geometry, [dict(item, label="room") for item in guard.scene_obstacles])
        start = self.column_position()
        controls = max(60, int(np.ceil(1.875 * abs(height - start) * 30 / 0.05)))
        self.phase = "native_column_raise_for_rack"
        for progress in np.arange(1, controls + 1) / controls:
            self.check_held()
            value = start + (height - start) * progress**3 * (10 + progress * (-15 + 6 * progress))
            self.refresh_folder_guard(arm)
            guard = self.arm_mesh_guard
            joints, base_pose = guard.snapshot(arm)
            target = dict(joints, LZ_mt_Joint=value / 2, LZ_it_Joint=value / 2)
            for side in ("left", "right"):
                clear, proof = guard.geometry.certify_segment(
                    joints,
                    target,
                    base_pose,
                    side,
                    obstacles=guard.scene_obstacles,
                    allowed_pairs=guard.scene_allowed_pairs,
                    carried=guard.scene_carried,
                )
                self.planning_reports["native_column_" + side + "_sweep"] = dict(passed=clear, **proof)
                if not clear:
                    raise GraspFailure("native_column_" + side + "_sweep_rejected")
            clearance = scene.check(guard.geometry.world(target, base_pose)[0])
            self.planning_reports["native_column_scene_clearance"] = clearance
            if not clearance["passed"]:
                raise GraspFailure("native_column_whole_body_scene_rejected")
            self.hold["lift_joint_state"] = np.array([value])
            yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
        self.phase = "verify_native_column_arrival"
        settled = 0
        key = arm.key
        indices = [key.joint_names.index(name) for name in ("LZ_mt_Joint", "LZ_it_Joint")]
        for _ in range(150):
            self.check_held()
            velocity = float(base.demo.as_np(key.data.joint_vel[0, indices]).sum())
            settled = settled + 1 if abs(self.column_position() - height) <= 0.002 and abs(velocity) <= 0.005 else 0
            if settled >= 15:
                return
            yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
        raise GraspFailure("native_column_arrival_not_confirmed")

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

    def replay_rack_grip(self, receipt):
        """Play the recorded approach and rebuild its final grip from native loads."""
        import h5py

        directory = Path(receipt["directory"])
        source = directory / "control_prefix.hdf5"
        with source.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != receipt["sha256"]:
                raise GraspFailure("archived_rack_digest_mismatch")
        phase_bytes = (directory / "phases.json").read_bytes()
        if hashlib.sha256(phase_bytes).hexdigest() != receipt["phases_sha256"]:
            raise GraspFailure("archived_rack_phases_digest_mismatch")
        phases = json.loads(phase_bytes)
        boundary = len(phases) - 1
        if not 1 < boundary < self.env.step_lim or phases[-1] != "lift_verified_folder_feedback":
            raise GraspFailure("archived_rack_lift_boundary_mismatch")
        grip_start = boundary
        while grip_start > 1 and phases[grip_start - 1] == "verify_grip_target":
            grip_start -= 1
        if boundary - grip_start < self.gate.hold_frames - 1:
            raise GraspFailure("archived_rack_grip_window_missing")

        keys = base.state_keys(self.env, self.case.get("auxiliary_action_keys", []))
        with h5py.File(source, "r") as data:
            archived_case = json.loads(data["additional_info/case"][()])
            fields = (
                "embodiment",
                "task",
                "runtime_task",
                "env_cfg",
                "seed",
                "layout_sha256",
                "asset_urdf_sha256",
                "camera_config_sha256",
                "auxiliary_action_keys",
                "pinch_plan",
                "forehand_grasp_frame",
                "grasp_contact_groups",
                "required_grasp_digits",
            )
            if any(archived_case.get(field) != self.case.get(field) for field in fields):
                raise GraspFailure("archived_rack_configuration_mismatch")
            commands = {key: data["action"][key + "s"][:] for key in keys}
            states = {key: data["state"][key + "s"][:] for key in keys}
            centres = data["privileged/cup_centres"][:, 0]
        if (
            any(
                commands[key].shape[0] != boundary
                or states[key].shape[0] != boundary + 1
                or not np.isfinite(commands[key]).all()
                or not np.isfinite(states[key]).all()
                for key in keys
            )
            or centres.shape != (boundary + 1, 3)
            or not np.isfinite(centres).all()
        ):
            raise GraspFailure("invalid_archived_rack_trajectory")

        arm = self.active_arm
        arm.REACH = np.asarray(self.case["forehand_grasp_frame"]["grasp_reference_hand_frame_m"], float)
        for step in range(1, boundary + 1):
            self.phase = phases[step] if step < boundary else "verify_grip_target"
            measured = self.replay_observed_state
            if (
                any(
                    not np.isfinite(measured[key]).all()
                    or np.max(np.abs(np.asarray(measured[key]).reshape(-1) - states[key][step].reshape(-1)))
                    > (0.002 if key == "lift_joint_state" else 0.025)
                    for key in keys
                )
                or np.linalg.norm(self.object("target")[0] - centres[step]) > 0.005
            ):
                raise GraspFailure(f"archived_rack_live_state_diverged_{step}")
            self.check_held()
            if step >= grip_start and "target" not in self.gate.acquired:
                self.gate.sample("target", step, self.telemetry.sample()["target"], "grip")
            if step == boundary:
                break
            action = {key: target[step].reshape(-1).copy() for key, target in commands.items()}
            for side in self.arms:
                key = side.arm_key
                self.velocity[key] = (action[key] - self.hold[key]) * 30
            self.hold.update({key: action[key].copy() for key in self.hold})
            self.hand.update({key: action[key].copy() for key in self.hand})
            yield action

        if "target" not in self.gate.acquired:
            raise GraspFailure("archived_rack_grip_not_reverified")
        self.check_held()
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        self.planning_reports["rack_prefix_reexecution"] = dict(steps=boundary, native_grasp_reverified=True)
        if self.grip_column_assist_m:
            self.planning_reports["rack_grip_column_assist"] = dict(requested_column_height_m=self.grip_column_assist_m)
            yield from self.lift_column(self.grip_column_assist_m)
        rotation = arm.pose()[1]
        lift = arm.grasp_point().copy() + [0, 0, float(self.pinch_plan.get("lift_height_m", 0.12))]
        yield from self.move(arm, lift, rotation, self.closed_hand, 120, "lift_verified_folder")
        yield from self.wait_for_grasp(arm, "target", rotation, lift, "lift")
        self.verified_lift = True
        return arm, lift, rotation

    def actions(self):
        self.phase = "check_settled_frozen_layout"
        yield {key: value.copy() for key, value in (self.hold | self.hand).items()}
        layout = self.env.scene_manager.layout_manager.saved_layouts[0]
        poses = {label: self.env.rsr_telemetry.pose(label) for label in ("folder", "file_rack")}
        report = initial_layout_report(layout, poses)
        self.planning_reports["initial_layout_admission"] = report
        if not report["passed"]:
            raise GraspFailure("settled_objects_departed_frozen_layout")
        receipt = self.case.get("archived_rack_prefix")
        arm, _, _ = yield from (self.replay_rack_grip(receipt) if receipt else self.grip_actions())
        if self.column_height_m:
            yield from self.lift_column(self.column_height_m)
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
