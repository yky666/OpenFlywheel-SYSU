"""Fixed-base native A4 folder expert: motor targets only, original-pose variant.

Full arm, idle arm, carried geometry, actual tracking and source-bound judging.
"""

import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.unscrew_runtime.gripper_feedback import preload_opening
from scripts.g1d.unscrew_runtime.robot import (
    force_grasp_opening,
    grasp_closing_steps,
    planned_finger_positions,
    source_geometry,
)
from scripts.g1d.unscrew_runtime.tabletop_motion import TabletopMotionGuard
from scripts.g1d.unscrew_runtime.tabletop_planner import PlanningFailure, TabletopPlanner
from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes

from .alignment import NativePoseSpeed, PinchStability, joint_closing_axis, parallel_error, parallel_hand

ROOT = Path(__file__).resolve().parents[3]


class Finished(Exception):
    pass


class DesktopFolder:
    goal_label = "folder_home"
    planning_velocity = 0.6
    planning_acceleration = 2.0
    pressure_steps = 60
    lift_clearance_steps = 100
    control_step_budget = 2700
    adaptive_carry_pressure = True
    lift_offset = (0.03, 0, 0.030)

    def __init__(self, env, out):
        self.env = env
        self.out = out
        self.world = json.loads((out / "input_world.json").read_text())
        self.reference = json.loads((out / "reference_preview.json").read_text())
        self.reset = json.loads((out / "reference_reset.json").read_text())
        self.prefix = json.loads((out / "input_approach.json").read_text())
        self.descent = json.loads((out / "input_descent.json").read_text())
        self.t = env.rsr_telemetry = env.rsr_telemetry
        self.robot = self.t.robot
        self.arm = next(a for a in self.robot.arms if a.arm_key.startswith("right"))
        self.key = self.arm.key
        self.root = self.key.body_names.index("AGV_link")
        self.torso = self.key.body_names.index("torso_link")
        self.g = source_geometry(self.arm.robot)
        self.jaw_parent, self.jaw_axis_parent = joint_closing_axis(self.g.urdf)
        parent_pose = demo.as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index(self.jaw_parent)])
        self.jaw_axis_hand = self.arm.pose()[1].inv().apply(demo.from_wxyz(parent_pose[3:]).apply(self.jaw_axis_parent))
        self.names = self.prefix["joint_names"]
        self.frames = []
        self.actions = []
        self.plans = []
        self.phase = "reset"
        self.tracking_tolerance_m = float(os.environ.get("DEX1_DYNAMIC_TRACKING_M", "0.002"))
        if not np.isfinite(self.tracking_tolerance_m) or not 0.002 <= self.tracking_tolerance_m <= 0.004:
            raise ValueError("Invalid dynamic TCP tracking tolerance")
        self.prev_velocity = np.zeros(7)
        self.carry_reference = None
        self.centre_corrections = 0
        self.pressure_proposals = []
        home = {a.arm_key: a.q().copy() for a in self.robot.arms}
        limits = {
            a.arm_key: demo.as_np(self.key.data.soft_joint_pos_limits[0, a.cols]).reshape(-1, 2)
            for a in self.robot.arms
        }
        from scripts.g1d.xense_gripper.timing import speed_scale

        self.guard = TabletopMotionGuard(
            home, limits, (self.arm.arm_key,), self.base(), speed_scale=speed_scale(self.arm.robot.asset_name)
        )
        ref = dict(zip(self.reset["joint_names"], self.reset["measured"]))
        if [self.key.joint_names[i] for i in self.arm.cols] != self.names:
            raise ValueError("Native motor order differs")
        if max(abs(float(self.key.data.joint_pos[0, i]) - ref[n]) for i, n in enumerate(self.key.joint_names)) > 0.002:
            raise ValueError("Different native robot reset")
        for label in ("folder", self.goal_label):
            p = self.t.pose(label)
            old = np.array(self.reference["objects"][label])
            angle = (demo.from_wxyz(p[3:]) * demo.from_wxyz(old[3:]).inv()).magnitude()
            if np.linalg.norm(p[:3] - old[:3]) > 0.001 or angle > np.deg2rad(0.5):
                raise ValueError("Different object reset: " + label)
        self.room = RoomClearance(self.g, self.world["colliders"])
        poses = {
            n: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist() for i, n in enumerate(self.key.body_names)
        }
        initial_room = self.room.check(measured_robot_meshes(self.g, poses))
        (out / "initial_room_clearance.json").write_text(json.dumps(initial_room, indent=2) + "\n")
        if not initial_room["passed"]:
            raise ValueError("whole_robot_room_initial_overlap:" + str(initial_room["forbidden"]))
        self.allowed = [tuple(x) for x in self.descent.get("grasp_allowed_pairs", self.descent["allowed_pairs"])]
        profile_path = out / "input_grip_profile.json"
        self.grip_profile = json.loads(profile_path.read_text()) if profile_path.exists() else dict(preload_m=0.002)
        self.preload = float(self.grip_profile["preload_m"])
        if not np.isfinite(self.preload) or not 0 <= self.preload <= 0.012:
            raise ValueError("Invalid source-bound gripper preload")
        from .motion import DEFAULT, validate

        motion_path = out / "input_motion_profile.json"
        self.motion = validate(json.loads(motion_path.read_text()) if motion_path.exists() else DEFAULT)
        # Preserve every idle gripper's reset position as well as the arm posture.
        for a in self.robot.arms:
            r = a.robot
            lo, hi = r.gripper_scale
            value = float(demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)]).mean())
            opening = (value - lo) / (hi - lo) if r.gripper_move["sign"] == 1 else (hi - value) / (hi - lo)
            self.robot.grip[a.grip_key] = [float(opening)]
        self.opening = self.robot.grip[self.arm.grip_key][0]
        (out / "actual_reset.json").write_text(
            json.dumps(
                dict(
                    base_pose=self.base(),
                    joint_names=self.key.joint_names,
                    soft_joint_pos_limits=demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist(),
                    joint_positions=demo.as_np(self.key.data.joint_pos[0]).tolist(),
                    objects={label: self.t.pose(label).tolist() for label in ("folder", self.goal_label)},
                ),
                indent=2,
            )
            + "\n"
        )
        lo, hi = np.asarray(self.guard.limits[self.arm.arm_key], float).T
        violations = []
        for phase, proposal in [("approach", self.prefix), ("descent", self.descent)]:
            values = np.asarray(proposal["motor"], float)
            for index in range(7):
                if values[:, index].min() < lo[index] + 0.025 or values[:, index].max() > hi[index] - 0.025:
                    violations.append(
                        dict(
                            phase=phase,
                            joint=self.names[index],
                            proposed_min=float(values[:, index].min()),
                            proposed_max=float(values[:, index].max()),
                            native_min=float(lo[index] + 0.025),
                            native_max=float(hi[index] - 0.025),
                        )
                    )
        if violations:
            (out / "native_limit_rejection.json").write_text(json.dumps(violations, indent=2) + "\n")
            raise RuntimeError("proposal_outside_measured_native_joint_margin")

    def base(self):
        return demo.as_np(self.key.data.body_link_pose_w[0, self.root]).tolist()

    def joints(self):
        q = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        for a in self.robot.arms:
            q.update(zip([self.key.joint_names[i] for i in a.cols], self.robot.hold[a.arm_key]))
        return q

    def obstacles(self, exclude=()):
        result = []
        for source in self.world["colliders"]:
            label = source["label"]
            if label in exclude:
                continue
            v = np.asarray(source["vertices"])
            if label != "room":
                old = np.array(self.reference["objects"][label])
                new = self.t.pose(label)
                v = demo.from_wxyz(new[3:]).apply(demo.from_wxyz(old[3:]).inv().apply(v - old[:3])) + new[:3]
            hull = self.g.hull(source["name"], v)
            hull["label"] = label
            result.append(hull)
        return result

    def carried(self, support=False):
        if getattr(self.arm.robot, "asset_name", "g1d") == "g1d_aurora_lite_ws":
            hp, hr = self.arm.pose()
        else:
            anchor = self.g.poses(self.joints(), self.base())[self.arm.robot.ee_link_name]
            hp, hr = anchor[:3, 3], Rotation.from_matrix(anchor[:3, :3])
        items = self.obstacles()
        result = []
        for item in items:
            if item["label"] != "folder":
                continue
            body = dict(
                name=item["name"],
                anchor_link=self.arm.robot.ee_link_name,
                vertices_local=hr.inv().apply(item["vertices"] - hp).tolist(),
            )
            if support:
                allowed = {}
                for c in items:
                    if c["label"] == "folder" or abs(c["hi"][2] - self.t.table) > 0.010:
                        continue
                    if self.g.overlap(item, c, 0.006):
                        allowed[c["name"]] = dict(
                            initial_bottom_z=float(item["lo"][2]),
                            until_bottom_z=float(c["hi"][2] + 2 * self.g.margin + 1e-6),
                            initial_center_xy=item["vertices"].mean(0)[:2].tolist(),
                        )
                body["support_contacts"] = allowed
            result.append(body)
        return result

    def command_joints(self, target, grip):
        q = self.joints()
        q.update(zip(self.names, map(float, target)))
        r = self.arm.robot
        fingers = demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)])
        positions = planned_finger_positions(r, fingers, grip, compliant=True)
        q.update(zip([self.key.joint_names[i] for i in r.gripper_joint_indices], positions))
        return q

    def emit(self, target, grip, phase, certified=False, allowed=(), carry=False):
        self.phase = phase
        if len(self.frames) >= self.control_step_budget:
            raise RuntimeError("controller_step_budget")
        # A ramp proposal can exceed the available finger-to-finger clearance.
        # Its fallback must retain the last delivered target.
        prior_grip = self.robot.grip[self.arm.grip_key][0] if phase == "rack_transport_pressure" else grip
        if (
            carry
            and self.adaptive_carry_pressure
            and phase not in ("lower_to_home", "low_release_dwell", "rack_transport_pressure")
        ):
            # Propose the source preload as the folder settles. Aurora's
            # registered sensor clearance bounds the delivered jaw lead below.
            r = self.arm.robot
            fingers = demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)])
            grip = preload_opening(
                fingers,
                grip,
                r.gripper_scale,
                r.gripper_move["sign"],
                r.gripper_move["mimic"],
                preload=self.preload,
                keep_target=False,
            )
            # Slew the extra pressure instead of adding a sudden 2 mm spring
            # lead under load. The original preload goal and native coupling
            # stay unchanged; every candidate still needs its full certificate.
            delta = 0.0001 / (r.gripper_scale[1] - r.gripper_scale[0])
            grip = float(prior_grip + np.clip(grip - prior_grip, -delta, delta))
            # Changing a finger target invalidates a precomputed motor sweep.
            certified = False
            allowed = self.allowed
        if carry:
            # Keep the certified finger target during the final descent.
            # Adaptive squeezing changes the lower finger's swept geometry.
            certified = False
            allowed = self.allowed
        bounded = force_grasp_opening(
            self.arm.robot,
            demo.as_np(self.key.data.joint_pos[0, list(self.arm.robot.gripper_joint_indices)]),
            grip,
        )
        if abs(bounded - grip) > 1e-12:
            certified = False
        grip = bounded
        prior_grip = force_grasp_opening(
            self.arm.robot,
            demo.as_np(self.key.data.joint_pos[0, list(self.arm.robot.gripper_joint_indices)]),
            prior_grip,
        )
        if not certified:
            ok, why = self.g.certify_segment(
                self.joints(),
                self.command_joints(target, grip),
                self.base(),
                "right",
                self.obstacles(exclude=("folder",) if carry else ()),
                allowed,
                self.carried(support=phase in ("lift_clearance", "lift_level")) if carry else (),
            )
            if not ok and carry and abs(grip - prior_grip) > 1e-9:
                # A pressure proposal may move a lower finger into the original
                # table. Reject it before dispatch; the unchanged opening must
                # independently clear the entire same sweep, or the arm stops.
                self.pressure_proposals.append(
                    dict(
                        step=len(self.frames),
                        proposed=grip,
                        retained=prior_grip,
                        rejection=why,
                    )
                )
                (self.out / "pressure_proposals.json").write_text(json.dumps(self.pressure_proposals, indent=2))
                grip = prior_grip
                ok, why = self.g.certify_segment(
                    self.joints(),
                    self.command_joints(target, grip),
                    self.base(),
                    "right",
                    self.obstacles(exclude=("folder",)),
                    allowed,
                    self.carried(support=phase in ("lift_clearance", "lift_level")),
                )
            if not ok:
                raise RuntimeError("online_geometry_rejected:" + str(why))
        self.robot.hold[self.arm.arm_key] = np.asarray(target)
        self.robot.grip[self.arm.grip_key] = [float(grip)]
        action = dict(self.robot.hold) | self.robot.grip
        self.guard.check(action, {a.arm_key: a.q() for a in self.robot.arms}, self.base(), geometry_clear=True)
        self.env.take_action(action)
        self.env.get_obs()
        metrics = self.t.measure()
        actual_joints = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        clear, reason = self.g.grasp_sensor_clear(
            actual_joints, self.base(), "right", self.obstacles(), self.allowed, ()
        )
        if not clear:
            raise RuntimeError("native_actual_sensor_geometry_rejected:" + str(reason))
        body = demo.as_np(self.key.data.body_link_pose_w[0, self.torso])
        br = demo.from_wxyz(body[3:])
        chain = self.planner_chain()
        fk = chain.fk(target)
        tcp = body[:3] + br.apply(fk[:3, 3] + fk[:3, :3] @ self.arm.REACH)
        rr = br * Rotation.from_matrix(fk[:3, :3])
        tracking = float(np.linalg.norm(self.arm.grasp_point() - tcp))
        angle = float((self.arm.pose()[1] * rr.inv()).magnitude() * 180 / np.pi)
        v = demo.as_np(self.key.data.joint_vel[0, self.arm.cols])
        acc = (v - self.prev_velocity) * 30
        self.prev_velocity = v
        row = dict(
            step=len(self.frames),
            phase=phase,
            metrics=metrics,
            judgement=self.t.judge.result(),
            command_joint_positions={k: np.asarray(v).tolist() for k, v in self.robot.hold.items()},
            command_grippers=self.robot.grip.copy(),
            actual_joint_positions={a.arm_key: a.q().tolist() for a in self.robot.arms},
            base_pose=self.base(),
            torso_pose=body.tolist(),
            native_link_poses={
                name: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist()
                for i, name in enumerate(self.key.body_names)
            },
            actual_tcp_position=self.arm.grasp_point().tolist(),
            actual_tcp_quaternion_wxyz=self.arm.pose()[1].as_quat()[[3, 0, 1, 2]].tolist(),
            active_joint_velocity=v.tolist(),
            active_joint_acceleration=acc.tolist(),
            all_joint_names=self.key.joint_names,
            all_joint_positions=demo.as_np(self.key.data.joint_pos[0]).tolist(),
            command_fk_tracking_m=tracking,
            command_fk_tracking_deg=angle,
            jaw_folder_parallel_deg=self.jaw_alignment(),
            geometry_certificate="precomputed_phase" if certified else "online_segment",
        )
        row["dynamic_tracking_tolerance_m"] = self.tracking_tolerance_m
        self.frames.append(row)
        self.actions.append({k: np.asarray(v).tolist() for k, v in action.items()})
        row["native_link_poses"] = {
            n: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist() for i, n in enumerate(self.key.body_names)
        }
        row["room_clearance"] = self.room.check(measured_robot_meshes(self.g, row["native_link_poses"]))
        if not row["room_clearance"]["passed"]:
            raise RuntimeError("whole_robot_room_overlap:" + str(row["room_clearance"]["forbidden"]))
        if len(self.frames) % 60 == 0:
            print(
                "[desktop folder]",
                phase,
                len(self.frames),
                "folder",
                metrics["folder"],
                "judge",
                self.t.judge.result(),
                flush=True,
            )
        if (
            self.descent.get("no_contact_during_motion", False)
            and phase
            in ("approach", "hover_settle", "descent", "pregrasp_settle", "pregrasp_alignment", "alignment_dwell")
            and any(r["active_gripper_contacts"] for r in metrics["raw"]["substep_contacts"])
        ):
            raise RuntimeError("unexpected_contact_before_gripper_closure")
        if metrics["raw"]["contact_sensor_error"] is not None or metrics["raw"]["max_forbidden_impulse"] > 0.2:
            raise RuntimeError("native_collision_or_sensor")
        if (
            phase in ("close", "pinch_settle", "grasp_pressure", "pinch_stability")
            and row["jaw_folder_parallel_deg"] > 2
        ):
            raise RuntimeError("measured_jaws_not_parallel_to_folder")
        if tracking > self.tracking_tolerance_m or angle > 2:
            raise RuntimeError("native_tracking_error")
        if np.max(np.abs(v)) > self.guard.velocity or np.max(np.abs(acc)) > self.guard.acceleration + 0.001:
            raise RuntimeError("native_joint_rate_violation")
        if self.t.judge.success:
            raise Finished()
        if self.t.judge.terminal:
            raise RuntimeError("native_judge:" + str(self.t.judge.reason))
        if carry:
            hp, hr = self.arm.pose()
            p = self.t.pose("folder")
            if self.carry_reference is not None:
                from .motion import grasp_anchor_error

                hand_pose = np.r_[hp, hr.as_quat()[[3, 0, 1, 2]]]
                translation, angle = grasp_anchor_error(self.carry_reference, hand_pose, p)
                if translation > 0.015 or angle > np.deg2rad(10):
                    raise RuntimeError("measured_grasp_slip")

    def planner_chain(self):
        if not hasattr(self, "chain"):
            from scripts.g1d.unscrew_runtime.kinematics import Chain

            self.chain = Chain(self.g.urdf, "torso_link", self.arm.robot.ee_link_name, self.names)
        return self.chain

    def hold(self, count, phase, carry=False):
        from scripts.g1d.xense_gripper.timing import controls

        count = controls(count, self.arm.robot)
        for _ in range(count):
            self.emit(
                self.robot.hold[self.arm.arm_key],
                self.robot.grip[self.arm.grip_key][0],
                phase,
                allowed=self.allowed,
                carry=carry,
            )

    def move(self, point, rot, count, phase, carry=False, support=False):
        planner = TabletopPlanner(
            self.g,
            self.joints(),
            self.base(),
            "right",
            self.obstacles(exclude=("folder",) if carry else ()),
            carried=self.carried(support) if carry else (),
            tool_link=self.arm.robot.ee_link_name,
            tcp_reach=float(self.arm.REACH[0]),
            wrist_caps=None,
            velocity=self.planning_velocity,
            acceleration=self.planning_acceleration,
            native_limits=dict(
                zip(self.key.joint_names, demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist())
            ),
        )
        planner.prev_velocity = self.guard.prev_velocity[self.arm.arm_key].copy()
        plan = planner.plan([(point, rot, count)], allowed_pairs=self.allowed)
        plan["phase"] = phase
        if phase == "lower_to_home":
            closed = self.command_joints(plan["motor"][-1], self.robot.grip[self.arm.grip_key][0])
            opened = self.command_joints(plan["motor"][-1], 1.0)
            ok, why = self.g.certify_segment(
                closed, opened, self.base(), "right", self.obstacles(exclude=("folder",)), self.allowed
            )
            if not ok:
                raise PlanningFailure("release_opening_clearance:" + str(why))
        self.plans.append(plan)
        (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
        for target in plan["motor"]:
            self.emit(target, self.robot.grip[self.arm.grip_key][0], phase, certified=True, carry=carry)

    def grasp_centre_target(self):
        """Relieve asymmetric real finger contact with a small valid motor correction."""
        if not self.frames or self.centre_corrections >= 50:
            return None
        last = self.frames[-1]
        if last["command_fk_tracking_m"] < 0.0007 or not last["metrics"]["raw"]["active_gripper_contacts"]:
            return None
        torso = demo.as_np(self.key.data.body_link_pose_w[0, self.torso])
        rotation = demo.from_wxyz(torso[3:])
        old = np.asarray(self.robot.hold[self.arm.arm_key])
        bounds = demo.as_np(self.key.data.soft_joint_pos_limits[0, self.arm.cols]).reshape(-1, 2) + [0.025, -0.025]
        candidate, _ = self.planner_chain().solve(
            old,
            rotation.inv().apply(self.arm.grasp_point() - torso[:3]),
            rotation.inv() * self.arm.pose()[1],
            bounds[:, 0],
            bounds[:, 1],
            pad=float(self.arm.REACH[0]),
            restarts=False,
        )
        target = old + np.clip(candidate - old, -0.001, 0.001)
        if np.max(np.abs(target - old)) < 1e-7:
            return None
        self.centre_corrections += 1
        return target

    def jaw_alignment(self):
        parent = demo.as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index(self.jaw_parent)])
        axis = demo.from_wxyz(parent[3:]).apply(self.jaw_axis_parent)
        normal = demo.from_wxyz(self.t.pose("folder")[3:]).apply([0, 0, 1])
        return parallel_error(axis, normal)

    def align_before_close(self):
        if self.jaw_alignment() > 2:
            normal = demo.from_wxyz(self.t.pose("folder")[3:]).apply([0, 0, 1])
            hand = parallel_hand(self.arm.pose()[1], self.jaw_axis_hand, normal)
            self.move(self.arm.grasp_point(), hand, 60, "pregrasp_alignment")
        consecutive, records = 0, []
        for _ in range(60):
            self.hold(1, "alignment_dwell")
            angle = self.jaw_alignment()
            consecutive = consecutive + 1 if angle <= 2 else 0
            records.append(dict(control_step=len(self.frames), parallel_deg=angle, consecutive_controls=consecutive))
            if consecutive >= 10:
                break
        (self.out / "pregrasp_alignment.json").write_text(json.dumps(records, indent=2) + "\n")
        if consecutive < 10:
            raise RuntimeError("pregrasp_parallel_not_stable")

    def wait_for_stable_pinch(self):
        gate, records = PinchStability(), []
        motion = NativePoseSpeed()
        motion.update(len(self.frames), self.t.pose("folder"))
        for _ in range(120):
            self.hold(1, "pinch_stability")
            metrics = self.frames[-1]["metrics"]
            hp, hr = self.arm.pose()
            hand = np.r_[hp, hr.as_quat()[[3, 0, 1, 2]]]
            speeds = motion.update(len(self.frames), metrics["raw"]["folder_pose"])
            passed = gate.update(
                metrics["folder"]["held"],
                hand,
                self.t.pose("folder"),
                self.jaw_alignment(),
                *speeds,
            )
            records.append(
                dict(
                    control_step=len(self.frames),
                    speed_basis="30 Hz finite differences of actual native folder poses",
                    native_com_linear_speed_m_s=float(np.linalg.norm(metrics["raw"]["linear_velocity"])),
                    native_com_angular_speed_rad_s=float(np.linalg.norm(metrics["raw"]["angular_velocity"])),
                    **gate.last,
                )
            )
            if passed:
                break
        (self.out / "pinch_stability.json").write_text(json.dumps(records, indent=2) + "\n")
        if gate.count < gate.required:
            raise RuntimeError("native_pinch_not_stable_before_lift")

    def run(self):
        from scripts.g1d.xense_gripper.timing import controls

        for target in self.prefix["motor"]:
            self.emit(target, self.opening, "approach", certified=True)
        self.hold(25, "hover_settle")
        for target in self.descent["motor"]:
            self.emit(target, self.opening, "descent", certified=True)
        self.hold(10, "pregrasp_settle")
        self.align_before_close()
        for u in np.linspace(0, 1, grasp_closing_steps(self.arm.robot, 150)):
            s = u**3 * (10 + u * (-15 + 6 * u))
            self.emit(self.robot.hold[self.arm.arm_key], float(self.opening * (1 - s)), "close", allowed=self.allowed)
            if self.t.measure()["folder"]["held"]:
                break
        self.hold(20, "pinch_settle")
        if not self.t.measure()["folder"]["held"]:
            raise RuntimeError("no_bilateral_folder_pinch")
        fingers = demo.as_np(self.key.data.joint_pos[0, list(self.arm.robot.gripper_joint_indices)])
        r = self.arm.robot
        start = self.robot.grip[self.arm.grip_key][0]
        closing = preload_opening(
            fingers, start, r.gripper_scale, r.gripper_move["sign"], r.gripper_move["mimic"], preload=self.preload
        )
        for u in np.linspace(0, 1, controls(self.pressure_steps, self.arm.robot)):
            s = u**3 * (10 + u * (-15 + 6 * u))
            self.emit(
                self.robot.hold[self.arm.arm_key],
                float(start + (closing - start) * s),
                "grasp_pressure",
                allowed=self.allowed,
            )
        self.wait_for_stable_pinch()
        hp, hr = self.arm.pose()
        p = self.t.pose("folder")
        anchor = self.arm.grasp_point()
        self.carry_reference = (
            hr.inv().apply(anchor - hp),
            hr.inv() * demo.from_wxyz(p[3:]),
            demo.from_wxyz(p[3:]).inv().apply(anchor - p[:3]),
        )
        # The low edge pinch is close to the wrist's workspace boundary. Lift
        # vertically clear of the existing support first, then move slightly
        # outboard while raising. The full payload remains collision checked.
        start = self.arm.grasp_point().copy()
        hand = self.arm.pose()[1]
        self.move(start + [0, 0, 0.030], hand, self.lift_clearance_steps, "lift_clearance", carry=True, support=True)
        if self.t.measure()["folder"]["lift_m"] < 0.006:
            # A real edge pinch can peel the front before the rear leaves its
            # original support. Level the carried folder while raising the grip;
            # the full payload sweep retains only that original support contact.
            folder = self.t.pose("folder")
            initial_rotation = demo.from_wxyz(self.reference["objects"]["folder"][3:])
            level_hand = initial_rotation * demo.from_wxyz(folder[3:]).inv() * self.arm.pose()[1]
            self.move(
                self.arm.grasp_point() + [0, 0, 0.025],
                level_hand,
                120,
                "lift_level",
                carry=True,
                support=True,
            )
        if self.t.measure()["folder"]["lift_m"] < 0.006:
            raise RuntimeError("real_folder_clearance_not_established")
        self.move(
            self.arm.grasp_point() + self.lift_offset,
            self.arm.pose()[1],
            130,
            "lift",
            carry=True,
        )
        self.hold(25, "lift_dwell", carry=True)
        if not self.t.measure()["folder"]["held"] or self.t.measure()["folder"]["lift_m"] < 0.03:
            raise RuntimeError("real_folder_lift_not_established")
        if self.motion["transport_raise_m"]:
            start = self.arm.grasp_point().copy()
            hand = self.arm.pose()[1]
            raise_m = self.motion["transport_raise_m"]
            self.move(start + [0, 0, min(0.012, raise_m)], hand, 50, "lift_transport_clearance", carry=True)
            if raise_m > 0.012:
                self.move(start + [0, 0, raise_m], hand, 130, "lift_transport", carry=True)
        self.transfer_to_goal()

    def transfer_to_goal(self):
        p = self.t.pose("folder")
        home = self.t.pose("folder_home")
        desired = demo.from_wxyz(home[3:])
        release_offset = np.r_[self.motion.get("release_offset_xy_m", [0.0, 0.0]), 0.0]
        release_home = home[:3] + desired.apply(release_offset)
        actual = self.arm.pose()[1]
        offset = actual.inv().apply(p[:3] - self.arm.grasp_point())
        hand = desired * demo.from_wxyz(p[3:]).inv() * actual
        centre = release_home + desired.apply(
            [0, 0, 0.00075 - self.t.profile["points"][:, 2].min() + self.motion["release_height_m"]]
        )
        point = centre - hand.apply(offset)
        self.move(point, hand, 450, "transfer", carry=True)
        self.hold(15, "transfer_dwell", carry=True)
        # Reduce the unsupported fall before opening, within the same native
        # finger/table and carried-body geometry limits. Reject a lower approach
        # before execution if the nominal fingers cannot clear the support.
        selected_clearance = float(self.motion["release_height_m"])
        for clearance in (0.012, 0.020, 0.030, 0.045, 0.048, 0.050, 0.052, 0.055, 0.058, 0.060, 0.062):
            if clearance >= self.motion["release_height_m"]:
                continue
            current_folder = self.t.pose("folder")
            bottom = float(self.t.profile["points"][:, 2].min())
            desired_centre = release_home + desired.apply([0, 0, 0.00075 - bottom + clearance])
            destination = self.arm.grasp_point() + desired_centre - current_folder[:3]
            before = len(self.frames)
            try:
                self.move(destination, hand, 180, "lower_to_home", carry=True)
                selected_clearance = clearance
                break
            except PlanningFailure as exc:
                if len(self.frames) != before:
                    raise
                path = self.out / "release_clearance_rejections.json"
                rows = json.loads(path.read_text()) if path.exists() else []
                rows.append(dict(clearance_m=clearance, failure=str(exc), control_step=before))
                path.write_text(json.dumps(rows, indent=2) + "\n")
        self.hold(30, "low_release_dwell", carry=True)
        (self.out / "release_height.json").write_text(
            json.dumps(
                dict(
                    selected_clearance_m=selected_clearance,
                    release_offset_xy_m=release_offset[:2].tolist(),
                    unchanged_goal_pose=home.tolist(),
                    actual_bottom_above_mat_m=self.t.measure()["diagnostics"]["bottom_above_goal_mat_m"],
                    all_rejected_candidates_preserve_native_geometry=True,
                ),
                indent=2,
            )
            + "\n"
        )
        start = self.robot.grip[self.arm.grip_key][0]
        for u in np.linspace(0, 1, 20):
            s = u**3 * (10 + u * (-15 + 6 * u))
            self.emit(
                self.robot.hold[self.arm.arm_key], float(start + (1 - start) * s), "release", allowed=self.allowed
            )
        self.hold(60, "open_release_settle")
        if np.linalg.norm(self.motion["release_retreat_m"]):
            self.move(
                self.arm.grasp_point() + self.motion["release_retreat_m"],
                self.arm.pose()[1],
                max(160, self.motion["retreat_steps"]),
                "release_retreat",
            )
        self.hold(180, "final_settle")
