"""Native bimanual-contact, particle and motion acceptance for standard cup data."""

import json

import numpy as np

from scripts.datagen.cup_acceptance import accepted_frame, forbidden_impulse, rotation
from scripts.datagen.original_phone_contacts import replay_events
from scripts.datagen.original_phone_monitor import as_np

TASK = "g1d_pour_beans_cup_to_cup"
ACCEPTANCE = "native_bimanual_particles_motion_v2"
HOLD = 30
STEP_LIM = 1500
TAIL = 90


def encode(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


class Episode:
    def __init__(self, env):
        self.env, self.hold = env, env.cup_hold
        self.hold.update()
        self.identity = dict(
            paths=dict(self.hold.paths),
            assignment=dict(self.hold.assignment),
            robot_paths=list(self.hold.contacts.robot_paths),
        )
        self.bboxes = {key: value.tolist() for key, value in self.hold.bboxes.items()}
        self.table = self.hold.table
        self.initial_events = self.hold.last_payload
        self.initial_time = float(env.sim.sim.current_time)
        self.initial_control = int(env.take_action_cnt[0])
        lm = env.scene_manager.layout_manager
        self.fluid = lm.get_scene_object(0, lm.get_instance_name(0, "beans"))
        self.initial_particle_count = len(self.particles())
        robots = sorted((r for r in env.robot_manager.robot_list if r.type == "target"), key=lambda r: r.arm_name)
        rm = env.robot_manager
        self.keys = [rm.process_name(name) for robot in robots for name in (robot.arm_name, robot.gripper_name)]
        initial = []
        for robot in robots:
            key = rm.robot_key[rm.robot_list.index(robot)]
            initial.extend(as_np(key.data.joint_pos[0, list(robot.arm_joint_indices)]).tolist())
            lo, hi = robot.gripper_scale
            value = float(as_np(key.data.joint_pos[0, list(robot.gripper_joint_indices)]).mean())
            opening = (value - lo) / (hi - lo) if robot.gripper_move["sign"] == 1 else (hi - value) / (hi - lo)
            initial.append(float(np.clip(opening, 0, 1)))
        self.initial_motor_state = np.asarray(initial)
        self.last_action, self.targets, self.frames, self.stable = None, [], [], 0
        self.reject = self.hold.contacts.error
        if env.num_envs != 1 or abs(float(env.dt) - 1 / 600) > 1e-12:
            self.reject = "Native granular cup collection requires one environment at 600 Hz"

    def particles(self):
        local = np.asarray(self.fluid.get_particle_positions()[0]).reshape(-1, 3)
        return rotation(as_np(self.fluid.init_ori)).apply(local) + as_np(self.fluid.init_pos).reshape(3)

    def actions(self):
        from scripts.g1d.bounded_cup_expert import actions

        iterator = actions(self.env)
        try:
            yield from iterator
        finally:
            iterator.close()

    def before_action(self, action):
        safety = self.env.bounded_cup_safety
        if safety.pending_action is None:
            checked = safety.check(action)
        else:
            for key, value in safety.pending_action.items():
                if not np.allclose(value, action[key], rtol=0, atol=1e-7):
                    raise RuntimeError("Cup data command differs from the fully checked motor target")
            checked = action
        self.last_action = np.concatenate([np.asarray(checked[key]).reshape(-1) for key in self.keys])

    def step(self):
        # Task success removes its trigger, so the task may stop sampling.
        # Capture this control's shared contact payload before Safety drains it.
        self.hold.update()
        self.env.bounded_cup_safety.observe()
        if self.last_action is None:
            raise RuntimeError("Missing sixteen-dimensional cup motor command")
        poses = {}
        for label in self.identity["paths"]:
            pos, quat = self.hold.lm.get_instance_pose(0, label=label)
            poses[label] = np.r_[as_np(pos), as_np(quat)].tolist()
        raw = dict(
            control_step=int(self.env.take_action_cnt[0]),
            physics_time_s=float(self.env.sim.sim.current_time),
            poses=poses,
            particles=self.particles().tolist(),
            events=self.hold.last_payload,
        )
        ok, metrics = accepted_frame(raw, self.hold.contacts.active, self.identity, self.table, self.bboxes)
        self.stable = self.stable + 1 if ok else 0
        self.final_metrics = metrics
        self.frames.append(raw)
        self.targets.append(self.last_action.copy())
        return ok

    def privileged(self):
        result = self.env.bounded_cup_safety.privileged()
        payload = dict(
            identity=self.identity,
            bboxes=self.bboxes,
            table_top_m=self.table,
            initial_events=self.initial_events,
            initial_time=self.initial_time,
            initial_control=self.initial_control,
            initial_particle_count=self.initial_particle_count,
            fluid_init_pos=as_np(self.fluid.init_pos),
            fluid_init_ori=as_np(self.fluid.init_ori),
            frames=self.frames,
        )
        result.update(
            native_cup_trace_json=np.frombuffer(json.dumps(payload, default=encode).encode(), dtype=np.uint8),
            motor_targets=np.asarray(self.targets, dtype=np.float32),
            initial_motor_state=self.initial_motor_state,
            timestamps=np.arange(len(self.frames)) / 30,
            measurement_timestamps=np.arange(1, len(self.frames) + 1) / 30,
        )
        return result

    def summary(self):
        return dict(
            task=TASK,
            executed_controls=len(self.frames),
            expert_failure=getattr(self.env, "cup_expert_failure", None),
            contact_identity=self.identity,
            table_top_m=self.table,
            strict_stable_frames=self.stable,
            final_metrics=getattr(self, "final_metrics", None),
        )


class ReplayEpisode(Episode):
    """Replay saved actions; no expert iterator or IK trajectory is created."""

    def __init__(self, env):
        super().__init__(env)
        from scripts.g1d.bounded_cup_expert import Safety

        self.env.bounded_cup_safety = Safety(env, self.hold.contacts, assignment=self.identity["assignment"])

    def actions(self):
        raise RuntimeError("Cup replay consumes recorded actions only")

    def summary(self):
        return dict(super().summary(), replay_mode="logged actions only; no expert generator created")


def _audit(privileged, quality, required_hold):
    from scripts.datagen.native_motion_audit import audit as audit_motion

    assert "native_motion_trace_json" in privileged, "Missing native cup motor trace"
    motion = audit_motion(privileged, quality)
    assert quality.get("expert_failure") is None, quality.get("expert_failure")
    assert quality["accepted"] and quality["task_success"]
    assert abs(float(quality["physics_dt"]) - 1 / 600) < 1e-12
    trace = json.loads(np.asarray(privileged["native_cup_trace_json"], dtype=np.uint8).tobytes())
    frames = trace["frames"]
    assert len(frames) == quality["frames"] and len(frames) >= required_hold
    assert trace["initial_events"]["sensor_error"] is None
    active, counter = replay_events({}, trace["initial_events"]["batches"])
    assert counter == trace["initial_events"]["callback_end_id"]
    baseline, stable, airborne_seen, maximum = dict(active), 0, False, 0.0
    last_time = trace["initial_time"]
    for index, raw in enumerate(frames):
        assert raw["control_step"] == trace["initial_control"] + index + 1
        assert abs(raw["physics_time_s"] - last_time - 1 / 30) <= 1e-6
        last_time = raw["physics_time_s"]
        assert len(raw["particles"]) == trace["initial_particle_count"] > 0
        events = raw["events"]
        assert events["sensor_error"] is None
        assert all(int(batch["control_step"]) == raw["control_step"] for batch in events["batches"])
        maximum = max(maximum, forbidden_impulse(events["batches"], trace["identity"], baseline))
        assert maximum <= 1e-6, ("Forbidden native robot contact", maximum)
        active, counter = replay_events(active, events["batches"], counter)
        assert counter == events["callback_end_id"]
        ok, metrics = accepted_frame(raw, active, trace["identity"], trace["table_top_m"], trace["bboxes"])
        airborne_seen |= metrics["held"] and metrics["airborne"]
        if airborne_seen:
            assert metrics["held"] and metrics["airborne"], (index, metrics)
        stable = stable + 1 if ok else 0
    assert counter > 0 and airborne_seen and stable >= required_hold
    return dict(
        hold_frames=stable,
        native_callbacks=counter,
        final_particles=metrics,
        max_forbidden_impulse_ns=maximum,
        independent_native_motion=motion,
    )


def audit(privileged, quality):
    assert quality["acceptance_version"] == ACCEPTANCE and quality["hold_frames"] == HOLD
    return _audit(privileged, quality, HOLD)


def audit_native(privileged, quality):
    """Task's instantaneous native terminal criterion; standard data still needs 30 frames."""
    return _audit(privileged, quality, 1)
