"""Standard collector plugin for one original-platform phone-box demonstration."""

import json

import numpy as np

from scripts.datagen import original_phone_geometry as shape
from scripts.datagen.original_phone_contacts import forbidden_impulse, replay_events
from scripts.datagen.original_phone_monitor import HOLD, accepted_frame, as_np

TASK = "g1d_put_phone_into_the_box"
ACCEPTANCE = "original_platform_native_contacts_cavity_motion_v3"
STEP_LIM = 1500
# Observe delayed settling after the unchanged expert trajectory. Acceptance still
# requires30 consecutive real contact/cavity samples; successful episodes stop early.
TAIL = 180


class Episode:
    def __init__(self, env):
        self.env = env
        self.monitor = env.phone_monitor
        self.monitor.update()
        self.last_action, self.targets = None, []
        rm = env.robot_manager
        robots = sorted((r for r in rm.robot_list if r.type == "target"), key=lambda r: r.arm_name)
        self.keys = [rm.process_name(name) for r in robots for name in (r.arm_name, r.gripper_name)]
        initial = []
        for robot in robots:
            key = rm.robot_key[rm.robot_list.index(robot)]
            initial.extend(as_np(key.data.joint_pos[0, list(robot.arm_joint_indices)]).tolist())
            lo, hi = robot.gripper_scale
            value = float(as_np(key.data.joint_pos[0, list(robot.gripper_joint_indices)]).mean())
            opening = (value - lo) / (hi - lo) if robot.gripper_move["sign"] == 1 else (hi - value) / (hi - lo)
            initial.append(float(np.clip(opening, 0, 1)))
        self.initial_motor_state = np.asarray(initial)
        self.reject = None
        if env.num_envs != 1:
            self.reject = "Strict native-contact collection requires one environment"
        if self.monitor.contacts.error:
            self.reject = "Native contact callback failed: " + self.monitor.contacts.error

    def actions(self):
        from scripts.datagen.original_phone_expert import actions

        iterator = actions(self.env)
        try:
            for action in iterator:
                self.last_action = np.concatenate([np.asarray(action[key]).reshape(-1) for key in self.keys])
                yield action
        finally:
            iterator.close()

    def before_action(self, action):
        safety = self.env.original_phone_safety
        if safety.pending_action is None:
            checked = safety.check(action)  # Includes actual post-script hold actions.
        else:
            for key, value in safety.pending_action.items():
                if not np.allclose(value, action[key], rtol=0, atol=1e-7):
                    raise RuntimeError("Recorded command differs from the prechecked phone action")
            checked = action
        self.last_action = np.concatenate([np.asarray(checked[key]).reshape(-1) for key in self.keys])

    def step(self):
        self.monitor.update()
        self.env.original_phone_safety.observe()
        if self.last_action is None:
            raise RuntimeError("No native 16D motor targets were recorded")
        self.targets.append(self.last_action.copy())
        return self.monitor.stable_frames > 0

    def privileged(self):
        result = self.monitor.privileged()
        result.update(self.env.original_phone_safety.privileged())
        result["motor_targets"] = np.asarray(self.targets, dtype=np.float32)
        result["initial_motor_state"] = self.initial_motor_state
        return result

    def summary(self):
        return dict(**self.monitor.summary(), expert_failure=getattr(self.env, "original_phone_expert_failure", None))


class ReplayEpisode(Episode):
    """Observe saved motor actions without creating or advancing expert trajectories."""

    def __init__(self, env):
        super().__init__(env)
        from scripts.g1d.bounded_cup_expert import Safety

        self.safety = env.original_phone_safety = Safety(
            env, self.monitor.contacts, labels=("phone", "box", "cradle"), assignment={"phone": "right"}
        )

    def actions(self):
        raise RuntimeError("Replay must consume recorded actions only")

    def before_action(self, action):
        checked = self.safety.check(action)
        self.last_action = np.concatenate([np.asarray(checked[key]).reshape(-1) for key in self.keys])

    def summary(self):
        return dict(super().summary(), replay_mode="logged actions only; expert generator never created")


def audit(privileged, quality):
    from scripts.datagen.native_motion_audit import audit as audit_motion

    motion = audit_motion(privileged, quality)
    return dict(audit_contact_geometry(privileged, quality), native_motion_audit=motion)


def audit_contact_geometry(privileged, quality):
    """Original raw contact/cavity/clock audit, also independently tested in isolation."""
    phone, box = shape.profiles()
    assert quality.get("expert_failure") is None, quality.get("expert_failure")
    assert quality["asset_sha256"] == {"phone": phone["source_object_sha256"], "box": box["object_sha256"]}
    assert quality["geometry_profile_sha256"] == shape.sha256(shape.HERE / "original_phone_geometry_profile.json")
    assert quality["box_profile_sha256"] == shape.sha256(shape.HERE / "original_phone_box_profile.json")
    n = quality["frames"]
    assert n >= HOLD
    raw_json = json.loads(np.asarray(privileged["native_events_json"], dtype=np.uint8).tobytes())
    initial = raw_json["initial"]
    active, counter = replay_events({}, raw_json["initial_events"]["batches"])
    assert counter == raw_json["initial_events"]["callback_end_id"]
    baseline_active = dict(active)
    assert raw_json["initial_events"]["sensor_error"] is None
    assert len(raw_json["events"]) == n and len(raw_json["sensor_errors"]) == n
    expected_shapes = dict(
        phone_pose=(n, 7),
        box_pose=(n, 7),
        velocities=(n, 2, 6),
        right_gripper_open=(n,),
        finger_positions=(n, 2),
        right_grasp_point=(n, 3),
        left_arm_joints=(n, 7),
        right_arm_joints=(n, 7),
        robot_root_pose=(n, 7),
        control_step=(n,),
        physics_time_s=(n,),
    )
    for key, expected in expected_shapes.items():
        assert np.asarray(privileged[key]).shape == expected, (key, np.asarray(privileged[key]).shape)
        assert np.isfinite(privileged[key]).all(), key
    np.testing.assert_array_equal(privileged["control_step"], np.arange(1, n + 1))
    times = np.r_[initial["physics_time_s"], privileged["physics_time_s"]]
    np.testing.assert_allclose(np.diff(times), 1 / 30, rtol=0, atol=1e-6)
    np.testing.assert_allclose(privileged["timestamps"], times[:-1] - times[0], rtol=0, atol=1e-12)
    np.testing.assert_allclose(privileged["measurement_timestamps"], times[1:] - times[0], rtol=0, atol=1e-12)
    motors = np.asarray(privileged["motor_targets"], dtype=float)
    motor0 = np.asarray(privileged["initial_motor_state"], dtype=float)
    assert motors.shape == (n, 16) and motor0.shape == (16,) and np.isfinite(motors).all()
    np.testing.assert_allclose(motors[:, :8], np.broadcast_to(motor0[:8], (n, 8)), rtol=0, atol=1e-6)
    rates = np.abs(np.diff(np.vstack([motor0, motors]), axis=0)) / np.diff(times)[:, None]
    max_arm_rate = float(rates[:, 8:15].max())
    command_rate_limit = 0.8
    if "native_motion_trace_json" in privileged:
        from scripts.datagen.native_motion_audit import recorded_motion_limits

        motion_trace = json.loads(np.asarray(privileged["native_motion_trace_json"], dtype=np.uint8).tobytes())
        recorded_motion_limits(motion_trace)  # Validate the recorded speed profile, independently of process settings.
        command_rate_limit *= float(motion_trace.get("requested_physical_speed_scale", 1.0))
    assert max_arm_rate <= command_rate_limit + 1e-5, max_arm_rate
    assert np.all((motors[:, [7, 15]] >= 0) & (motors[:, [7, 15]] <= 1))
    measured = np.vstack([np.asarray(initial["right_arm_joints"]), privileged["right_arm_joints"]])
    measured_rate = float((np.abs(np.diff(measured, axis=0)) / np.diff(times)[:, None]).max())
    stable, metrics = 0, []
    callback_seen = False
    lifted = False
    held_lift = False
    start_bottom = shape.geometry_metrics(initial["phone_pose"], initial["box_pose"], phone, box)[
        "phone_bottom_world_m"
    ]
    for i, payload in enumerate(raw_json["events"]):
        assert payload["sensor_error"] is None and raw_json["sensor_errors"][i] is None
        assert all(int(b["control_step"]) == i + 1 for b in payload["batches"])
        impulse, offending = forbidden_impulse(payload["batches"], quality["contact_identity"], baseline_active)
        assert impulse <= 1e-6, ("Forbidden robot contact", impulse, offending)
        callback_seen |= bool(payload["batches"])
        active, counter = replay_events(active, payload["batches"], counter)
        assert counter == payload["callback_end_id"]
        raw = {k: np.asarray(privileged[k])[i] for k in expected_shapes}
        raw["sensor_error"] = raw_json["sensor_errors"][i]
        ok, values = accepted_frame(raw, active, quality["contact_identity"], phone, box, initial)
        lifted |= values["phone_bottom_world_m"] >= start_bottom + 0.025
        held_lift |= values["held"] and values["phone_bottom_world_m"] >= start_bottom + 0.025
        assert values["left_arm_drift_rad"] <= 0.02 and values["base_displacement_m"] <= 0.001
        assert values["base_rotation_rad"] <= np.deg2rad(0.1)
        assert values["box_tilt_degrees"] < 5 and values["box_displacement_m"] <= 0.01
        assert values["phone_bottom_world_m"] >= initial["box_pose"][2] - 0.04
        stable = stable + 1 if ok and held_lift else 0
        metrics.append(values)
    assert callback_seen, "No native contact callbacks during recorded actions"
    assert lifted, "Phone never left its cradle by 25 mm"
    assert held_lift, "No object-specific bilateral right-finger contact during lift"
    assert stable >= HOLD, metrics[-1]
    assert quality["accepted"] and quality["task_success"]
    return dict(
        hold_frames=stable,
        max_final_centre_xy_error_m=max(m["centre_xy_error_m"] for m in metrics[-HOLD:]),
        min_final_cavity_xy_margin_m=min(m["cavity_xy_margin_m"] for m in metrics[-HOLD:]),
        native_callbacks=counter,
        phone_lift_verified=lifted,
        max_command_arm_rate_rad_s=max_arm_rate,
        command_arm_rate_limit_rad_s=command_rate_limit,
        audit_acceptance_version=ACCEPTANCE,
        max_measured_arm_rate_rad_s=measured_rate,
        max_command_finger_rate_m_s=float(rates[:, 15].max() * 0.0445),
    )
