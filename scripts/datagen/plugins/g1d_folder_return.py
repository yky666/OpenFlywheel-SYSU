"""Original-geometry folder collection and independent native trace audit."""

import hashlib
import json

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


def audit(privileged, quality, *, task=TASK, reconstruct_frame=reconstruct, profile_id=None, frame_audit=None):
    from types import SimpleNamespace

    from scripts.g1d.unscrew_runtime.kinematics import Chain
    from scripts.g1d.unscrew_runtime.robot import finger_prefixes, source_geometry
    from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes

    trace = json.loads(np.asarray(privileged["native_trace_json"], dtype=np.uint8).tobytes())
    expected_profile = load_profile(profile_id or trace["profile"]["id"])
    if not profile_matches(trace["profile"], expected_profile):
        raise AssertionError("Folder geometry profile binding changed")
    trace["profile"] = expected_profile
    scale = float(trace.get("physical_speed_scale", 1.0))
    if not np.isfinite(scale) or not 1 <= scale <= 2.5:
        raise AssertionError("Invalid recorded physical speed scale")
    velocity_limit, acceleration_limit = 1.2 * scale, 4.0 * scale**2
    frames = trace["frames"]
    if not frames or len(frames) != quality["frames"]:
        raise AssertionError("Missing native folder controls")
    asset_name = trace.get("robot_asset_name", "g1d")
    geometry = source_geometry(SimpleNamespace(asset_name=asset_name))
    urdf = geometry.urdf
    if hashlib.sha256(urdf.read_bytes()).hexdigest() != trace["robot_urdf_sha256"]:
        raise AssertionError("Robot geometry source changed")
    reach = np.array([0.12, 0, 0])
    if asset_name == "g1d_aurora_lite_ws":
        from env.robot_manager.aurora_contract import registered_tcp_offset

        reach = registered_tcp_offset(urdf, "right")
    room = RoomClearance(geometry, trace["world"]["colliders"])
    judge = Judge(load(task))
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
        if asset_name == "g1d_aurora_lite_ws":
            if tuple(raw.get("parallel_finger_prefixes", ())) != finger_prefixes(asset_name, "right"):
                raise AssertionError("Recorded gripper contact identity changed")
            if not np.allclose(raw["measured_gripper_openings"], np.asarray(raw["finger_positions"]) / 0.0425):
                raise AssertionError("Recorded gripper opening differs from native joints")
        rows = raw["substep_contacts"]
        if len(rows) != 10 or any(r["control_step"] != index or r["contact_sensor_error"] for r in rows):
            raise AssertionError("Native 300Hz contact samples missing or crossed control frames")
        if not np.isclose(raw["physics_dt"], 1 / 300) or raw["expected_physics_steps"] != 10:
            raise AssertionError("Native physics clock differs")
        if not raw["contact_reporting_seen"] and index >= 30:
            raise AssertionError("No physical contact evidence")
        if (
            np.abs(raw["active_joint_velocity"]).max() > velocity_limit
            or np.abs(raw["active_joint_acceleration"]).max() > acceleration_limit + 0.001
        ):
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
            if (
                not np.isfinite(target).all()
                or abs(velocity).max() > velocity_limit + 0.00001
                or abs(acceleration).max() > acceleration_limit + 0.0001
            ):
                raise AssertionError("Recorded motor command motion limit exceeded")
            previous[side], velocities[side] = target, velocity
            tool = side + ("_aurora_mount_link" if asset_name == "g1d_aurora_lite_ws" else "_dex1_base_link")
            fk = Chain(urdf, "torso_link", tool, names).fk(target)
            expected = torso[:3] + br.apply(fk[:3, 3] + fk[:3, :3] @ reach)
            native = np.asarray(frame["native_link_poses"][tool])
            rotation = Rotation.from_quat(native[[4, 5, 6, 3]])
            actual = native[:3] + rotation.apply(reach)
            if np.linalg.norm(expected - actual) > 0.002 or (
                br * Rotation.from_matrix(fk[:3, :3]) * rotation.inv()
            ).magnitude() > np.deg2rad(2):
                raise AssertionError("Native TCP tracking failed")
        if frame_audit is not None:
            frame_audit(frame, geometry)
        judge.update(reconstruct_frame(raw, trace["profile"]), index)
    if not judge.success or quality.get("expert_failure") is not None:
        raise AssertionError("Independent source folder protocol failed: " + str(judge.result()))
    return dict(independent_native_success=True, frames=len(frames), judgement=judge.result())
