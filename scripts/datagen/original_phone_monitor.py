"""Strict runtime measurement; the auditor reconstructs it from saved raw data."""

import json
import os

import numpy as np

from scripts.datagen import original_phone_geometry as shape
from scripts.datagen.original_phone_contacts import NativeContacts, contact_metrics, forbidden_impulse

HOLD = 30


def as_np(value):
    return np.asarray(value.detach().cpu() if hasattr(value, "detach") else value, dtype=float)


def accepted_frame(raw, active, identity, phone, box, initial):
    metrics = shape.geometry_metrics(raw["phone_pose"], raw["box_pose"], phone, box)
    contacts = contact_metrics(active, **identity)
    speed = np.asarray(raw["velocities"], dtype=float)
    box_shift = float(np.linalg.norm(np.asarray(raw["box_pose"])[:3] - np.asarray(initial["box_pose"])[:3]))
    hand_gap = float(np.linalg.norm(np.asarray(raw["right_grasp_point"]) - np.asarray(raw["phone_pose"])[:3]))
    left_drift = float(np.max(np.abs(np.asarray(raw["left_arm_joints"]) - np.asarray(initial["left_arm_joints"]))))
    root = np.asarray(raw["robot_root_pose"])
    root0 = np.asarray(initial["robot_root_pose"])
    base_shift = float(np.linalg.norm(root[:3] - root0[:3]))
    base_angle = float((shape.rotation(root[3:]) * shape.rotation(root0[3:]).inv()).magnitude())
    stable = bool(
        np.all(np.linalg.norm(speed[:, :3], axis=1) < 0.02) and np.all(np.linalg.norm(speed[:, 3:], axis=1) < 0.15)
    )
    ok = bool(
        metrics["inside"]
        and metrics["centre_xy_error_m"] <= 0.02
        and abs(metrics["floor_gap_m"]) <= box["floor_contact_tolerance_m"]
        and metrics["phone_tilt_degrees"] < 10
        and metrics["box_tilt_degrees"] < 5
        and contacts["phone_box_contact"]
        and not contacts["phone_robot_contact"]
        and not contacts["box_robot_contact"]
        and not contacts["phone_cradle_contact"]
        and raw["right_gripper_open"] >= 0.9
        and hand_gap >= 0.10
        and stable
        and box_shift <= 0.01
        and left_drift <= 0.02
        and base_shift <= 0.001
        and base_angle <= np.deg2rad(0.1)
        and raw["sensor_error"] is None
    )
    return ok, dict(
        **metrics,
        **contacts,
        stable=stable,
        hand_clearance_m=hand_gap,
        box_displacement_m=box_shift,
        left_arm_drift_rad=left_drift,
        base_displacement_m=base_shift,
        base_rotation_rad=base_angle,
    )


class Monitor:
    def __init__(self, env):
        self.env, self.lm = env, env.scene_manager.layout_manager
        self.objects = {
            label: self.lm.get_scene_object(0, self.lm.get_instance_name(0, label))
            for label in ("phone", "box", "cradle")
        }
        self.phone, self.box = shape.profiles()
        self.asset_sha256 = shape.validate_assets(self.objects["phone"].usd_path, self.objects["box"].usd_path)
        self.identity = dict(
            phone_path=self.objects["phone"].usd_prim_path,
            box_path=self.objects["box"].usd_prim_path,
            cradle_path=self.objects["cradle"].usd_prim_path,
        )
        self.contacts = NativeContacts(env, **self.identity)
        self.identity["robot_paths"] = self.contacts.robot_paths
        rm = env.robot_manager
        self.right_robot = next(r for r in rm.robot_list if r.type == "target" and r.arm_name.startswith("right"))
        self.left_robot = next(r for r in rm.robot_list if r.type == "target" and r.arm_name.startswith("left"))
        self.key = rm.robot_key[rm.robot_list.index(self.right_robot)]
        self.left_key = rm.robot_key[rm.robot_list.index(self.left_robot)]
        self.origin = as_np(env.scene_manager.env_origins[0]).reshape(3)
        self.native_hand = None
        self.aurora_tcp = None
        if self.right_robot.asset_name == "g1d_aurora_lite_ws":
            from pathlib import Path

            from env.global_configs import ROBOTS_PATH
            from env.robot_manager.aurora_contract import registered_tcp_offset

            self.identity["finger_prefixes"] = tuple(f"right_aurora_{pad}_gel_link" for pad in ("positive", "negative"))
            self.aurora_tcp = registered_tcp_offset(
                Path(ROBOTS_PATH) / self.right_robot.asset_name / (self.right_robot.asset_name + ".urdf"), "right"
            )
        if self.right_robot.asset_name == "g1d_wuji_hand2_2":
            from scripts.g1d.native_hand import NativeHand

            self.native_hand = NativeHand(env, self.right_robot, "right")
            self.identity["finger_groups"] = self.native_hand.contact_groups(self.contacts.robot_paths)
        self.hand_open_calibration_m = [0.0112, 0.0332]
        if self.native_hand is not None and os.environ.get("ROBORSR_CASE_JSON"):
            case = json.loads(os.environ["ROBORSR_CASE_JSON"])
            low = float(case.get("hand_closed_gap_m", 0.0112))
            high = float(case.get("hand_release_gap_m", 0.0332))
            if not np.isfinite([low, high]).all() or not 0 < low < high < 0.15:
                raise ValueError("Invalid measured-gap calibration")
            self.hand_open_calibration_m = [low, high]
        self.initial = self.last = None
        self.last_step = -1
        self.last_payload = None
        self.stable_frames = 0
        self.frames, self.events = [], []
        self.initial_events = None
        self.metrics = {}
        self.held_lift_seen = False
        self.safety_violation = None
        self.baseline_active = None
        self.max_forbidden_impulse = 0.0
        self.forbidden_contact = None

    def pose(self, label):
        p, q = self.lm.get_instance_pose(0, label=label)
        return np.r_[as_np(p).reshape(3), as_np(q).reshape(4)]

    def measurement(self):
        robot = self.right_robot
        ee = as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index(robot.ee_link_name)])
        fingers = as_np(self.key.data.joint_pos[0, list(robot.gripper_joint_indices)])
        # G1-D's fixed two-finger mapping: -0.02 open, +0.0245 closed.
        opening = float(np.clip((0.0245 - fingers.mean()) / 0.0445, 0, 1))
        grasp_point = ee[:3] - self.origin + shape.rotation(ee[3:]).apply([0.12, 0, 0])
        if getattr(self, "aurora_tcp", None) is not None:
            from env.robot_manager.aurora_contract import MAX_OPENING_M

            opening = float(np.clip(fingers.sum() / MAX_OPENING_M, 0, 1))
            grasp_point = ee[:3] - self.origin + shape.rotation(ee[3:]).apply(self.aurora_tcp)
        if self.native_hand is not None:
            # Measured thumb/index query separation, not the commanded posture.
            low, high = self.hand_open_calibration_m
            opening = float(np.clip((self.native_hand.gap() - low) / (high - low), 0, 1))
            grasp_point = self.native_hand.midpoint()
        velocities = []
        for label in ("phone", "box"):
            obj = self.objects[label]
            velocities.append(
                np.r_[as_np(obj.get_linear_velocity()).reshape(3), as_np(obj.get_angular_velocity()).reshape(3)]
            )
        root_data = getattr(self.key.data, "root_link_pose_w", self.key.data.root_state_w[:, :7])
        root = as_np(root_data[0]).copy()
        root[:3] -= self.origin
        return dict(
            phone_pose=self.pose("phone"),
            box_pose=self.pose("box"),
            velocities=np.asarray(velocities),
            physics_time_s=float(self.env.sim.sim.current_time),
            right_gripper_open=opening,
            finger_positions=fingers,
            right_grasp_point=grasp_point,
            left_arm_joints=as_np(self.left_key.data.joint_pos[0, list(self.left_robot.arm_joint_indices)]),
            right_arm_joints=as_np(self.key.data.joint_pos[0, list(self.right_robot.arm_joint_indices)]),
            robot_root_pose=root,
            sensor_error=self.contacts.error,
        )

    def update(self):
        step = int(self.env.take_action_cnt[0])
        if step == self.last_step:
            return self.stable_frames >= HOLD
        payload = self.contacts.sample()
        self.last_payload = payload
        raw = self.measurement()
        raw["control_step"] = step
        if self.initial is None:
            self.initial = raw
            self.initial_events = payload
            self.baseline_active = dict(self.contacts.active)
        if step > 0:
            if any(int(b["control_step"]) != step for b in payload["batches"]):
                raw["sensor_error"] = "Native events cross a control-frame boundary"
            ok, self.metrics = accepted_frame(
                raw, self.contacts.active, self.identity, self.phone, self.box, self.initial
            )
            impulse, offending = forbidden_impulse(payload["batches"], self.identity, self.baseline_active)
            if impulse > self.max_forbidden_impulse:
                self.max_forbidden_impulse, self.forbidden_contact = impulse, offending
            start_bottom = float(shape.cloud(self.phone["points_local"], self.initial["phone_pose"])[:, 2].min())
            self.held_lift_seen |= self.metrics["held"] and self.metrics["phone_bottom_world_m"] >= start_bottom + 0.025
            table_top = float(np.asarray(self.initial["box_pose"])[2] - 0.03)
            if (
                self.metrics["left_arm_drift_rad"] > 0.02
                or self.metrics["base_displacement_m"] > 0.001
                or self.metrics["base_rotation_rad"] > np.deg2rad(0.1)
                or self.metrics["box_tilt_degrees"] >= 5
                or self.metrics["box_displacement_m"] > 0.01
                or self.metrics["phone_bottom_world_m"] < table_top - 0.01
            ):
                self.safety_violation = "Fixed-base/left-arm/box-support/drop invariant violated"
            if self.max_forbidden_impulse > 1e-6:
                self.safety_violation = "Forbidden robot contact: " + str(self.forbidden_contact)
            self.stable_frames = (
                self.stable_frames + 1 if ok and self.held_lift_seen and self.safety_violation is None else 0
            )
            self.frames.append(raw)
            self.events.append(payload)
        self.last, self.last_step = raw, step
        return self.stable_frames >= HOLD

    def summary(self):
        return dict(
            asset_sha256=self.asset_sha256,
            contact_identity=self.identity,
            hand_open_calibration_m=self.hand_open_calibration_m,
            final_metrics=self.metrics,
            strict_stable_frames=self.stable_frames,
            contact_sensor_error=self.contacts.error,
            held_lift_seen=bool(self.held_lift_seen),
            safety_violation=self.safety_violation,
            max_forbidden_impulse_ns=self.max_forbidden_impulse,
            forbidden_contact=self.forbidden_contact,
            geometry_profile_sha256=shape.sha256(shape.HERE / "original_phone_geometry_profile.json"),
            box_profile_sha256=shape.sha256(shape.HERE / "original_phone_box_profile.json"),
        )

    def privileged(self):
        self.update()
        rows = self.frames
        result = {
            k: np.asarray([r[k] for r in rows])
            for k in (
                "phone_pose",
                "box_pose",
                "velocities",
                "right_gripper_open",
                "finger_positions",
                "right_grasp_point",
                "left_arm_joints",
                "right_arm_joints",
                "robot_root_pose",
                "control_step",
                "physics_time_s",
            )
        }
        raw_json = dict(
            initial={k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in self.initial.items()},
            initial_events=self.initial_events,
            events=self.events,
            sensor_errors=[r["sensor_error"] for r in rows],
        )
        result["native_events_json"] = np.frombuffer(
            json.dumps(raw_json, separators=(",", ":")).encode(), dtype=np.uint8
        )
        times = np.r_[float(self.initial["physics_time_s"]), result["physics_time_s"]]
        result["timestamps"] = times[:-1] - times[0]
        result["measurement_timestamps"] = times[1:] - times[0]
        return result

    def close(self):
        self.contacts.close()


def read_state(env):
    """Expert interface: current raw poses/speeds plus object-specific bilateral contact."""
    monitor = env.phone_monitor
    monitor.update()
    raw = monitor.last
    contacts = contact_metrics(monitor.contacts.active, **monitor.identity)
    result = dict(monitor.metrics)
    result.update(contacts)
    result.update(
        phone_pose=np.asarray(raw["phone_pose"]).copy(),
        box_pose=np.asarray(raw["box_pose"]).copy(),
        phone_linear_velocity=np.asarray(raw["velocities"])[0, :3].copy(),
        phone_angular_velocity=np.asarray(raw["velocities"])[0, 3:].copy(),
        right_gripper_open=raw["right_gripper_open"],
        sensor_error=monitor.contacts.error,
        safety_violation=monitor.safety_violation,
    )
    return result
