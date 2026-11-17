"""Independent Sharpa/Wuji named-block expert; uses real hand joints and genuine head/third-person cameras.

Run with its matching g1d_<sharpa|wuji21|wuji22>_pick_named_block env and task. Objects evolve under normal
physics; no pose writes or attachments. Every attempt writes an auditable object/action trace, including failures.
"""

import hashlib
import json
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.dexhands import (
    block_pattern_demo as bp,  # noqa: E402
    named_block_contract as contract,  # noqa: E402
    sharpa_pinch_profile as sharpa_profile,  # noqa: E402
)
from scripts.dexhands.contact_geometry import pad_contacts
from scripts.dexhands.kinematics import fk
from scripts.g1d import scripted_demo as sd  # noqa: E402

SOURCE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def control_pinch(robot):
    pinch = bp.PINCHES[robot.asset_name]
    if robot.asset_name == "g1d_sharpa_wave":
        profile = sharpa_profile.hand_profile(robot)
        pinch = pinch._replace(closed=tuple(profile["closed"]), open=tuple(profile["open"]))
    return pinch


def control_contacts(robot, pinch):
    if robot.asset_name == "g1d_sharpa_wave":
        return [(name, np.asarray(point)) for name, point in sharpa_profile.hand_profile(robot)["contact_offsets"]]
    return pad_contacts(robot, pinch)


class NamedArm(bp.PinchArm):
    """Track the aperture-dependent contact centre instead of a fixed 30 mm pinch centre."""

    def __init__(self, env, robot, geo):
        super().__init__(env, robot, geo)
        self.hand_tree = ET.parse(Path(robot.robot_file) / "robot.urdf").getroot()
        hand = json.loads((Path(robot.robot_file) / "model_contract.json").read_text())["hands"][robot.config_key]
        self.hand_names = hand["joints"]
        self.pinch = control_pinch(robot)

        self.tip_links = control_contacts(robot, self.pinch)

    def choose_nominal(self, err):
        identity = str(self.robot.robot_file) + self.arm_key + str(self.lim.tolist())
        key = hashlib.sha256(identity.encode()).hexdigest()[:20]
        folder = Path(os.environ.get("DEXHAND_IK_CACHE_DIR", "output/dexhands/ik_cache"))
        path = folder / (key + ".json")
        if path.exists():
            candidate = np.asarray(json.loads(path.read_text()), float)
            if candidate.shape == self.q().shape and np.isfinite(candidate).all():
                fitted = self.solve(err, candidate)
                if np.linalg.norm(fitted.fun[:3]) < 0.003 and np.linalg.norm(fitted.fun[3:]) < 0.005:
                    print(f"[named_ik] reused validated nominal for {self.arm_key}", flush=True)
                    return fitted.x
        result = super().choose_nominal(err)
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (key + f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps(result.tolist()))
        temporary.replace(path)
        return result

    def solve(self, err, seed):
        return least_squares(
            err,
            np.clip(seed, *self.lim.T),
            bounds=(self.lim[:, 0], self.lim[:, 1]),
            xtol=1e-6,
            max_nfev=80,
        )

    def hand_points(self, q):
        transforms = fk(self.hand_tree, dict(zip(self.hand_names, q)))
        inv = np.linalg.inv(transforms[self.robot.ee_link_name])
        return [(inv @ transforms[name] @ np.r_[offset, 1.0])[:3] for name, offset in self.tip_links]

    def hand_point(self, q):
        points = self.hand_points(q)
        return (points[0] + points[1]) / 2

    def grasp_point(self):
        if not hasattr(self, "hand_tree"):
            return super().grasp_point()
        q = sd.as_np(self.key.data.joint_pos[0, list(self.robot.gripper_joint_indices)])
        pos, rot = sd.Arm.pose(self)
        return pos + rot.apply(self.hand_point(q))

    def target_aperture(self, g):
        if self.robot.asset_name == "g1d_sharpa_wave" or getattr(self, "contact_mode", False):
            # Contact can stop the fingers before their unloaded target pose.
            q = sd.as_np(self.key.data.joint_pos[0, list(self.robot.gripper_joint_indices)])
        else:
            closed, opened = bp.pinch_joints(self.robot, self.pinch)
            q = closed + np.clip(g, 0, 1) * (opened - closed)
        self.REACH = self.geo.frame.inv().apply(self.hand_point(q))


class NamedRobot(bp.PinchRobot):
    DESCEND = 90

    def make_arm(self, env, robot):
        geometry = bp.geometry(robot, bp.PINCHES[robot.asset_name])
        if robot.asset_name == "g1d_sharpa_wave":
            profile = sharpa_profile.hand_profile(robot)
            geometry = geometry._replace(
                frame=Rotation.from_matrix(profile["frame_matrix"]), point=np.asarray(profile["pinch_point"])
            )
        return NamedArm(env, robot, geometry)

    def grip_z(self, bottom, top):
        if self.arms[0].robot.asset_name == "g1d_sharpa_wave":
            low = max(sharpa_profile.hand_profile(arm.robot)["hand_low_m"] for arm in self.arms)
            return max(min(bottom + low + bp.CLEAR, top - bp.TIP_IN), (bottom + top) / 2)
        return super().grip_z(bottom, top)

    def hand_joints(self, action):
        out = dict(action)
        for arm in self.arms:
            if arm.grip_key not in out:
                continue
            limits = arm.robot.hand_limits()
            closed, opened = bp.pinch_joints(arm.robot, arm.pinch)
            rest = np.clip(0.0, limits[:, 0], limits[:, 1])
            if arm.robot.asset_name == "g1d_sharpa_wave":
                rest[9:] = opened[9:]  # Keep the non-pinching fingers retracted during pre-opening.
            g = float(np.clip(out[arm.grip_key][0], 0.0, 2.0))
            q = closed + g * (opened - closed) if g <= 1.0 else opened + (g - 1.0) * (rest - opened)
            out[arm.grip_key] = list(np.clip(q, limits[:, 0], limits[:, 1]))
        return out

    def aperture_command(self, width):
        if not hasattr(self, "aperture_curve"):
            arm = self.arms[0]
            closed, opened = bp.pinch_joints(arm.robot, arm.pinch)
            gs = np.linspace(0, 1, 41)
            axis = arm.geo.frame.as_matrix()[:, 1]
            gaps = []
            for g in gs:
                points = arm.hand_points(closed + g * (opened - closed))
                gaps.append((points[1] - points[0]) @ axis)
            if gaps[-1] < gaps[0]:
                gaps = [-gap for gap in gaps]
            if np.any(np.diff(gaps) < -0.001):
                raise ValueError("Non-monotonic physical pinch aperture")
            self.aperture_curve = (np.asarray(gaps), gs)
        return float(np.interp(width, *self.aperture_curve))

    def opening(self, width):
        if self.arms[0].robot.asset_name == "g1d_sharpa_wave":
            # Real unloaded pads settled at 27 mm for the fitted 37 mm command.
            # A legal 30% relaxation of thumb/index opens their FK span to 50 mm.
            return 1.3
        return self.aperture_command(width + 0.012)

    def closing(self, width):
        self.close_command = self.aperture_command(max(width - 0.006, 0))
        return self.close_command

    def pick_layer(self, label):
        """Atomic pickup has no stacking layer or pattern card."""
        return 0.0

    def _command(self, arm, point, rot, grip):
        arm.target_aperture(grip)
        command = super()._command(arm, point, rot, grip)
        if self.step % 20 == 1:
            angle = np.degrees((rot * arm.pose()[1].inv()).magnitude())
            if arm.robot.asset_name == "g1d_sharpa_wave":
                q = sd.as_np(arm.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)])
                points = arm.hand_points(q)
                gap = abs((points[1] - points[0]) @ arm.geo.frame.as_matrix()[:, 1])
                print(f"[named_pad] actual_gap_m={gap:.5f} q9={np.round(q[:9], 3).tolist()}", flush=True)
            print(
                f"[named_control] target={np.round(point, 3)} "
                f"actual={np.round(arm.grasp_point(), 3)} angle={angle:.1f} grip={grip:.3f} "
                f"object={np.round(self.object('target_block')[0], 3)}",
                flush=True,
            )
        return command

    def move(self, arm, keys):
        """Track measured finger geometry and follow the target during slow closure."""
        previous = self.grip[arm.grip_key][0]
        tolerance = 0.002 if arm.robot.asset_name == "g1d_sharpa_wave" else 0.008
        for point, rot, grip, count in keys:
            if hasattr(self, "pending_shift"):
                point = np.array(point, copy=True)
                point[:2] += self.pending_shift
                del self.pending_shift
            closing = grip < previous - 0.01 and np.isclose(grip, getattr(self, "close_command", -1))
            if closing:
                arm.contact_mode = True
                count = max(count, 60)
            origin = self.object("target_block")[0].copy() if closing else None
            path = sd.waypoints(arm.grasp_point(), arm.pose()[1], [(point, rot, grip, count)])
            for index, (target, orientation, _) in enumerate(path):
                opening = previous + (grip - previous) * min((index + 1) / count, 1.0)
                for attempt in range(3):
                    adjusted = np.array(target, copy=True)
                    if closing:
                        shift = self.object("target_block")[0][:2] - origin[:2]
                        adjusted[:2] += np.clip(shift, -0.06, 0.06)
                    distance = np.linalg.norm(arm.grasp_point() - adjusted)
                    angle = np.degrees((orientation * arm.pose()[1].inv()).magnitude())
                    if attempt and distance < tolerance and angle < 3.0:
                        break
                    yield self._command(arm, adjusted, orientation, opening)
            # Finish the hover with its requested pose before starting descent.
            # A clipped transit can end far from the waypoint even when IK is solvable.
            settled = 0
            for _ in range(90):
                distance = np.linalg.norm(arm.grasp_point() - adjusted)
                angle = np.degrees((rot * arm.pose()[1].inv()).magnitude())
                settled = settled + 1 if distance < tolerance and angle < 3.0 else 0
                if settled >= 3:
                    break
                yield self._command(arm, adjusted, rot, grip)
            if closing:
                self.pending_shift = np.clip(self.object("target_block")[0][:2] - origin[:2], -0.06, 0.06)
            previous = grip


def actions(env, robot):
    robot.settle = sd.PATTERN_SETTLE
    arm, hand, _, _, _, closed = yield from sd.atomic_pick(robot, "target_block", lift=0.13)
    yield from robot.move(arm, [(arm.grasp_point(), hand, closed, 60)])


def snapshot(robot, labels):
    objects, sizes = {}, {}
    for label in labels:
        centre, rotation, extent, _, _ = robot.object(label)
        q = rotation.as_quat()
        objects[label] = np.r_[centre, q[[3, 0, 1, 2]]].tolist()
        sizes[label] = extent.tolist()
    return objects, sizes


def eval_one_episode(TASK_ENV, model_client):
    env = TASK_ENV
    env.end_on_success = False
    env.get_obs()
    robot = NamedRobot(env)
    limiter = sd.Limiter(env)
    labels = env.blocks(0)
    start, sizes = snapshot(robot, labels)
    fps = 30
    report = dict(
        physics_only=bool(os.environ.get("DEXHAND_PHYSICS_ONLY")),
        task=env.task_name,
        acceptance=contract.ACCEPTANCE,
        expert_sha256=SOURCE_SHA256,
        fps=fps,
        table_z=float(env.table_z(0)),
        start=start,
        sizes=sizes,
        trace=[],
        accepted=False,
    )
    stable = 0
    for action in actions(env, robot):
        sent = robot.hand_joints(limiter(action))
        env.take_action(sent)
        obs = env.get_obs()
        objects, _ = snapshot(robot, labels)
        result = contract.metrics(objects, sizes, start, report["table_z"])
        stable = stable + 1 if result["passed"] else 0
        report["trace"].append(
            dict(
                frame=len(report["trace"]),
                time_s=(len(report["trace"]) + 1) / fps,
                objects=objects,
                **result,
                state={k: np.asarray(v).tolist() for k, v in obs["state"].items()},
                action={k: np.asarray(v).tolist() for k, v in sent.items()},
            )
        )
        if stable >= fps or not env.success[0] or env.is_episode_end():
            break
    report["runtime_ok"] = bool(env.success[0])
    report["accepted"] = stable >= fps and report["runtime_ok"]
    report["audit"] = contract.audit(report)
    out = Path(os.environ.get("DEXHAND_TRACE_DIR", "output/dexhands"))
    out.mkdir(parents=True, exist_ok=True)
    index = env.current_env_seed_map[0]
    (out / f"{env.task_name}_{index}.json").write_text(json.dumps(report, indent=2) + "\n")
    accepted = report["accepted"] and bool(env.success[0])
    print(
        f"[dexhand_named] accepted={accepted} stable={stable} frames={len(report['trace'])} audit={report['audit']}",
        flush=True,
    )
    env.success[0], env.end_flag[0] = accepted, True


if __name__ == "__main__":
    sd.main(policy_module="scripts.dexhands.pick_named_demo")
