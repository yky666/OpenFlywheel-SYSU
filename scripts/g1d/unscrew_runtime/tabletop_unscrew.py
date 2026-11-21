"""Fixed-base lab screw expert. Native state reads and bounded motor targets only."""

import copy
import hashlib
import json
import os
from pathlib import Path
import traceback

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.unscrew_runtime.gripper_feedback import preload_opening
from scripts.g1d.unscrew_runtime.judge import Judge
from scripts.g1d.unscrew_runtime.robot import (
    force_grasp_opening,
    grasp_closing_steps,
    opening_for_gap,
    planned_finger_positions,
    source_geometry,
)
from scripts.g1d.unscrew_runtime.tabletop_geometry import support_contact_allowed
from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, certify_joint_path, plan_joint_entry
from scripts.g1d.unscrew_runtime.tabletop_motion import TabletopMotionGuard
from scripts.g1d.unscrew_runtime.tabletop_planner import PlanningFailure, TabletopPlanner, axial_orbit
from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes
from scripts.g1d.unscrew_runtime.tabletop_screw import ROOT as BENCH_ROOT, allowed_contact_pairs, reconstruct, task_spec
from scripts.g1d.unscrew_runtime.telemetry import ScrewTelemetry


def near_thread_end(turns):
    """Enter the physical finishing stroke within two degrees of the hard stop."""
    return turns >= 2.0 - 2.0 / 360.0


class Finished(Exception):
    pass


class ScrewContacts:
    def __init__(self, env):
        self.env = env
        self.original = env.sim_step
        self.pending = []
        self.frozen = -2
        self.rows = []
        self.error = None

        def step(*args, **kwargs):
            result = self.original(*args, **kwargs)
            c = env.rsr_contacts
            c.sample()
            self.pending.append(
                dict(
                    control_step=int(env.take_action_cnt[0]) - 1,
                    gripper_pairs=[list(p) for p in c.pairs],
                    max_forbidden_impulse=c.max_forbidden_impulse,
                    target_max_impulse=c.target_max_impulse,
                    sensor_error=c.error,
                )
            )
            return result

        env.sim_step = step

    def freeze(self):
        step = int(self.env.take_action_cnt[0]) - 1
        if step != self.frozen:
            self.rows = [dict(physics_index=i, **r) for i, r in enumerate(self.pending)]
            self.pending = []
            self.frozen = step
            if len(self.rows) != 10 or any(r["control_step"] != step for r in self.rows):
                self.error = "Missing, duplicated or cross-frame physical contact samples"
        elif self.pending:
            self.error = "Physical samples arrived after the control frame was frozen"
        return copy.deepcopy(self.rows)

    def close(self):
        self.env.sim_step = self.original


class DesktopScrewTelemetry(ScrewTelemetry):
    def __init__(self, env, world):
        super().__init__(env)
        self.judge = Judge(task_spec())
        self.world = world
        self.key = self.robot.arms[0].key
        self.root = self.key.body_names.index("AGV_link")
        self.initial_base = demo.as_np(self.key.data.body_link_pose_w[0, self.root]).tolist()
        self.moving_side = "left"
        self.previous_velocity = np.zeros((2, 7))
        self.native_step = -2
        self.velocity = self.previous_velocity.copy()
        self.acceleration = self.previous_velocity.copy()
        self.ledger = ScrewContacts(env)

    def measure(self):
        m = super().measure()
        raw = m["raw"]
        step = int(self.env.take_action_cnt[0]) - 1
        arms = {a.arm_key.split("_")[0]: a for a in self.robot.arms}
        velocity = np.asarray([demo.as_np(self.key.data.joint_vel[0, arms[s].cols]) for s in ("left", "right")])
        if step != self.native_step:
            self.acceleration = (velocity - self.previous_velocity) * 30
            self.velocity = velocity
            self.previous_velocity = velocity.copy()
            self.native_step = step
        rows = self.ledger.freeze()
        from scripts.g1d.xense_gripper.timing import motion_limits

        raw.update(
            motion_rate_limits=motion_limits(self.robot.arms[0].robot),
            native_link_poses={
                name: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist()
                for i, name in enumerate(self.key.body_names)
            },
            base_pose=demo.as_np(self.key.data.body_link_pose_w[0, self.root]).tolist(),
            initial_base_pose=self.initial_base,
            table_top_m=float(self.world["table_top_m"]),
            moving_side=self.moving_side,
            arm_positions={s: a.q().tolist() for s, a in arms.items()},
            arm_targets={s: np.asarray(self.robot.hold[a.arm_key]).tolist() for s, a in arms.items()},
            arm_joint_velocity=self.velocity.tolist(),
            arm_joint_acceleration=self.acceleration.tolist(),
            finger_joint_positions={
                s: demo.as_np(self.key.data.joint_pos[0, list(a.robot.gripper_joint_indices)]).tolist()
                for s, a in arms.items()
            },
            substep_contacts=rows,
            physics_dt=float(self.env.dt),
            expected_physics_steps=10,
        )
        raw["robot_asset_name"] = arms["right"].robot.asset_name
        if raw["robot_asset_name"] == "g1d_aurora_lite_ws":
            raw["measured_gripper_openings"] = {
                side: float(np.mean(values) / 0.0425) for side, values in raw["finger_joint_positions"].items()
            }
        if self.ledger.error:
            raw["contact_sensor_error"] = self.ledger.error
        return dict(**reconstruct(raw, self.world["body_geometry"]), raw=raw)


class DesktopScrew:
    def __init__(self, env, out):
        self.env = env
        self.out = out
        self.world = json.loads((out / "input_world.json").read_text())
        self.t = env.rsr_telemetry = DesktopScrewTelemetry(env, self.world)
        self.robot = self.t.robot
        self.key = self.t.key
        self.arms = {a.arm_key.split("_")[0]: a for a in self.robot.arms}
        self.g = source_geometry(self.arms["right"].robot)
        self.actions = []
        self.frames = []
        self.plans = []
        self.phase = "reset"
        self.tracking_tolerance_m = float(os.environ.get("DEX1_DYNAMIC_TRACKING_M", "0.002"))
        if not np.isfinite(self.tracking_tolerance_m) or not 0.002 <= self.tracking_tolerance_m <= 0.004:
            raise ValueError("Invalid dynamic TCP tracking tolerance")
        self.cap_reference = None
        self.cap_support = {}
        home = {a.arm_key: a.q().copy() for a in self.robot.arms}
        limits = {
            a.arm_key: demo.as_np(self.key.data.soft_joint_pos_limits[0, a.cols]).reshape(-1, 2)
            for a in self.robot.arms
        }
        from scripts.g1d.xense_gripper.timing import speed_scale

        self.guard = TabletopMotionGuard(
            home, limits, tuple(home), self.base(), speed_scale=speed_scale(self.arms["right"].robot.asset_name)
        )
        self.native_limits = dict(
            zip(self.key.joint_names, demo.as_np(self.key.data.soft_joint_pos_limits[0]).reshape(-1, 2).tolist())
        )
        for a in self.robot.arms:
            r = a.robot
            lo, hi = r.gripper_scale
            q = float(demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)]).mean())
            self.robot.grip[a.grip_key] = [
                float((q - lo) / (hi - lo) if r.gripper_move["sign"] == 1 else (hi - q) / (hi - lo))
            ]
        self.room = RoomClearance(self.g, self.world["colliders"])
        poses = {
            n: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist() for i, n in enumerate(self.key.body_names)
        }
        initial_room = self.room.check(measured_robot_meshes(self.g, poses))
        (out / "initial_room_clearance.json").write_text(json.dumps(initial_room, indent=2) + "\n")
        if not initial_room["passed"]:
            raise ValueError("whole_robot_room_initial_overlap:" + str(initial_room["forbidden"]))
        actual = self.t.bodies()
        for name in ("bottle", "cap"):
            reference = np.asarray(self.world["body_geometry"][name]["reference_pose"])
            pose = np.asarray(actual[name]["pose"])
            if np.linalg.norm(pose[:3] - reference[:3]) > 0.001 or (
                demo.from_wxyz(pose[3:]) * demo.from_wxyz(reference[3:]).inv()
            ).magnitude() > np.deg2rad(0.5):
                raise ValueError("Different native screw reset")
        from omni.physx import get_physx_interface

        if get_physx_interface().get_overwrite_gpu_setting() != 0:
            raise ValueError("Expected explicit CPU screw dynamics")
        (out / "actual_reset.json").write_text(
            json.dumps(
                dict(
                    base_pose=self.base(),
                    joint_names=self.key.joint_names,
                    joint_positions=demo.as_np(self.key.data.joint_pos[0]).tolist(),
                    soft_joint_pos_limits=self.native_limits,
                    bodies=actual,
                    physics_override=0,
                ),
                indent=2,
            )
            + "\n"
        )

    def base(self):
        return demo.as_np(self.key.data.body_link_pose_w[0, self.t.root]).tolist()

    def joints(self):
        q = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        for a in self.robot.arms:
            q.update(zip([self.key.joint_names[i] for i in a.cols], self.robot.hold[a.arm_key]))
        return q

    def allowed(self):
        return allowed_contact_pairs(
            [link[0] for link in self.g.colliders], self.world, self.arms["right"].robot.asset_name
        )

    def obstacles(self, exclude=()):
        bodies = self.t.bodies()
        result = []
        for c in self.world["colliders"]:
            if c["label"] in exclude:
                continue
            if c.get("native_body"):
                pose = np.asarray(bodies[c["native_body"]]["pose"])
                v = demo.from_wxyz(pose[3:]).apply(c["vertices_body_local"]) + pose[:3]
            else:
                v = c["vertices"]
            h = self.g.hull(c["name"], v)
            h["label"] = c["label"]
            result.append(h)
        return result

    def carried_cap(self, support=False):
        hp, hr = self.arms["right"].pose()
        items = self.obstacles()
        result = []
        for c in items:
            if c["label"] != "cap":
                continue
            body = dict(
                name=c["name"],
                anchor_link=self.arms["right"].robot.ee_link_name,
                vertices_local=hr.inv().apply(c["vertices"] - hp).tolist(),
            )
            if support:
                body["support_contacts"] = {
                    b["name"]: dict(
                        initial_bottom_z=float(c["lo"][2]),
                        until_bottom_z=float(b["hi"][2] + 2 * self.g.margin + 1e-6),
                        initial_center_xy=c["vertices"].mean(0)[:2].tolist(),
                        reference_pose_wxyz=self.t.bodies()["bottle"]["pose"],
                    )
                    for b in items
                    if b["label"] == "bottle" and self.g.overlap(c, b, 0.006)
                }
            result.append(body)
        return result

    def emit(self, side, q, opening, phase, certified=False, carry=False):
        if len(self.frames) >= int(task_spec()["max_steps"]):
            raise RuntimeError("controller_step_budget")
        a = self.arms[side]
        opening = force_grasp_opening(
            a.robot, demo.as_np(self.key.data.joint_pos[0, list(a.robot.gripper_joint_indices)]), opening
        )
        self.phase = phase
        self.t.moving_side = side
        before = self.joints()
        after = dict(before)
        after.update(zip([self.key.joint_names[i] for i in a.cols], map(float, q)))
        r = a.robot
        after.update(
            zip(
                [self.key.joint_names[i] for i in r.gripper_joint_indices],
                planned_finger_positions(
                    r, demo.as_np(self.key.data.joint_pos[0, list(r.gripper_joint_indices)]), opening, compliant=True
                ),
            )
        )
        if not certified:
            ok, why = self.g.certify_segment(
                before,
                after,
                self.base(),
                side,
                self.obstacles(exclude=("cap",) if carry else ()),
                self.allowed(),
                self.carried_cap() if carry else (),
            )
            if not ok:
                raise RuntimeError("online_geometry_rejected:" + str(why))
        self.robot.hold[a.arm_key] = np.asarray(q)
        self.robot.grip[a.grip_key] = [float(opening)]
        action = dict(self.robot.hold) | self.robot.grip
        self.guard.check(action, {a.arm_key: a.q() for a in self.robot.arms}, self.base(), geometry_clear=True)
        self.env.take_action(action)
        self.env.get_obs()
        self.t.update()
        m = self.t.frames[-1]["metrics"]
        actual = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        for active_side in ("left", "right"):
            clear, reason = self.g.grasp_sensor_clear(
                actual, self.base(), active_side, self.obstacles(), self.allowed(), ()
            )
            if not clear:
                raise RuntimeError("native_actual_sensor_geometry_rejected:" + str(reason))
        tracking = {}
        from scripts.g1d.unscrew_runtime.kinematics import Chain

        torso = demo.as_np(self.key.data.body_link_pose_w[0, self.key.body_names.index("torso_link")])
        br = demo.from_wxyz(torso[3:])
        for s, arm in self.arms.items():
            names = [self.key.joint_names[i] for i in arm.cols]
            chain = Chain(self.g.urdf, "torso_link", arm.robot.ee_link_name, names)
            fk = chain.fk(self.robot.hold[arm.arm_key])
            point = torso[:3] + br.apply(fk[:3, 3] + fk[:3, :3] @ arm.REACH)
            rr = br * Rotation.from_matrix(fk[:3, :3])
            tracking[s] = dict(
                position_error_m=float(np.linalg.norm(arm.grasp_point() - point)),
                orientation_error_deg=float((arm.pose()[1] * rr.inv()).magnitude() * 180 / np.pi),
            )
        row = dict(
            step=len(self.frames),
            control_time_s=(len(self.frames) + 1) / 30,
            phase=phase,
            moving_side=side,
            metrics=m,
            judgement=self.t.judge.result(),
            base_pose=self.base(),
            native_link_poses={
                n: demo.as_np(self.key.data.body_link_pose_w[0, i]).tolist() for i, n in enumerate(self.key.body_names)
            },
            joint_names=self.key.joint_names,
            joint_positions=demo.as_np(self.key.data.joint_pos[0]).tolist(),
            tracking=tracking,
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
                "[desktop screw]",
                phase,
                len(self.frames),
                "bottle",
                m["bottle"],
                "cap",
                m["cap"],
                "judge",
                self.t.judge.result(),
                flush=True,
            )
        if any(
            t["position_error_m"] > self.tracking_tolerance_m or t["orientation_error_deg"] > 2
            for t in tracking.values()
        ):
            raise RuntimeError("native_tcp_tracking")
        if any(m["safety"].values()):
            raise RuntimeError("native_safety:" + str(m["safety"]))
        if phase == "bottle_settle_pressure" and not m["bottle"]["held"]:
            raise RuntimeError("native_bottle_contact_lost_during_settle_pressure")
        if carry:
            hp, hr = self.arms["right"].pose()
            cap = np.asarray(m["raw"]["bodies"]["cap"]["pose"])
            local = hr.inv().apply(cap[:3] - hp)
            relative = hr.inv() * demo.from_wxyz(cap[3:])
            old, oldr = self.cap_reference
            if np.linalg.norm(local - old) > 0.015 or (relative * oldr.inv()).magnitude() > np.deg2rad(10):
                raise RuntimeError("measured_cap_grasp_slip")
            items = self.obstacles()
            robot, _ = self.g.world(
                dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0]))), self.base()
            )
            allowed = {frozenset(p) for p in self.allowed()}
            for body in (b for b in items if b["label"] == "cap"):
                for link in robot:
                    if frozenset((link["name"], body["name"])) not in allowed and self.g.overlap(
                        body, link, self.g.margin
                    ):
                        raise RuntimeError("actual_cap_robot_clearance:" + link["name"])
                for obstacle in (b for b in items if b["label"] != "cap"):
                    support = self.cap_support.get(body["name"], {}).get(obstacle["name"])
                    support_pose = m["raw"]["bodies"]["bottle"]["pose"] if obstacle["label"] == "bottle" else None
                    if support_contact_allowed(body, support, support_pose):
                        continue
                    if self.g.overlap(body, obstacle, self.g.margin):
                        raise RuntimeError("actual_cap_scene_clearance:" + obstacle["name"])
        if self.t.judge.success:
            raise Finished()
        if self.t.judge.terminal:
            raise RuntimeError("native_judge:" + str(self.t.judge.reason))

    def hold(self, side, count, phase, carry=False):
        from scripts.g1d.xense_gripper.timing import controls

        if phase != "bimanual_dwell":
            count = controls(count, self.arms[side].robot)
        a = self.arms[side]
        for _ in range(count):
            self.emit(side, self.robot.hold[a.arm_key], self.robot.grip[a.grip_key][0], phase, carry=carry)

    def move(self, side, point, rot, count, phase, carry=False, support=False, orbit=None):
        a = self.arms[side]
        carried = self.carried_cap(support) if carry else ()
        if carry and self.cap_reference is None:
            hp, hr = self.arms["right"].pose()
            cap = np.asarray(self.t.bodies()["cap"]["pose"])
            self.cap_reference = (hr.inv().apply(cap[:3] - hp), hr.inv() * demo.from_wxyz(cap[3:]))
        if carry and support:
            self.cap_support = {b["name"]: b.get("support_contacts", {}) for b in carried}
        planner = TabletopPlanner(
            self.g,
            self.joints(),
            self.base(),
            side,
            self.obstacles(exclude=("cap",) if carry else ()),
            carried=carried,
            tool_link=self.arms[side].robot.ee_link_name,
            tcp_reach=float(self.arms[side].REACH[0]),
            wrist_caps=None,
            native_limits=self.native_limits,
        )
        planner.prev_velocity = self.guard.prev_velocity[a.arm_key].copy()
        plan = planner.plan([(point, rot, count)], allowed_pairs=self.allowed(), orbit=orbit)
        plan.update(phase=phase)
        self.plans.append(plan)
        (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
        for q in plan["motor"]:
            self.emit(side, q, self.robot.grip[a.grip_key][0], phase, certified=True, carry=carry)

    def free_approach(
        self,
        side,
        point,
        rot,
        phase,
        endpoint_seed=None,
        allow_rrt=False,
        entry_waypoints=None,
        entry_velocity=0.7,
        grasp_forearm_target_deg=None,
        prepared_plan=None,
    ):
        a = self.arms[side]
        joints = self.joints()
        planner = TabletopPlanner(
            self.g,
            joints,
            self.base(),
            side,
            self.obstacles(),
            velocity=entry_velocity,
            tool_link=self.arms[side].robot.ee_link_name,
            tcp_reach=float(self.arms[side].REACH[0]),
            wrist_caps=None,
            native_limits=self.native_limits,
        )
        start = np.array([joints[n] for n in planner.names])
        seed = start if endpoint_seed is None else np.asarray(endpoint_seed, float)
        if prepared_plan is not None:
            if max(abs(float(joints[n]) - q) for n, q in prepared_plan["initial_joints"].items()) > 1e-6:
                raise RuntimeError("Certified cap entry no longer matches the command state")
            if np.max(np.abs(np.asarray(self.base()) - prepared_plan["initial_base"])) > 1e-6:
                raise RuntimeError("Certified cap entry belongs to another station")
            target = np.asarray(prepared_plan["motor"][-1])
            endpoint, endpoint_rot = planner.tcp(target)
            error = float(np.linalg.norm(endpoint - point))
        elif grasp_forearm_target_deg is not None:
            from scripts.g1d.unscrew_runtime.posture_ik import solve_grasp_posture

            target, error = solve_grasp_posture(planner, seed, np.asarray(point), rot, grasp_forearm_target_deg)
        else:
            target, error = planner.chain.solve(
                seed,
                planner.br.inv().apply(np.asarray(point) - planner.bp),
                planner.br.inv() * rot,
                planner.limits[:, 0],
                planner.limits[:, 1],
                pad=planner.tcp_reach,
                restarts=True,
            )
        _, rr = planner.tcp(target)
        if error > 0.002 or (rr * rot.inv()).magnitude() > np.deg2rad(2):
            raise RuntimeError("free_approach_endpoint_unreachable")
        if prepared_plan is not None:
            plan = prepared_plan
        elif entry_waypoints is None:
            plan = plan_joint_entry(
                planner,
                target,
                previous_velocity=self.guard.prev_velocity[a.arm_key],
                allow_rrt=allow_rrt,
                require_nonsingular=False,
            )
        else:
            # Search is offline; recertify every segment against the current measured scene.
            # Refit the final endpoint to the measured bottle, preserving intermediate joints.
            if len(entry_waypoints) < 2:
                raise ValueError("Missing certified entry waypoints")
            try:
                plan = certify_joint_path(
                    planner,
                    [*entry_waypoints[1:-1], target],
                    previous_velocity=self.guard.prev_velocity[a.arm_key],
                    require_nonsingular=False,
                )
                plan["search"] = {"method": "offline_waypoints_refit_and_full_native_scene_sweeps"}
            except JointEntryFailure as exc:
                if not allow_rrt:
                    raise
                plan = plan_joint_entry(
                    planner,
                    target,
                    previous_velocity=self.guard.prev_velocity[a.arm_key],
                    allow_rrt=True,
                    require_nonsingular=False,
                )
                plan["search"]["rejected_prior_waypoints"] = str(exc)
        plan["phase"] = phase
        self.plans.append(plan)
        (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2) + "\n")
        for q in plan["motor"]:
            self.emit(side, q, self.robot.grip[a.grip_key][0], phase, certified=True)

    def dex1_startup_clearance(self):
        """Clear the idle right fingers from the left bottle-entry corridor."""
        from scripts.g1d.xense_gripper.timing import speed_scale

        arm = self.arms["right"]
        aurora_staged = (
            arm.robot.asset_name == "g1d_aurora_lite_ws" and os.environ.get("AURORA_STAGED_IDLE_ARM_CLEARANCE") == "1"
        )
        if not aurora_staged and (arm.robot.asset_name != "g1d" or speed_scale(arm.robot.asset_name) == 1):
            return
        planner = TabletopPlanner(
            self.g,
            self.joints(),
            self.base(),
            "right",
            self.obstacles(),
            velocity=0.7,
            tool_link=arm.robot.ee_link_name,
            tcp_reach=float(arm.REACH[0]),
            wrist_caps=None,
            native_limits=self.native_limits,
        )
        target = np.array([planner.q[name] for name in planner.names], dtype=float)
        target[1] = min(target[1], -0.45)
        target[3] = -0.8
        plan = plan_joint_entry(planner, target, previous_velocity=self.guard.prev_velocity[arm.arm_key])
        plan["phase"] = "right_startup_clearance"
        self.plans.append(plan)
        (self.out / "phase_plans.json").write_text(json.dumps(self.plans, indent=2))
        for joints in plan["motor"]:
            self.emit("right", joints, self.robot.grip[arm.grip_key][0], plan["phase"], certified=True)

    def select_cap_grasp(self, cap, axis, preferred, profile):
        """Search equivalent azimuths on the same cylindrical cap, before motors."""
        from scripts.g1d.unscrew_runtime.posture_ik import solve_grasp_posture

        planner = TabletopPlanner(
            self.g,
            self.joints(),
            self.base(),
            "right",
            self.obstacles(),
            tool_link=self.arms["right"].robot.ee_link_name,
            tcp_reach=float(self.arms["right"].REACH[0]),
            wrist_caps=None,
            native_limits=self.native_limits,
            velocity=profile.get("entry_velocity", 0.7),
        )
        proposals = []
        for yaw in (0, 15, -15, 30, -30, 45, -45, 60, -60, 90, -90):
            hand = Rotation.from_rotvec(np.asarray(axis) * np.deg2rad(yaw)) * preferred
            point = np.asarray(cap) + np.asarray(axis) * 0.006 - hand.apply([0.015, 0, 0])
            row = dict(cap_azimuth_offset_deg=yaw, grasp_offset_m=0.006, forearm_target_deg=5.0)
            try:
                target, error = solve_grasp_posture(
                    planner,
                    np.asarray(profile["right_endpoint_seed"]),
                    point,
                    hand,
                    profile["right_grasp_forearm_target_deg"],
                )
                actual, orientation = planner.tcp(target)
                if (
                    error > 0.002
                    or np.linalg.norm(actual - point) > 0.002
                    or (orientation * hand.inv()).magnitude() > np.deg2rad(2)
                ):
                    raise RuntimeError("Cap candidate endpoint rejected")
                joints = dict(planner.q)
                joints.update(zip(planner.names, target))
                ok, why = self.g.clear(joints, self.base(), "right", self.obstacles(), self.allowed())
                if not ok:
                    raise RuntimeError("Cap candidate full geometry rejected: " + str(why))
                plan = plan_joint_entry(
                    planner,
                    target,
                    previous_velocity=self.guard.prev_velocity[self.arms["right"].arm_key],
                    allow_rrt=True,
                )
                plan["initial_joints"] = {name: float(value) for name, value in planner.q.items()}
                plan["initial_base"] = list(map(float, self.base()))
                row.update(admitted=True, endpoint=target.tolist(), entry_controls=len(plan["motor"]))
            except Exception as exc:
                row.update(admitted=False, failure=repr(exc))
            proposals.append(row)
            (self.out / "cap_grasp_candidates.json").write_text(json.dumps(proposals, indent=2))
            if row["admitted"]:
                return point, hand, target.tolist(), plan
        raise RuntimeError("No original-cap azimuth satisfies strict5deg grasp and full geometry")

    def grip(self, side, opening, count, phase):
        from scripts.g1d.xense_gripper.timing import controls

        count = controls(count, self.arms[side].robot)
        a = self.arms[side]
        start = self.robot.grip[a.grip_key][0]
        for u in np.linspace(0, 1, count):
            s = u**3 * (10 + u * (-15 + 6 * u))
            self.emit(side, self.robot.hold[a.arm_key], float(start + s * (opening - start)), phase)

    def close(self, side, body, fast=False, regrasp=False):
        a = self.arms[side]
        start = self.robot.grip[a.grip_key][0]
        for u in np.linspace(0, 1, grasp_closing_steps(a.robot, 30 if regrasp else 60 if fast else 100)):
            s = u**3 * (10 + u * (-15 + 6 * u))
            self.emit(side, self.robot.hold[a.arm_key], float(start * (1 - s)), "close_" + body)
            if self.t.frames[-1]["metrics"][body]["held"]:
                break
        else:
            raise RuntimeError("no_bilateral_" + body + "_grasp")
        fingers = demo.as_np(self.key.data.joint_pos[0, list(a.robot.gripper_joint_indices)])
        r = a.robot
        profile = getattr(self, "motion_profile", {})
        bottle_preload = profile.get("bottle_preload_m", 0.0006)
        if r.asset_name == "g1d":
            bottle_preload = profile.get("dex1_bottle_preload_m", bottle_preload)
        opening = preload_opening(
            fingers,
            self.robot.grip[a.grip_key][0],
            r.gripper_scale,
            r.gripper_move["sign"],
            r.gripper_move["mimic"],
            preload=0.0015 if body == "cap" else bottle_preload,
            keep_target=True,
        )
        self.grip(side, opening, 6 if regrasp else 10 if fast else 30, "preload_" + body)
        self.hold(side, 3 if regrasp else 10 if fast else 20, "grip_dwell_" + body)
        if not self.t.frames[-1]["metrics"][body]["held"]:
            raise RuntimeError("bilateral_contact_lost_" + body)

    def run(self):
        profiles = {
            "g1d_tabletop_office_screw_roll_cpu_contact": "screw_roll_office_motion.json",
            "g1d_tabletop_office_screw_station_v2_cpu_contact": "screw_station_office_motion_v2.json",
        }
        if (self.out / "motion_profile.json").is_file():
            profile = json.loads((self.out / "motion_profile.json").read_text())
        else:
            name = profiles.get(self.world.get("env_cfg_type"))
            if name is None:
                return self.run_side_grip()
            profile = json.loads((BENCH_ROOT / "configs/tabletop" / name).read_text())
        if profile["env_cfg_type"] != self.world["env_cfg_type"]:
            raise ValueError("Motion profile environment mismatch")
        if profile["world_sha256"] != hashlib.sha256((self.out / "input_world.json").read_bytes()).hexdigest():
            raise ValueError("Motion profile belongs to another native reset")
        actual = dict(zip(self.key.joint_names, demo.as_np(self.key.data.joint_pos[0])))
        if max(abs(actual[n] - q) for n, q in self.world["reference_robot_joints"].items()) > 0.002:
            raise ValueError("Different native robot reset")
        self.motion_profile = profile
        self.dex1_startup_clearance()
        left, right = self.arms["left"], self.arms["right"]
        body = np.asarray(self.t.bodies()["bottle"]["pose"])
        bottle = body[:3]
        axis = demo.from_wxyz(body[3:]).apply([0, 0, 1])
        swing = Rotation.from_rotvec(
            np.cross([0, 0, 1], axis)
            * float(np.arccos(np.clip(axis[2], -1, 1)))
            / max(1e-12, float(np.linalg.norm(np.cross([0, 0, 1], axis))))
        )
        if profile.get("paired_entry"):
            hand = swing * Rotation.from_quat(profile["left_hand_quaternion_xyzw"])
            point = bottle + axis * profile["left_body_offset_m"] - hand.apply([0.015, 0, 0])
            self.grip("left", opening_for_gap(self.arms["left"].robot, 0.085), 20, "left_open")
            before = len(self.frames)
            try:
                self.free_approach(
                    "left",
                    point,
                    hand,
                    "left_grasp_entry",
                    endpoint_seed=profile["left_endpoint_seed"],
                    entry_waypoints=profile.get("left_entry_waypoints"),
                    entry_velocity=profile.get("entry_velocity", 0.7),
                    allow_rrt=True,
                )
            except JointEntryFailure as error:
                if len(self.frames) != before:
                    raise
                # Enter below the cap from outside the open-jaw envelope,
                # certifying the free approach and the straight body pinch.
                (self.out / "left_entry_recovery.json").write_text(
                    json.dumps(
                        dict(
                            original_failure=str(error),
                            backoff_m=0.08,
                            native_actions_before_recovery=before,
                        ),
                        indent=2,
                    )
                )
                self.free_approach(
                    "left",
                    point - hand.apply([0.08, 0, 0]),
                    hand,
                    "left_body_pregrasp",
                    endpoint_seed=profile["left_endpoint_seed"],
                    allow_rrt=True,
                    entry_velocity=profile.get("entry_velocity", 0.7),
                )
                self.free_approach(
                    "left",
                    point,
                    hand,
                    "left_grasp_entry",
                    endpoint_seed=profile["left_endpoint_seed"],
                    allow_rrt=True,
                    entry_velocity=profile.get("entry_velocity", 0.7),
                )
            self.close("left", "bottle", fast=True)
        else:
            hand = swing * Rotation.from_euler("y", 15, degrees=True)
            point = bottle + axis * 0.015 - hand.apply([0.015, 0, 0])
            self.move("left", left.grasp_point() + [0, 0, 0.14], left.pose()[1], 70, "left_clearance")
            self.free_approach(
                "left", point - hand.apply([0.10, 0, 0]) + [0, 0, 0.10], hand, "left_approach_high", allow_rrt=True
            )
            self.grip("left", opening_for_gap(self.arms["left"].robot, 0.085), 20, "left_open")
            bottle = np.asarray(self.t.bodies()["bottle"]["pose"][:3])
            point = bottle + axis * (-0.005) - hand.apply([0.015, 0, 0])
            self.move("left", point, hand, 120, "left_grasp_entry")
            self.close("left", "bottle", fast=True)
        bodies = self.t.bodies()
        axis = demo.from_wxyz(bodies["bottle"]["pose"][3:]).apply([0, 0, 1])
        swing = Rotation.from_rotvec(
            np.cross([0, 0, 1], axis)
            * float(np.arccos(np.clip(axis[2], -1, 1)))
            / max(1e-12, float(np.linalg.norm(np.cross([0, 0, 1], axis))))
        )
        hand = swing * Rotation.from_quat(profile["right_hand_quaternion_xyzw"])
        cap = np.asarray(bodies["cap"]["pose"][:3])
        point = cap + axis * 0.006 - hand.apply([0.015, 0, 0])
        if not profile.get("paired_entry"):
            self.move("right", right.grasp_point() + [0, 0, 0.14], right.pose()[1], 70, "right_clearance")
        self.grip("right", opening_for_gap(self.arms["right"].robot, 0.065), 20, "right_open")
        if self.world["scene"] == "counter" and profile.get("right_grasp_forearm_target_deg") is None:
            # Posture-constrained cap selection certifies the complete entry
            # from the current pose. Its search can avoid an unreachable
            # fixed 100 mm hover while retaining every swept collision check.
            self.free_approach(
                "right",
                point + axis * 0.10,
                hand,
                "right_pregrasp_raised",
                endpoint_seed=profile.get("right_pregrasp_endpoint_seed", profile["right_endpoint_seed"]),
                allow_rrt=True,
                entry_velocity=profile.get("entry_velocity", 0.7),
            )
        entry_plan = None
        if profile.get("right_grasp_forearm_target_deg") is not None:
            point, hand, seed, entry_plan = self.select_cap_grasp(cap, axis, hand, profile)
            profile["right_endpoint_seed"] = seed
            profile["right_entry_waypoints"] = None
            profile["right_hand_quaternion_xyzw"] = hand.as_quat().tolist()
        self.free_approach(
            "right",
            point,
            hand,
            "right_grasp_entry",
            grasp_forearm_target_deg=profile.get("right_grasp_forearm_target_deg"),
            prepared_plan=entry_plan,
            endpoint_seed=profile["right_endpoint_seed"],
            allow_rrt=True,
            entry_waypoints=profile.get("right_entry_waypoints"),
            entry_velocity=profile.get("entry_velocity", 0.7),
        )
        self.close("right", "cap", fast=True)
        self.hold("right", 20, "bimanual_dwell")
        # Advance until the measured native thread end, within the existing control budget.
        # Loaded contact may make actual progress smaller than the nominal motor stroke.
        for cycle in range(int(task_spec()["max_steps"])):
            if self.t.obj.release_events:
                break
            current = self.t.frames[-1]["metrics"]["cap"]["relative_turns"]
            if near_thread_end(current):
                # At the angular hard stop, finish the native linear travel by a
                # measured axial pull. Never write joint state or force release.
                # A loaded grasp can absorb the first millimetre in pad/body
                # compliance. Retry a bounded physical pull from measured TCP,
                # retaining native contact, sweep, motion and release checks.
                # This never edits the thread state or relaxes its 5.4 mm end.
                progress = []
                # Improve axial purchase by a motor preload command within the
                # unchanged nominal gripper limits. Never alter joint friction,
                # force limits, the native thread end or release predicate.
                fingers = demo.as_np(self.key.data.joint_pos[0, list(right.robot.gripper_joint_indices)])
                grip = preload_opening(
                    fingers,
                    self.robot.grip[right.grip_key][0],
                    right.robot.gripper_scale,
                    right.robot.gripper_move["sign"],
                    right.robot.gripper_move["mimic"],
                    preload=0.0025,
                    keep_target=True,
                )
                self.grip("right", grip, 20, "thread_finish_preload")
                # A thread end can remain loaded just short of its native linear
                # limit. Apply two small screw-following motor strokes before
                # axial pulling; only the native release event permits transfer.
                for finish in range(2):
                    metrics = self.t.frames[-1]["metrics"]
                    if not metrics["cap"]["held"] or not metrics["bottle"]["held"]:
                        raise RuntimeError("native_thread_finish_requires_bimanual_contact")
                    bodies = self.t.bodies()
                    axis = demo.from_wxyz(bodies["bottle"]["pose"][3:]).apply([0, 0, 1])
                    orbit = dict(
                        center=list(bodies["cap"]["pose"][:3]),
                        axis=axis.tolist(),
                        angle_rad=float(np.deg2rad(4.0)),
                        rise_m=0.0027 * 4.0 / 360.0,
                    )
                    point, rotation = axial_orbit(right.grasp_point(), right.pose()[1], **orbit, progress=1.0)
                    self.move("right", point, rotation, 30, "finish_thread_turn", orbit=orbit)
                    self.hold("right", 5, "thread_finish_dwell")
                    progress.append(
                        dict(
                            finish_turn=finish + 1,
                            control_step=len(self.frames),
                            before_rise_m=float(metrics["cap"]["axial_rise_m"]),
                            after_rise_m=float(self.t.frames[-1]["metrics"]["cap"]["axial_rise_m"]),
                            native_release_seen=bool(self.t.obj.release_events),
                        )
                    )
                    (self.out / "thread_end_progress.json").write_text(json.dumps(progress, indent=2) + "\n")
                    if self.t.obj.release_events:
                        break
                for pull in range(0 if self.t.obj.release_events else 3):
                    metrics = self.t.frames[-1]["metrics"]
                    if not metrics["cap"]["held"] or not metrics["bottle"]["held"]:
                        raise RuntimeError("native_thread_pull_requires_bimanual_contact")
                    before_rise = float(metrics["cap"]["axial_rise_m"])
                    axis = demo.from_wxyz(self.t.bodies()["bottle"]["pose"][3:]).apply([0, 0, 1])
                    self.move("right", right.grasp_point() + axis * 0.001, right.pose()[1], 30, "finish_thread_lift")
                    self.hold("right", 5, "thread_end_dwell")
                    progress.append(
                        dict(
                            pull=pull + 1,
                            control_step=len(self.frames),
                            before_rise_m=before_rise,
                            after_rise_m=float(self.t.frames[-1]["metrics"]["cap"]["axial_rise_m"]),
                            native_release_seen=bool(self.t.obj.release_events),
                        )
                    )
                    (self.out / "thread_end_progress.json").write_text(json.dumps(progress, indent=2) + "\n")
                    if self.t.obj.release_events:
                        break
                if self.t.obj.release_events:
                    break
                raise RuntimeError("native_thread_lift_not_completed_after_axial_pull")
            degrees = min(profile["max_stroke_deg"], max(2.0, 720 - current * 360 + 2))
            count = max(45, int(np.ceil(profile["stroke_controls"] * degrees / profile["max_stroke_deg"])))
            bodies = self.t.bodies()
            cap = np.asarray(bodies["cap"]["pose"][:3])
            axis = demo.from_wxyz(bodies["bottle"]["pose"][3:]).apply([0, 0, 1])
            # Contact deflection changes the available wrist rotation on each
            # regrasp. Shorten a rejected stroke before dispatching any command;
            # every candidate still passes the complete planner sweep.
            while True:
                orbit = dict(
                    center=cap.tolist(),
                    axis=axis.tolist(),
                    angle_rad=float(np.deg2rad(degrees)),
                    rise_m=0.0027 * degrees / 360,
                )
                point, rotation = axial_orbit(right.grasp_point(), right.pose()[1], **orbit, progress=1.0)
                before = len(self.frames)
                try:
                    self.move("right", point, rotation, count, "twist_" + str(cycle), orbit=orbit)
                    break
                except PlanningFailure as exc:
                    if len(self.frames) != before or degrees <= 2.0:
                        raise
                    path = self.out / "shortened_strokes.json"
                    rejected = json.loads(path.read_text()) if path.exists() else []
                    rejected.append(dict(cycle=cycle, step=before, degrees=degrees, failure=str(exc)))
                    path.write_text(json.dumps(rejected, indent=2) + "\n")
                    degrees = max(2.0, degrees - 5.0)
            self.hold("right", 20 if self.t.obj.release_events else 5, "twist_dwell")
            if self.t.obj.release_events:
                break
            achieved_turns = self.t.frames[-1]["metrics"]["cap"]["relative_turns"]
            # Unloading the jaws near the end can release the native thread
            # during opening and drop the cap. Finish while bilateral contact
            # still holds, then wait for the native release event.
            if near_thread_end(achieved_turns):
                continue
            self.grip("right", opening_for_gap(self.arms["right"].robot, 0.065), 10, "cap_open_regrasp")
            self.hold("right", 2, "cap_open_dwell")
            if any(target == "cap" for _, target in self.t.frames[-1]["metrics"]["raw"]["gripper_pairs"]):
                raise RuntimeError("cap_contact_during_open_reset")
            bodies = self.t.bodies()
            cap = np.asarray(bodies["cap"]["pose"][:3])
            axis = demo.from_wxyz(bodies["bottle"]["pose"][3:]).apply([0, 0, 1])
            if profile.get("empty_reset_waypoints"):
                # The empty hand may leave the axial arc to clear the stationary left palm.
                cross = np.cross([0, 0, 1], axis)
                swing = Rotation.from_rotvec(
                    cross * float(np.arccos(np.clip(axis[2], -1, 1))) / max(1e-12, float(np.linalg.norm(cross)))
                )
                rotation = swing * Rotation.from_quat(profile["right_hand_quaternion_xyzw"])
                point = cap + axis * 0.006 - rotation.apply([0.015, 0, 0])
                try:
                    self.free_approach(
                        "right",
                        point,
                        rotation,
                        "cap_reset_orientation",
                        endpoint_seed=profile["right_endpoint_seed"],
                        entry_waypoints=profile["empty_reset_waypoints"],
                        entry_velocity=profile["empty_reset_velocity"],
                    )
                except JointEntryFailure as exc:
                    # The certificate fails before any motor command is emitted. Replan a
                    # raised empty-hand turn against the current native scene, with the same gates.
                    if "raised_empty_reset" not in profile:
                        raise
                    file = self.out / "empty_reset_rejections.json"
                    rejections = json.loads(file.read_text()) if file.exists() else []
                    rejections.append(dict(cycle=cycle, step=len(self.frames), failure=str(exc)))
                    file.write_text(json.dumps(rejections, indent=2) + "\n")
                    lift = profile["raised_empty_reset"]
                    self.move(
                        "right",
                        right.grasp_point() + axis * lift["height_m"],
                        right.pose()[1],
                        lift["lift_controls"],
                        "cap_reset_lift",
                    )
                    orbit = dict(
                        center=cap.tolist(), axis=axis.tolist(), angle_rad=-float(np.deg2rad(degrees)), rise_m=0.0
                    )
                    end, er = axial_orbit(right.grasp_point(), right.pose()[1], **orbit, progress=1.0)
                    self.move("right", end, er, lift["turn_controls"], "cap_reset_orientation", orbit=orbit)
                    bodies = self.t.bodies()
                    axis = demo.from_wxyz(bodies["bottle"]["pose"][3:]).apply([0, 0, 1])
                    cross = np.cross([0, 0, 1], axis)
                    swing = Rotation.from_rotvec(
                        cross * float(np.arccos(np.clip(axis[2], -1, 1))) / max(1e-12, float(np.linalg.norm(cross)))
                    )
                    rotation = swing * Rotation.from_quat(profile["right_hand_quaternion_xyzw"])
                    point = np.asarray(bodies["cap"]["pose"][:3]) + axis * 0.006 - rotation.apply([0.015, 0, 0])
                    self.move("right", point, rotation, lift["return_controls"], "cap_reset_return")
            else:
                orbit = dict(center=cap.tolist(), axis=axis.tolist(), angle_rad=-float(np.deg2rad(degrees)), rise_m=0.0)
                point, rotation = axial_orbit(right.grasp_point(), right.pose()[1], **orbit, progress=1.0)
                self.move("right", point, rotation, count, "cap_reset_orientation", orbit=orbit)
            after_reset = self.t.frames[-1]["metrics"]["cap"]["relative_turns"]
            if after_reset < achieved_turns - 0.025:
                raise RuntimeError(
                    "physical_thread_backdrive_during_regrasp: "
                    + str(dict(before_turns=achieved_turns, after_turns=after_reset))
                )
            self.close("right", "cap", fast=True, regrasp=True)
        if not self.t.obj.release_events:
            raise RuntimeError("physical_thread_end_not_reached")
        if not self.t.frames[-1]["metrics"]["cap"]["held"]:
            raise RuntimeError("cap_contact_lost_at_thread_end")
        self.hold("right", 15, "thread_release_settle", carry=True)
        lift_heights = (0.04, 0.06, 0.08, 0.10) if os.environ.get("DEX1_HARDWARE_LIMITS") == "1" else (0.10,)
        separation_axis = np.array([0.0, 0.0, 1.0])
        if os.environ.get("DEX1_HARDWARE_LIMITS") == "1":
            bottle_pose = np.asarray(self.t.bodies()["bottle"]["pose"])
            separation_axis = demo.from_wxyz(bottle_pose[3:]).apply(separation_axis)
        separation_proposals = []
        for height in lift_heights:
            before = len(self.frames)
            try:
                self.move(
                    "right",
                    right.grasp_point() + separation_axis * height,
                    right.pose()[1],
                    70,
                    "separate_cap",
                    carry=True,
                    support=True,
                )
            except PlanningFailure as error:
                if len(self.frames) != before:
                    raise
                separation_proposals.append(dict(height_m=height, admitted=False, failure=str(error)))
                (self.out / "cap_separation_candidates.json").write_text(json.dumps(separation_proposals, indent=2))
                continue
            separation_proposals.append(dict(height_m=height, admitted=True))
            (self.out / "cap_separation_candidates.json").write_text(json.dumps(separation_proposals, indent=2))
            break
        else:
            raise PlanningFailure("No bounded cap separation lift clears native geometry")
        self.hold("right", 5, "separate_dwell", carry=True)
        settle_preload = profile.get("post_separation_bottle_preload_m")
        if left.robot.asset_name == "g1d":
            settle_preload = profile.get("dex1_post_separation_bottle_preload_m", settle_preload)
        if settle_preload is not None:
            motor = left.robot
            opening = preload_opening(
                demo.as_np(self.key.data.joint_pos[0, list(motor.gripper_joint_indices)]),
                self.robot.grip[left.grip_key][0],
                motor.gripper_scale,
                motor.gripper_move["sign"],
                motor.gripper_move["mimic"],
                preload=float(settle_preload),
                keep_target=False,
            )
            self.grip("left", opening, 120, "bottle_settle_pressure")
        # Keep the bottle motor target after release. Counter's pressure-relief
        # probe lost its real grasp; stability must come from a better body grasp,
        # rather than opening a hand until the bottle settles without contact.
        for _ in range(120):
            if self.t.judge.stage >= 3:
                break
            if not self.t.frames[-1]["metrics"]["bottle"]["held"]:
                raise RuntimeError("native_bottle_contact_lost_after_separation")
            self.hold("right", 1, "post_separation_stability", carry=True)
        else:
            raise RuntimeError("native_bottle_stability_or_separation_not_admitted")
        p, q = self.env.scene_manager.layout_manager.get_instance_pose(0, label="cap_zone")
        cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
        if profile.get("paired_entry"):
            current = right.pose()[1]
            body = np.asarray(self.t.bodies()["bottle"]["pose"])
            axis = demo.from_wxyz(body[3:]).apply([0, 0, 1])
            hand = (
                Rotation.from_quat(profile["place_hand_quaternion_xyzw"])
                if "place_hand_quaternion_xyzw" in profile
                else Rotation.from_rotvec(-axis * np.deg2rad(profile["place_unwind_deg"])) * current
            )
            offset = current.inv().apply(cap - right.grasp_point())
            dest = demo.as_np(p) + [0, 0, 0.035] - hand.apply(offset)
            self.move("right", dest, hand, 180, "place_cap", carry=True)
        else:
            dest = right.grasp_point() + np.r_[demo.as_np(p)[:2] - cap[:2], 0.0]
            self.move("right", dest, right.pose()[1], 60, "transfer_cap", carry=True)
            cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
            low = right.grasp_point() + [0, 0, float(demo.as_np(p)[2] + 0.035 - cap[2])]
            self.move("right", low, right.pose()[1], 50, "lower_cap", carry=True)
        self.grip("right", 1.0, 30, "release_cap")
        self.hold("right", 60, "final_settle")

    def run_side_grip(self):
        left, right = self.arms["left"], self.arms["right"]
        bottle = np.asarray(self.t.bodies()["bottle"]["pose"][:3])
        hand = Rotation.from_euler("y", 15, degrees=True)
        point = bottle + [0, 0, 0.015] - hand.apply([0.015, 0, 0])
        self.move("left", left.grasp_point() + [0, 0, 0.14], left.pose()[1], 70, "left_clearance")
        self.free_approach("left", point - hand.apply([0.10, 0, 0]) + [0, 0, 0.10], hand, "left_approach_high")
        self.grip("left", opening_for_gap(self.arms["left"].robot, 0.085), 40, "left_open")
        hand = Rotation.from_euler("y", 30, degrees=True)
        bottle = np.asarray(self.t.bodies()["bottle"]["pose"][:3])
        point = bottle + [0, 0, 0.035] - hand.apply([0.015, 0, 0])
        self.free_approach("left", point, hand, "left_grasp_entry")
        self.close("left", "bottle")
        hand = Rotation.from_euler("z", 180, degrees=True) * Rotation.from_euler("y", 15, degrees=True)
        cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
        point = cap + [0, 0, 0.006] - hand.apply([0.015, 0, 0])
        self.move("right", right.grasp_point() + [0, 0, 0.14], right.pose()[1], 70, "right_clearance")
        self.grip("right", opening_for_gap(self.arms["right"].robot, 0.065), 40, "right_open")
        self.free_approach("right", point + [0, 0, 0.12], hand, "right_approach_high")
        self.move("right", point, hand, 100, "right_grasp_entry")
        self.close("right", "cap")
        self.hold("right", 20, "bimanual_dwell")
        for cycle in range(12):
            if self.t.obj.release_events:
                break
            cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
            offset = right.grasp_point() - cap
            rotation = right.pose()[1]
            twist = Rotation.from_euler("z", 70, degrees=True)
            self.move(
                "right",
                cap + twist.apply(offset) + [0, 0, 0.0027 * 70 / 360],
                twist * rotation,
                70,
                "twist_" + str(cycle),
            )
            self.hold("right", 15, "twist_dwell")
            if self.t.obj.release_events:
                break
            self.grip("right", opening_for_gap(self.arms["right"].robot, 0.046), 15, "cap_open_regrasp")
            point = right.grasp_point().copy()
            self.move("right", point + [0, 0, 0.065], right.pose()[1], 35, "cap_reset_clearance")
            self.move("right", point + [0, 0, 0.065], hand, 60, "cap_reset_orientation")
            cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
            self.move("right", cap - hand.apply([0.015, 0, 0]), hand, 40, "cap_regrasp_entry")
            self.close("right", "cap")
        if not self.t.obj.release_events:
            raise RuntimeError("physical_thread_end_not_reached")
        self.move(
            "right", right.grasp_point() + [0, 0, 0.10], right.pose()[1], 70, "separate_cap", carry=True, support=True
        )
        self.hold("right", 20, "separate_dwell", carry=True)
        p, q = self.env.scene_manager.layout_manager.get_instance_pose(0, label="cap_zone")
        cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
        dest = right.grasp_point() + np.r_[demo.as_np(p)[:2] - cap[:2], 0.0]
        self.move("right", dest, right.pose()[1], 80, "transfer_cap", carry=True)
        cap = np.asarray(self.t.bodies()["cap"]["pose"][:3])
        low = right.grasp_point() + [0, 0, float(demo.as_np(p)[2] + 0.035 - cap[2])]
        self.move("right", low, right.pose()[1], 60, "lower_cap", carry=True)
        self.grip("right", 1.0, 40, "release_cap")
        self.hold("right", 90, "final_settle")


def eval_one_episode(TASK_ENV, model_client):
    out = Path(TASK_ENV.unscrew_output)
    controller = None
    failure = None
    try:
        controller = DesktopScrew(TASK_ENV, out)
        controller.run()
    except Finished:
        pass
    except Exception as exc:
        failure = repr(exc)
        (out / "controller_error.txt").write_text(traceback.format_exc())
        print("[desktop screw failure]", failure, flush=True)
    finally:
        if controller is not None:
            if not controller.t.judge.terminal:
                controller.t.judge.fail("controller_stopped:" + str(failure))
            report = dict(
                scope=__doc__,
                scene=TASK_ENV.unscrew_scene,
                task="g1d_bimanual_unscrew",
                executed_steps=len(controller.frames),
                controller_step_budget=int(task_spec()["max_steps"]),
                controller_steps_remaining=max(0, int(task_spec()["max_steps"]) - len(controller.frames)),
                stopped_by_controller_budget=bool(failure and "controller_step_budget" in failure),
                last_phase=controller.phase,
                failure=failure,
                full_task_success=bool(controller.t.judge.success and failure is None),
                judgement=controller.t.judge.result(),
                frames=controller.frames,
            )
            (out / "screw.json").write_text(json.dumps(report, indent=2) + "\n")
            (out / "actions.json").write_text(json.dumps(controller.actions) + "\n")
            controller.t.ledger.close()
            TASK_ENV.success[0] = report["full_task_success"]
            print("[desktop screw result]", json.dumps({k: v for k, v in report.items() if k != "frames"}), flush=True)
        else:
            if isinstance(getattr(TASK_ENV, "rsr_telemetry", None), DesktopScrewTelemetry):
                TASK_ENV.rsr_telemetry.ledger.close()
            (out / "initialization_error.json").write_text(
                json.dumps(dict(failure=failure, full_task_success=False), indent=2) + "\n"
            )
            TASK_ENV.success[0] = False
        TASK_ENV.end_flag[0] = True
