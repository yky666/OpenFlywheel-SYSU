"""Native screw measurements independent of expert completion flags."""

import json
from pathlib import Path

import numpy as np

from scripts.g1d import scripted_demo as demo

from .judge import Judge
from .robot import SafeRobot
from .tabletop_screw import task_spec
from .unscrew_audit import reconstruct


def configure_screw_contacts(env, *, reset=False):
    """Bind sensors during reset so real settling contacts verify reporting."""
    model = next(r.asset_name for r in env.robot_manager.robot_list if r.type == "target")
    evidence, finger_links = None, None
    if model == "g1d_wuji_hand2_2":
        from .dexterous_evidence import source_evidence, validate

        evidence = source_evidence(model)
        _, mapping, _ = validate(evidence)
        finger_links = set(mapping["left"]) | set(mapping["right"])
    elif model != "g1d":
        raise ValueError("No validated screw contact adapter for " + model)
    lm = env.scene_manager.layout_manager
    obj = lm.get_scene_object(0, lm.get_instance_name(0, "bottle"))
    paths = [obj.usd_prim_path + "/" + n for n in ("bottle", "cap")]
    contacts = env.rsr_contacts
    if (
        reset
        or contacts.view is None
        or getattr(contacts, "target_paths", None) != paths
        or getattr(contacts, "intentional_finger_links", None) != finger_links
    ):
        contacts.close_native()
        contacts.configure_paths(paths, finger_links=finger_links)
        if evidence is not None:
            contacts.enable_native(env)
    else:
        # Settling verifies sensor operation, but is outside the policy audit.
        contacts.max_forbidden_impulse = contacts.target_max_impulse = 0.0
        contacts.forbidden_link = None
        contacts.sample()
    return evidence


class RawTelemetry:
    def update(self):
        step = int(self.env.take_action_cnt[0]) - 1
        if step < 0 or step == self.last:
            return self.judge.success
        self.last = step
        frame = self.measure()
        self.judge.update(frame, step)
        if not self.env.rsr_contacts.seen:
            self.judge.fail("contact_sensor_unverified")
        self.frames.append(dict(step=step, metrics=frame, judgement=self.judge.result()))
        with self.stream.open("a") as stream:
            stream.write(json.dumps(self.frames[-1]) + "\n")
        if self.judge.terminal and not self.judge.success:
            self.env.success[0] = False
        return self.judge.success


class ScrewTelemetry(RawTelemetry):
    def __init__(self, env):
        self.env = env
        self.robot = SafeRobot(env)
        lm = env.scene_manager.layout_manager
        self.obj = lm.get_scene_object(0, lm.get_instance_name(0, "bottle"))
        self.dexterous_hand_evidence = configure_screw_contacts(env)
        self.judge = Judge(task_spec())
        self.last = -1
        self.frames = []
        self.actions = []
        self.states = []
        self.stream = Path(env.unscrew_output) / f"measurements_{env.current_env_seed_map.get(0, 0)}.jsonl"
        self.stream.touch(exist_ok=False)
        self.obj.update_mechanism(-1)

    def bodies(self):
        view = self.obj.body_view
        p = demo.as_np(view.get_transforms()).reshape(4, 7)
        v = demo.as_np(view.get_velocities()).reshape(4, 6)
        origin = demo.as_np(self.env.scene_manager.env_origins[0])
        return {
            name: dict(
                pose=[*(x[:3] - origin), x[6], *x[3:6]], linear_velocity=y[:3].tolist(), angular_velocity=y[3:].tolist()
            )
            for name, x, y in zip(self.obj.names, p, v)
        }

    def measure(self):
        self.obj.update_mechanism(int(self.env.take_action_cnt[0]))
        c = self.env.rsr_contacts
        c.sample()
        lm = self.env.scene_manager.layout_manager
        p, q = lm.get_instance_pose(0, label="cap_zone")
        key = self.robot.arms[0].key
        origin = demo.as_np(self.env.scene_manager.env_origins[0])
        link_poses = {}
        for i, name in enumerate(key.body_names):
            if "dex1" in name:
                v = demo.as_np(key.data.body_link_pose_w[0, i]).copy()
                v[:3] -= origin
                link_poses[name] = v.tolist()
        joints = self.obj.get_all_joints_info()
        native_joint_positions = {name.split("/")[-1]: values["position"] for name, values in joints.items()}
        raw = dict(
            native_screw_joint_positions=native_joint_positions,
            requested_action={k: np.asarray(v).tolist() for k, v in self.env.unscrew_action.items()},
            mechanism_profile=self.obj.profile_name,
            robot_arm_joint_positions={a.arm_key: a.q().tolist() for a in self.robot.arms},
            robot_link_poses=link_poses,
            bodies=self.bodies(),
            zone_pose=np.r_[demo.as_np(p), demo.as_np(q)].tolist(),
            finger_positions=[
                float(demo.as_np(a.key.data.joint_pos[0, list(a.robot.gripper_joint_indices)]).mean())
                for a in self.robot.arms
            ],
            gripper_pairs=[(a, b.split("/")[-1]) for a, b in c.pairs],
            unwrapped_angle_rad=self.obj.angle,
            cap_coupler_enabled=bool(self.obj.coupler.GetJointEnabledAttr().Get()),
            release_events=list(self.obj.release_events),
            max_forbidden_impulse=c.max_forbidden_impulse,
            contact_sensor_error=c.error,
            contact_reporting_seen=c.seen,
            reset_contact_calibration=getattr(self.env, "unscrew_contact_calibration", None),
            forbidden_link=c.forbidden_link,
        )
        if self.dexterous_hand_evidence is not None:
            raw["dexterous_hand_evidence"] = self.dexterous_hand_evidence
        return dict(**reconstruct(raw), raw=raw)
