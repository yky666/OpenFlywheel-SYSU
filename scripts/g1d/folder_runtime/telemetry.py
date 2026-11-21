"""Native A4 hard-folder tabletop telemetry. Robot/object states are read only."""

import numpy as np

from scripts.g1d import scripted_demo as demo
from scripts.g1d.unscrew_runtime.judge import Judge
from scripts.g1d.unscrew_runtime.robot import finger_prefixes

from .pose import Telemetry
from .protocol import load
from .shape import load_profile, reconstruct
from .substeps import FolderSubstepContacts


class FolderTelemetry(Telemetry):
    def __init__(self, env, table, *, profile_id=None):
        self.env = env
        self.robot = demo.Robot(env)
        self.initial = self.pose("folder")
        self.table = table
        robots = [r for r in env.robot_manager.robot_list if r.type == "target"]
        self.native_hands = []
        if robots[0].asset_name == "g1d_wuji_hand2_2":
            from scripts.g1d.native_hand import NativeHand

            self.native_hands = [
                NativeHand(env, next(r for r in robots if r.arm_name.startswith(side)), side)
                for side in ["left", "right"]
            ]
        if profile_id is None:
            profile_id = "synthetic_a4_hard_source_recovered_v1" if self.native_hands else "synthetic_a4_hard_v2"
            if robots[0].asset_name == "g1d_aurora_lite_ws":
                from pathlib import Path

                from env.global_configs import object_dir

                from .shape import ROOT, sha

                folder = Path(object_dir("Rigid/rsr_a4_folder/00000", ROOT / "Assets"))
                if sha(folder / "object.usdz") == "244560c9c409266e0eb9a6b18c3f2cfaba7d5d4cef3fe7f5960cb393f646ec40":
                    profile_id = "synthetic_a4_hard_source_recovered_v1"
        self.profile = load_profile(profile_id)
        self.contact = FolderSubstepContacts(env)
        self.contact.configure(env, "folder")
        self.judge = Judge(load("g1d_folder_return"))
        self.last = -1
        self.frames = []
        self.key = self.robot.arms[0].key
        self.home = {a.arm_key: a.q().copy() for a in self.robot.arms}
        self.initial_base = demo.as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index("AGV_link")])
        self.rate_step = -1
        self.previous_velocity = np.zeros(7)
        self.rate_invalid = False
        from scripts.g1d.xense_gripper.timing import motion_limits

        self.motion_limits = motion_limits(self.robot.arms[0].robot)

    def measure(self):
        lm = self.env.scene_manager.layout_manager
        obj = lm.get_scene_object(0, lm.get_instance_name(0, "folder"))
        contact = self.env.rsr_contacts
        contact.sample()
        fingers = [
            float(demo.as_np(a.key.data.joint_pos[0, list(a.robot.gripper_joint_indices)]).mean())
            for a in self.robot.arms
        ]
        raw = dict(
            geometry_profile_id=self.profile["id"],
            folder_geometry_sha256=self.profile["sha256"],
            table_top_m=self.table,
            folder_pose=self.pose("folder").tolist(),
            folder_home_pose=self.pose("folder_home").tolist(),
            initial_folder_pose=self.initial.tolist(),
            linear_velocity=demo.as_np(obj.get_linear_velocity()).tolist(),
            angular_velocity=demo.as_np(obj.get_angular_velocity()).tolist(),
            finger_positions=fingers,
            active_gripper_contacts=contact.phone_contacts(),
            target_net_impulse=contact.target_net_impulse,
            robot_target_impulse=contact.robot_target_impulse,
            contact_reporting_seen=contact.seen,
            max_forbidden_impulse=contact.max_forbidden_impulse,
            target_max_impulse=contact.phone_max_impulse,
            contact_sensor_error=contact.error,
            forbidden_link=contact.forbidden_link,
            torso_robot_contacts=contact.torso_pairs,
            forbidden_robot_contacts=contact.forbidden_pairs,
        )
        key = self.key
        arm = next(a for a in self.robot.arms if a.arm_key.startswith("right"))
        base = demo.as_np(key.data.body_link_pose_w[0, key.body_names.index("AGV_link")])
        velocity = demo.as_np(key.data.joint_vel[0, arm.cols])
        step = int(self.env.take_action_cnt[0]) - 1
        if step != self.rate_step:
            acceleration = (velocity - self.previous_velocity) * 30
            self.previous_velocity = velocity.copy()
            self.rate_step = step
            self.last_acceleration = acceleration
            self.rate_invalid = self.rate_invalid or bool(
                np.max(np.abs(velocity)) > self.motion_limits["velocity"]
                or np.max(np.abs(acceleration)) > self.motion_limits["acceleration"] + 0.001
            )
        raw.update(
            physics_dt=contact.dt,
            expected_physics_steps=contact.expected,
            substep_contacts=contact.substeps,
            base_pose=base.tolist(),
            initial_base_pose=self.initial_base.tolist(),
            actual_arm_positions={a.arm_key: a.q().tolist() for a in self.robot.arms},
            initial_arm_positions={k: v.tolist() for k, v in self.home.items()},
            motion_rate_limits=self.motion_limits,
            active_joint_velocity=velocity.tolist(),
            active_joint_acceleration=getattr(self, "last_acceleration", np.zeros(7)).tolist(),
        )
        if arm.robot.asset_name == "g1d_aurora_lite_ws":
            raw["parallel_finger_prefixes"] = finger_prefixes(arm.robot.asset_name, "right")
            raw["measured_gripper_openings"] = [float(value / 0.0425) for value in fingers]
        if self.native_hands:
            raw["dexterous_finger_groups"] = dict(contact.hand_groups)
            raw["finger_positions"] = [hand.positions().tolist() for hand in self.native_hands]
            raw["measured_pinch_gaps_m"] = [hand.gap() for hand in self.native_hands]
        raw["motion_limit_latched"] = bool(self.rate_invalid)
        return dict(raw=raw, **reconstruct(raw, self.profile))

    def update(self):
        step = int(self.env.take_action_cnt[0]) - 1
        if step == self.last:
            return self.judge.success
        if step < 0:
            return False
        self.last = step
        frame = self.measure()
        self.judge.update(frame, step)
        # A freshly reset prop can be above the contact offset during its first
        # control sample. Allow at most one second to observe a real contact.
        # No stage may be credited before the sensor has produced an impulse.
        if not self.env.rsr_contacts.seen and (step >= 30 or self.judge.stage > 0):
            self.judge.fail("contact_sensor_unverified_after_settle")
        self.frames.append(dict(step=step, metrics=frame, judgement=self.judge.result()))
        if self.judge.terminal and not self.judge.success:
            self.env.success[0] = False
        return self.judge.success
