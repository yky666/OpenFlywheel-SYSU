"""Native bimanual screw candidate; only bounded original motor targets are sent."""

import gzip
import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo as base
from scripts.dexhands.bench.arm_mesh_guard import ArmMeshGuard
from scripts.dexhands.bench.beans_feedback import FeedbackPour
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.joint_segments import JointSegments, preview_motor_command
from scripts.dexhands.bench.pose_plan import PosePlanner
from scripts.dexhands.cup_grasp_demo import HANDS, HandArm
from scripts.g1d.dexterous_prop_adapter import wrist_target
from scripts.g1d.unscrew_runtime.dexterous_evidence import validate


def screw_orbit(point, orientation, centre, axis, degrees, pitch_m):
    point, centre, axis = (np.asarray(value, float) for value in [point, centre, axis])
    if (
        any(value.shape != (3,) for value in [point, centre, axis])
        or not np.isfinite(np.r_[point, centre, axis, degrees, pitch_m]).all()
        or np.linalg.norm(axis) < 1e-9
        or not 0 <= degrees <= 90
        or pitch_m != 0.0027
    ):
        raise ValueError("Finite bounded original-pitch screw proposal required")
    axis = axis / np.linalg.norm(axis)
    turn = Rotation.from_rotvec(axis * np.radians(degrees))
    return np.asarray(centre) + turn.apply(point - centre) + axis * pitch_m * degrees / 360, turn * orientation


def screw_feedback_reference(start, orientation, centre, axis, measured_rotation, elapsed_s):
    """Original screw orbit with a bounded lead from the measured wrist angle."""
    axis = np.asarray(axis, float)
    if axis.shape != (3,) or not np.isfinite(axis).all() or np.linalg.norm(axis) < 1e-9:
        raise ValueError("Finite nonzero screw axis required")
    if not np.isfinite(elapsed_s) or elapsed_s < 0:
        raise ValueError("Finite nonnegative elapsed time required")
    axis = axis / np.linalg.norm(axis)
    measured = float(np.degrees(np.dot((measured_rotation * orientation.inv()).as_rotvec(), axis)))
    lead = 6 * min(1.0, elapsed_s)
    degrees = min(90.0, max(0.0, measured) + lead)
    point, rotation = screw_orbit(start, orientation, centre, axis, degrees, 0.0027)
    return point, rotation, measured


class ScrewGraspTelemetry:
    def __init__(self, expert, output):
        self.expert = expert
        self.last = None
        self.rows = None
        self.log = gzip.open(output / "native_grasp_measurements.jsonl.gz", "wt", compresslevel=1)

    def sample(self):
        expert = self.expert
        step = int(expert.env.take_action_cnt[0])
        if step == self.last:
            return self.rows
        contacts = expert.env.rsr_contacts
        contacts.sample()
        rows = {}
        for arm, label, side in zip(expert.arms, expert.objects, ["left", "right"]):
            body = expert.body_names[label]
            centre, rotation, _, bottom, _ = expert.object(label)
            path = expert.native.obj.usd_prim_path + "/" + body
            fingers = {
                expert.finger_links[side].get(link.rsplit("/", 1)[-1])
                for link, target in contacts.pairs
                if target == path
            } - {None}
            position, hand_rotation = arm.pose()
            rows[label] = dict(
                fingers=sorted(fingers),
                sensor_error=contacts.error,
                height=float(bottom - expert.table),
                relative=hand_rotation.inv().apply(centre - position).tolist(),
                upright_deg=float(np.degrees(np.arccos(np.clip(rotation.apply([0, 0, 1])[2], -1, 1)))),
                cup_centre_world=centre.tolist(),
                tcp_world=arm.grasp_point().tolist(),
            )
        self.last, self.rows = step, rows
        self.log.write(json.dumps(dict(step=step, measurements=rows)) + "\n")
        self.log.flush()
        return rows

    def close(self):
        self.log.close()


class WujiScrew(JointSegments, FeedbackPour):
    body_names = {"source_cup": "bottle", "target_cup": "cap"}

    def __init__(self, env):
        self.env = env
        self.native = env.ensure_measurements()
        self.manager = env.robot_manager
        self.layout = env.scene_manager.layout_manager
        self.robots = sorted((r for r in self.manager.robot_list if r.type == "target"), key=lambda r: r.arm_name)
        self.model = self.robots[0].asset_name
        if self.model != "g1d_wuji_hand2_2" or env.task_name != "g1d_bimanual_unscrew":
            raise ValueError("Only the original Wuji2.2 bimanual screw task is admitted")
        self.case = json.loads(os.environ["ROBORSR_CASE_JSON"])
        self.proposals = self.case["screw_pinch_proposals"]
        _, self.finger_links, _ = validate(self.native.dexterous_hand_evidence)
        self.profile = HANDS[self.model]
        self.objects = ["source_cup", "target_cup"]
        self.arms = [
            HandArm(env, r, np.asarray(self.proposals[side]["open"]["pinch_midpoint_hand_frame_m"]))
            for r, side in zip(self.robots, ["left", "right"])
        ]
        self.hold = {a.arm_key: a.q().copy() for a in self.arms}
        self.hand = {
            a.grip_key: base.demo.as_np(a.key.data.joint_pos[0, list(a.robot.gripper_joint_indices)]).copy()
            for a in self.arms
        }
        self.bias = {a.arm_key: np.zeros(7) for a in self.arms}
        self.velocity = {a.arm_key: np.zeros(7) for a in self.arms}
        self.grasp_hand = {}
        self.table = env.unscrew_table_top
        self.planners = {a.arm_key: PosePlanner(a, self.model) for a in self.arms}
        self.arm_mesh_guard = ArmMeshGuard(self)
        for arm in self.arms:
            self.planners[arm.arm_key].solution_filter = lambda q, a=arm: self.mesh_clear(a, q)
        self.keep_shoulders_outside_torso()
        self.gate = GraspGate()
        self.phase, self.planning_reports = "initial", {}
        self.verified_bimanual_grasp = False
        self.telemetry = ScrewGraspTelemetry(self, Path(os.environ["ROBORSR_EPISODE_DIR"]))
        self.static_hulls = {}
        self.neck = set()
        cap = self.native.world["body_geometry"]["cap"]
        pose = np.asarray(cap["reference_pose"])
        cloud = base.demo.from_wxyz(pose[3:]).apply(cap["points_body_local"]) + pose[:3]
        lo, hi = cloud.min(0) - 0.006, cloud.max(0) + 0.006
        for row in self.native.world["colliders"]:
            v = np.asarray(row["vertices"])
            if row["label"] == "bottle" and np.all(v.max(0) >= lo) and np.all(v.min(0) <= hi):
                self.neck.add(row["name"])

    def mesh_clear(self, arm, positions):
        passed, reason = self.arm_mesh_guard.clear(arm, positions)
        self.arm_mesh_guard.report = dict(passed=passed, **(reason or {}))
        return passed

    def keep_shoulders_outside_torso(self):
        # Retain the original screw controller's conservative abduction bounds.
        for arm in self.arms:
            planner = self.planners[arm.arm_key]
            if arm.arm_key.startswith("left"):
                planner.lower[1] = max(planner.lower[1], 0.15)
            else:
                planner.upper[1] = min(planner.upper[1], -0.15)

    def object(self, label):
        if label not in self.body_names:
            return base.demo.Robot.object(type("ObjectReader", (), {"lm": self.layout})(), label)
        name = self.body_names[label]
        pose = np.asarray(self.native.bodies()[name]["pose"])
        rotation = base.demo.from_wxyz(pose[3:])
        points = np.asarray(self.native.world["body_geometry"][name]["points_body_local"])
        world = rotation.apply(points) + pose[:3]
        centre = rotation.apply((points.min(0) + points.max(0)) / 2) + pose[:3]
        return centre, rotation, np.ptp(points, axis=0), float(world[:, 2].min()), float(world[:, 2].max())

    def refresh_guard(self, arm):
        guard = self.arm_mesh_guard
        bodies = self.native.bodies()
        obstacles = []
        for row in self.native.world["colliders"]:
            if row["native_body"] is None:
                if row["name"] not in self.static_hulls:
                    self.static_hulls[row["name"]] = guard.geometry.hull(row["name"], row["vertices"])
                hull = self.static_hulls[row["name"]]
            else:
                pose = np.asarray(bodies[row["native_body"]]["pose"])
                vertices = base.demo.from_wxyz(pose[3:]).apply(row["vertices_body_local"]) + pose[:3]
                hull = guard.geometry.hull(row["name"], vertices)
            obstacles.append(hull)
        guard.scene_obstacles = obstacles
        guard.scene_allowed_pairs = [
            (name, row["name"])
            for side in ["left", "right"]
            for name, digit in self.finger_links[side].items()
            if digit in {"thumb", "index"}
            for row in self.native.world["colliders"]
            if side == "left"
            and row["label"] == "bottle"
            or side == "right"
            and (row["label"] == "cap" or row["name"] in self.neck)
        ]
        guard.scene_carried = []
        if self.native.obj.release_events and self.arms[1].arm_key in self.grasp_hand:
            position, rotation = self.arms[1].pose()
            for row, hull in zip(self.native.world["colliders"], obstacles):
                if row["label"] == "cap":
                    guard.scene_carried.append(
                        dict(
                            name=row["name"],
                            anchor_link=self.arms[1].robot.ee_link_name,
                            vertices_local=rotation.inv().apply(hull["vertices"] - position),
                        )
                    )
            cap_names = {row["name"] for row in self.native.world["colliders"] if row["label"] == "cap"}
            guard.scene_obstacles = [hull for hull in obstacles if hull["name"] not in cap_names]

    def move(self, arm, point, rotation, hand, frames, phase):
        self.native.moving_side = "left" if arm.arm_key.startswith("left") else "right"
        self.refresh_guard(arm)
        yield from super().move(arm, point, rotation, hand, frames, phase)

    def wait_pose(self, arm, label, point, rotation, frames=450):
        side = "left" if arm is self.arms[0] else "right"
        profile = self.profile
        opened = np.asarray(self.proposals[side]["open"]["positions_rad"])
        self.profile = profile._replace(preshape=opened)
        try:
            yield from super().wait_pose(arm, label, point, rotation, frames)
        finally:
            self.profile = profile

    def check_held(self):
        if self.native.judge.terminal and not self.native.judge.success:
            raise GraspFailure("original_screw_judge_failed: " + str(self.native.judge.result()))
        rows = self.telemetry.sample()
        if any(row["sensor_error"] for row in rows.values()):
            raise GraspFailure("original_screw_contact_sensor_unavailable")
        for label in self.gate.acquired:
            self.gate.require_held(label, rows[label])

    @property
    def grasp_validated(self):
        return self.verified_bimanual_grasp

    def acquire(self, index):
        arm, label = self.arms[index], self.objects[index]
        proposal = self.proposals["left" if index == 0 else "right"]
        opened, closed = np.asarray(proposal["open"]["positions_rad"]), np.asarray(proposal["closed"]["positions_rad"])
        centre, _, _, bottom, top = self.object(label)
        point = centre.copy()
        frame = self.case.get("screw_grasp_frames", {}).get("left" if index == 0 else "right", {})
        self.planners[arm.arm_key].posture_reference = frame.get("posture_reference_rad")
        if index == 0:
            height = float(frame.get("height_m", min(0.10, 0.6 * (top - bottom))))
            if not np.isfinite(height) or not 0.02 <= height <= top - bottom - 0.02:
                raise ValueError("Bottle grasp proposal must lie on the measured original body")
            point[2] = bottom + height
        offset = np.asarray(frame.get("approach_offset_m", [-0.08 if index == 0 else 0.08, 0, 0.03]), float)
        if offset.shape != (3,) or not np.isfinite(offset).all() or np.linalg.norm(offset) > 0.16:
            raise ValueError("Finite bounded approach proposal required")
        selected = None
        reports = []
        self.arm_mesh_guard.planning_hand_targets[arm.grip_key] = opened
        yaws = [-60, -30, 0, 30, 60, -90, 90, -120, 120, 180] if index == 0 else [60, 30, 0, -30, -60, 90, -90, 180]
        swivels = [-30, 0, 30, -60, 60, -90, 90, 180] if index == 0 else [30, 0, -30, 60, -60, 90, -90, 180]
        for name, values in [("yaw_deg", yaws), ("swivel_deg", swivels)]:
            if name in frame:
                preferred = float(frame[name])
                if not np.isfinite(preferred) or abs(preferred) > 180:
                    raise ValueError("Finite bounded grasp angle required")
                values[:] = [preferred] + [angle for angle in values if angle != preferred]
        for yaw in yaws:
            axis = Rotation.from_euler("z", yaw, degrees=True).apply([-1 if index == 0 else 1, 0, 0])
            for swivel in swivels:
                tangent = Rotation.from_rotvec(axis * np.radians(swivel)).apply([0, 0, -1])
                _, rotation = wrist_target(proposal["open"], point, axis, tangent, [0, 0, -1])
                approach = point + offset
                self.refresh_guard(arm)
                planner = self.planners[arm.arm_key]
                accepted = all(
                    planner.solve(p, rotation) is not None for p in [approach + [0, 0, 0.06], approach, point]
                )
                mesh = self.arm_mesh_guard.report
                reports.append(
                    dict(
                        yaw_deg=yaw,
                        swivel_deg=swivel,
                        accepted=accepted,
                        position_error_m=planner.last_report.get("position_error_m"),
                        angle_error_deg=planner.last_report.get("angle_error_deg"),
                        mesh={k: mesh.get(k) for k in ["kind", "a", "b", "reason"]},
                    )
                )
                self.planning_reports[label + "_screw_pinch"] = reports
                if accepted:
                    selected = rotation, approach
                    break
            if selected is not None:
                break
        self.arm_mesh_guard.planning_hand_targets.pop(arm.grip_key, None)
        if selected is None:
            raise GraspFailure("no_reachable_original_screw_grasp_" + label)
        rotation, approach = selected
        start, home_q = self.hand[arm.grip_key].copy(), arm.q().copy()
        self.phase = "preshape_" + label
        for i in range(60):
            self.check_held()
            yield self.command(arm, arm.grasp_point(), arm.pose()[1], start + (i + 1) / 60 * (opened - start), home_q)
        for goal, phase in [(approach + [0, 0, 0.06], "hover_"), (approach, "approach_"), (point, "align_")]:
            yield from self.move(arm, goal, rotation, opened, 90, phase + label)
            yield from self.wait_pose(arm, label, goal, rotation)
        yield from self.close_at(arm, label, point, rotation, opened, closed)
        return point, rotation, approach

    def close_at(self, arm, label, point, rotation, opened, closed):
        self.phase = "close_opposed_" + label
        start = self.hand[arm.grip_key].copy()
        for i in range(90):
            self.check_held()
            yield self.command(arm, point, rotation, start + (i + 1) / 90 * (closed - start))
        self.grasp_hand[arm.arm_key] = self.hand[arm.grip_key].copy()
        self.gate.history.pop((label, "grip"), None)
        self.gate.last_step.pop((label, "grip"), None)
        yield from self.wait_for_grasp(arm, label, rotation, point, "grip")

    def feedback_screw_turn(self, arm, centre, axis, hand, cycle):
        """Follow the original orbit while certifying each bounded motor command."""
        self.phase = "native_screw_feedback_turn_" + str(cycle)
        start, orientation = arm.grasp_point().copy(), arm.pose()[1]
        planner, guard = self.planners[arm.arm_key], self.arm_mesh_guard
        progress = []
        for index in range(600):
            self.check_held()
            if self.native.obj.release_events:
                return
            requested, rotation, degrees = screw_feedback_reference(
                start, orientation, centre, axis, arm.pose()[1], (index + 1) / 30
            )
            progress.append(degrees)
            if degrees >= 89.0:
                return
            if len(progress) > 120 and progress[-1] - progress[-120] < 0.2:
                raise GraspFailure("native_screw_feedback_stalled")
            self.refresh_guard(arm)
            measured = arm.q().copy()
            lower, upper, endpoint_filter = planner.lower.copy(), planner.upper.copy(), planner.solution_filter
            planner.lower, planner.upper = np.maximum(lower, measured - 0.08), np.minimum(upper, measured + 0.08)
            planner.solution_filter = None
            admitted = None
            try:
                current, current_rotation = arm.grasp_point().copy(), arm.pose()[1]
                for scale in [1, 0.5, 0.25, 0.125]:
                    point = current + scale * (requested - current)
                    turn = (
                        Rotation.from_rotvec(scale * (rotation * current_rotation.inv()).as_rotvec()) * current_rotation
                    )
                    planner.preferred_seeds, planner.previous_goal = [measured.copy()], measured.copy()
                    planner.goal_cache.clear()
                    target = planner.solve(point, turn)
                    if target is None:
                        continue
                    action, trial = preview_motor_command(self, arm, point, turn, hand, target)
                    # The lookahead is not an executed pose. Check the actual
                    # rate-limited command with the original source mesh sweep.
                    if guard.certify_direct(arm, measured, action[arm.arm_key]):
                        admitted = action, trial
                        break
            finally:
                planner.lower, planner.upper, planner.solution_filter = lower, upper, endpoint_filter
            self.planning_reports[self.phase] = dict(
                frame=index,
                measured_wrist_turn_deg=degrees,
                pose=planner.last_report,
                mesh=guard.report,
                native_thread_turn_rad=float(self.native.obj.unwrapped_angle)
                if hasattr(self.native.obj, "unwrapped_angle")
                else None,
            )
            if admitted is None:
                raise GraspFailure("no_certified_screw_feedback_step")
            action, trial = admitted
            for name in ["hold", "hand", "bias", "velocity"]:
                setattr(self, name, getattr(trial, name))
            yield action
        raise GraspFailure("native_screw_feedback_budget_exhausted")

    def actions(self):
        self.phase = "plan_original_bimanual_screw"
        yield {k: v.copy() for k, v in (self.hold | self.hand).items()}
        yield from self.acquire(0)
        point, orientation, approach = yield from self.acquire(1)
        self.verified_bimanual_grasp = True
        arm = self.arms[1]
        proposal = self.proposals["right"]
        opened, closed = np.asarray(proposal["open"]["positions_rad"]), np.asarray(proposal["closed"]["positions_rad"])
        transport = self.case.get("screw_turn_transport", "cartesian")
        if transport not in {"cartesian", "certified_joint_segments", "feedback_orbit"}:
            raise GraspFailure("unsupported_screw_turn_transport")
        angles = [30, 60, 90] if transport == "certified_joint_segments" else [15, 30, 45, 60, 75, 90]
        self.planning_reports["screw_turn_transport"] = dict(mode=transport, native_validated=False)
        for cycle in range(12):
            if self.native.obj.release_events:
                break
            centre, _, _, _, _ = self.object("target_cup")
            axis = self.object("source_cup")[1].apply([0, 0, 1])
            start, start_rotation = arm.grasp_point().copy(), arm.pose()[1]
            if transport == "feedback_orbit":
                yield from self.feedback_screw_turn(arm, centre, axis, closed, cycle)
                goal, rotation = arm.grasp_point().copy(), arm.pose()[1]
            for degrees in [] if transport == "feedback_orbit" else angles:
                goal, rotation = screw_orbit(start, start_rotation, centre, axis, degrees, 0.0027)
                if transport == "certified_joint_segments":
                    # A local twist may use the complete swept joint-curve
                    # certificate, avoiding repeated stops at 3 degree poses.
                    # Held geometry, motor rates and native contact remain
                    # checked by move()/check_held(); this never skips a guard.
                    yield from self.move(
                        arm, goal, rotation, closed, 30, "native_screw_joint_turn_" + str(cycle) + "_" + str(degrees)
                    )
                    yield from self.wait_pose(arm, "target_cup", goal, rotation)
                    if self.native.obj.release_events:
                        break
                    continue
                yield from self.move_cartesian(
                    arm,
                    goal,
                    rotation,
                    closed,
                    30,
                    "native_screw_turn_" + str(cycle) + "_" + str(degrees),
                    "target_cup",
                    self.refresh_guard,
                )
                if self.native.obj.release_events:
                    break
            if self.native.obj.release_events:
                break
            self.gate.acquired.discard("target_cup")
            self.grasp_hand.pop(arm.arm_key, None)
            start_hand = self.hand[arm.grip_key].copy()
            self.phase = "release_cap_for_native_regrasp"
            for i in range(45):
                self.check_held()
                yield self.command(arm, goal, rotation, start_hand + (i + 1) / 45 * (opened - start_hand))
            retreat = goal + (approach - point)
            yield from self.move(arm, retreat, orientation, opened, 90, "reset_right_wrist_clear_of_cap")
            centre, _, _, _, _ = self.object("target_cup")
            point = centre.copy()
            yield from self.move(arm, point, orientation, opened, 90, "return_to_original_cap")
            yield from self.wait_pose(arm, "target_cup", point, orientation)
            yield from self.close_at(arm, "target_cup", point, orientation, opened, closed)
        if not self.native.obj.release_events:
            raise GraspFailure("original_native_thread_end_not_reached")
        lift = arm.grasp_point() + self.object("source_cup")[1].apply([0, 0, 0.04])
        yield from self.move_cartesian(
            arm, lift, arm.pose()[1], closed, 90, "separate_native_cap", "target_cup", self.refresh_guard
        )
        centre, cap_rotation, extent, bottom, _ = self.object("target_cup")
        zone, zone_rotation, _, _, zone_top = self.object("cap_zone")
        turn = zone_rotation * cap_rotation.inv()
        desired_centre = np.r_[zone[:2], zone_top + (centre[2] - bottom) + 0.008]
        goal = desired_centre + turn.apply(arm.grasp_point() - centre)
        rotation = turn * arm.pose()[1]
        yield from self.move_cartesian(
            arm, goal + [0, 0, 0.06], rotation, closed, 150, "transfer_native_cap", "target_cup", self.refresh_guard
        )
        yield from self.move_cartesian(
            arm, goal, rotation, closed, 90, "lower_native_cap", "target_cup", self.refresh_guard
        )
        self.gate.acquired.discard("target_cup")
        self.grasp_hand.pop(arm.arm_key, None)
        start = self.hand[arm.grip_key].copy()
        self.phase = "release_original_cap_in_zone"
        for i in range(60):
            self.check_held()
            yield self.command(arm, goal, rotation, start + (i + 1) / 60 * (opened - start))
        retreat = goal + [0.08, 0, 0.10]
        yield from self.move(arm, retreat, rotation, opened, 90, "withdraw_from_original_cap")
        self.phase = "original_screw_final_stability"
        for _ in range(120):
            self.check_held()
            if self.native.judge.success:
                return
            yield self.command(arm, retreat, rotation, opened)

    def finish_check(self):
        if not self.verified_bimanual_grasp or not self.native.update() or not bool(self.env.task_success[0]):
            raise GraspFailure("original_screw_complete_task_not_passed: " + str(self.native.judge.result()))


def eval_one_episode(TASK_ENV, model_client):
    original = base.CupPour
    try:
        base.CupPour = WujiScrew
        return base.eval_one_episode(TASK_ENV, model_client)
    finally:
        base.CupPour = original
        telemetry = getattr(TASK_ENV, "rsr_telemetry", None)
        output = Path(os.environ["ROBORSR_EPISODE_DIR"])
        if telemetry is not None and output.exists():
            (output / "original_screw_judgement.json").write_text(json.dumps(telemetry.judge.result(), indent=2))


if __name__ == "__main__":
    gpu = os.environ.get("ROBODOJO_GPU_INDEX", "0")
    user_config = Path(os.environ["ROBORSR_EPISODE_DIR"]).parent / "kit-user.json"
    base.demo.main(
        extra_kit_args=(
            "--/app/extensions/fsWatcherEnabled=false --/app/settings/persistent=false "
            f"--/app/userConfigPath={user_config} "
            f"--/renderer/multiGpu/enabled=false --/renderer/activeGpu={gpu} "
            "--/plugins/carb.tasking.plugin/threadCount=8 "
            "--/plugins/omni.tbb.globalcontrol/maxThreadCount=8"
        ),
        policy_module="scripts.dexhands.bench.wuji22_screw",
    )
