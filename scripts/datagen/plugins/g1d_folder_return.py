"""Original-geometry folder collection and independent native trace audit."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.folder_runtime.expert import Episode as Episode, ReplayEpisode as ReplayEpisode
from scripts.g1d.folder_runtime.protocol import load
from scripts.g1d.folder_runtime.shape import load_profile, reconstruct
from scripts.g1d.unscrew_runtime.judge import Judge

TASK = "g1d_folder_return"
ACCEPTANCE = "source_folder_native_geometry_contacts_motion_v1"
STEP_LIM = 3000
HOLD = 1  # The native judge already requires all 30 final stable controls.
TAIL = 0


def profile_matches(recorded, expected):
    if set(recorded) != set(expected):
        return False
    if any(recorded[key] != expected[key] for key in expected if key != "points"):
        return False
    return np.array_equal(np.asarray(recorded["points"]), expected["points"])


def audit(privileged, quality):
    from env.global_configs import ASSETS_PATH
    from scripts.g1d.unscrew_runtime.kinematics import Chain
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry
    from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes

    trace = json.loads(np.asarray(privileged["native_trace_json"], dtype=np.uint8).tobytes())
    expected_profile = load_profile()
    if not profile_matches(trace["profile"], expected_profile):
        raise AssertionError("Folder geometry profile binding changed")
    trace["profile"] = expected_profile
    frames = trace["frames"]
    if not frames or len(frames) != quality["frames"]:
        raise AssertionError("Missing native folder controls")
    urdf = Path(ASSETS_PATH) / "Robots/g1d/g1d_dex1.urdf"
    if hashlib.sha256(urdf.read_bytes()).hexdigest() != trace["robot_urdf_sha256"]:
        raise AssertionError("Robot geometry source changed")
    geometry = RobotGeometry(urdf)
    room = RoomClearance(geometry, trace["world"]["colliders"])
    judge = Judge(load(TASK))
    reference = dict(zip(trace["reset"]["joint_names"], trace["reset"]["measured"]))
    previous = {
        side: np.array(
            [
                reference[side + "_" + n + "_joint"]
                for n in (
                    "shoulder_pitch",
                    "shoulder_roll",
                    "shoulder_yaw",
                    "elbow",
                    "wrist_roll",
                    "wrist_pitch",
                    "wrist_yaw",
                )
            ]
        )
        for side in ("left", "right")
    }
    velocities = {side: np.zeros(7) for side in previous}
    for index, frame in enumerate(frames):
        if frame["step"] != index:
            raise AssertionError("Noncontiguous folder controls")
        raw = frame["metrics"]["raw"]
        rows = raw["substep_contacts"]
        if len(rows) != 10 or any(r["control_step"] != index or r["contact_sensor_error"] for r in rows):
            raise AssertionError("Native 300Hz contact samples missing or crossed control frames")
        if not np.isclose(raw["physics_dt"], 1 / 300) or raw["expected_physics_steps"] != 10:
            raise AssertionError("Native physics clock differs")
        if not raw["contact_reporting_seen"] and index >= 30:
            raise AssertionError("No physical contact evidence")
        if np.abs(raw["active_joint_velocity"]).max() > 1.2 or np.abs(raw["active_joint_acceleration"]).max() > 4.001:
            raise AssertionError("Native joint motion limit exceeded")
        if not room.check(measured_robot_meshes(geometry, frame["native_link_poses"]))["passed"]:
            raise AssertionError("Native robot/room geometry overlap")
        torso = np.asarray(frame["torso_pose"])
        br = Rotation.from_quat(torso[[4, 5, 6, 3]])
        for side in previous:
            names = [
                side + "_" + n + "_joint"
                for n in (
                    "shoulder_pitch",
                    "shoulder_roll",
                    "shoulder_yaw",
                    "elbow",
                    "wrist_roll",
                    "wrist_pitch",
                    "wrist_yaw",
                )
            ]
            target = np.asarray(frame["command_joint_positions"][side + "_arm_joint_state"])
            velocity = (target - previous[side]) * 30
            acceleration = (velocity - velocities[side]) * 30
            if not np.isfinite(target).all() or abs(velocity).max() > 1.20001 or abs(acceleration).max() > 4.0001:
                raise AssertionError("Recorded motor command motion limit exceeded")
            previous[side], velocities[side] = target, velocity
            fk = Chain(urdf, "torso_link", side + "_dex1_base_link", names).fk(target)
            expected = torso[:3] + br.apply(fk[:3, 3] + fk[:3, :3] @ [0.12, 0, 0])
            native = np.asarray(frame["native_link_poses"][side + "_dex1_base_link"])
            rotation = Rotation.from_quat(native[[4, 5, 6, 3]])
            actual = native[:3] + rotation.apply([0.12, 0, 0])
            if np.linalg.norm(expected - actual) > 0.002 or (
                br * Rotation.from_matrix(fk[:3, :3]) * rotation.inv()
            ).magnitude() > np.deg2rad(2):
                raise AssertionError("Native TCP tracking failed")
        judge.update(reconstruct(raw, trace["profile"]), index)
    if not judge.success or quality.get("expert_failure") is not None:
        raise AssertionError("Independent source folder protocol failed: " + str(judge.result()))
    return dict(independent_native_success=True, frames=len(frames), judgement=judge.result())
