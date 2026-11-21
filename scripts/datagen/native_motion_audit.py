"""Recompute native full-geometry and motion checks from saved raw measurements."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

ARM = ("shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow", "wrist_roll", "wrist_pitch", "wrist_yaw")


def recorded_motion_limits(trace):
    scale = float(trace.get("requested_physical_speed_scale", 1.0))
    if not np.isfinite(scale) or not 1 <= scale <= 2.5:
        raise AssertionError("Invalid recorded physical speed scale")
    return 1.2 * scale, 4.0 * scale**2


def audit(privileged, quality):
    from env.global_configs import ASSETS_PATH
    from scripts.g1d.unscrew_runtime.kinematics import Chain
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry
    from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes

    if "native_motion_trace_json" not in privileged:
        raise AssertionError("Missing recorded native motion trace")
    trace = json.loads(np.asarray(privileged["native_motion_trace_json"], dtype=np.uint8).tobytes())
    frames = trace["frames"]
    if not frames or len(frames) != quality["frames"]:
        raise AssertionError("Missing native motor observer frames")
    urdf = Path(ASSETS_PATH) / "Robots/g1d/g1d_dex1.urdf"
    if hashlib.sha256(urdf.read_bytes()).hexdigest() != trace["robot_urdf_sha256"]:
        raise AssertionError("Native robot geometry changed")
    geometry = RobotGeometry(urdf)
    wrist_clearance = float(trace.get("planning_wrist_clearance_m", 0.003))
    if not np.isfinite(wrist_clearance) or not 0 < wrist_clearance <= 0.003:
        raise AssertionError("Invalid recorded wrist clearance")
    geometry.wrist_margin = wrist_clearance
    velocity_limit, acceleration_limit = recorded_motion_limits(trace)
    tracking_limit = float(trace.get("dynamic_tracking_tolerance_m", 0.002))
    if not np.isfinite(tracking_limit) or not 0 < tracking_limit <= 0.004:
        raise AssertionError("Invalid recorded dynamic TCP tolerance")
    world = trace["world"]["colliders"]
    room = RoomClearance(geometry, [c for c in world if c["label"] == "room"])
    names = trace["joint_names"]
    indices = {side: [names.index(side + "_" + n + "_joint") for n in ARM] for side in ("left", "right")}
    initial = trace["initial_joints"]
    previous = {side: np.array([initial[side + "_" + n + "_joint"] for n in ARM]) for side in indices}
    velocity = {side: np.zeros(7) for side in indices}
    native_velocity = {side: np.asarray(trace["initial_velocity"])[cols] for side, cols in indices.items()}
    chains = {
        side: Chain(urdf, "torso_link", side + "_dex1_base_link", [side + "_" + n + "_joint" for n in ARM])
        for side in indices
    }
    allowed = [
        (name, c["name"])
        for name, _, _, _ in geometry.colliders
        for c in world
        if c["label"] in trace["assignment"] and name.startswith(trace["assignment"][c["label"]] + "_dex1_finger_link_")
    ]
    previous_time = trace["initial_time"]
    peak_velocity, peak_acceleration = 0.0, 0.0
    for index, row in enumerate(frames):
        if row["control_step"] != trace["initial_control"] + index + 1:
            raise AssertionError("Noncontiguous native controls")
        dt = row["physics_time_s"] - previous_time
        if not np.isclose(dt, 1 / 30, atol=1e-6, rtol=0):
            raise AssertionError("Native clock does not match30Hz motor commands")
        previous_time = row["physics_time_s"]
        q = np.asarray(row["joint_positions"])
        qd = np.asarray(row["joint_velocities"])
        if q.shape != (len(names),) or qd.shape != q.shape or not np.isfinite(q).all() or not np.isfinite(qd).all():
            raise AssertionError("Invalid measured native joint state")
        obstacles = []
        for collider in world:
            points = np.asarray(collider["vertices"])
            label = collider["label"]
            if label != "room":
                old = np.asarray(trace["reference"]["objects"][label])
                new = np.asarray(row["poses"][label])
                r0 = Rotation.from_quat(old[[4, 5, 6, 3]])
                r1 = Rotation.from_quat(new[[4, 5, 6, 3]])
                points = r1.apply(r0.inv().apply(points - old[:3])) + new[:3]
            hull = geometry.hull(collider["name"], points)
            hull["label"] = label
            obstacles.append(hull)
        actual = dict(zip(names, q))
        if not room.check(measured_robot_meshes(geometry, row["native_link_poses"]))["passed"]:
            raise AssertionError("Native whole-robot room clearance failed")
        torso = np.asarray(row["native_link_poses"]["torso_link"])
        br = Rotation.from_quat(torso[[4, 5, 6, 3]])
        for side, cols in indices.items():
            target = np.asarray(row["motor_targets"][side + "_arm_joint_state"])
            command_velocity = (target - previous[side]) * 30
            acceleration = (command_velocity - velocity[side]) * 30
            actual_acceleration = (qd[cols] - native_velocity[side]) * 30
            if (
                not np.isfinite(target).all()
                or abs(command_velocity).max() > velocity_limit + 1e-5
                or abs(acceleration).max() > acceleration_limit + 1e-4
            ):
                raise AssertionError("Recorded motor velocity or acceleration failed")
            if abs(qd[cols]).max() > velocity_limit or abs(actual_acceleration).max() > acceleration_limit + 0.001:
                raise AssertionError("Native joint velocity or acceleration failed")
            previous[side], velocity[side], native_velocity[side] = target, command_velocity, qd[cols]
            peak_velocity = max(peak_velocity, float(abs(qd[cols]).max()))
            peak_acceleration = max(peak_acceleration, float(abs(actual_acceleration).max()))
            ok, why = geometry.clear(actual, row["base_pose"], side, obstacles, allowed)
            if not ok:
                raise AssertionError("Native full scene/self geometry failed: " + str(why))
            fk = chains[side].fk(target)
            expected = torso[:3] + br.apply(fk[:3, 3] + fk[:3, :3] @ [0.12, 0, 0])
            native = np.asarray(row["native_link_poses"][side + "_dex1_base_link"])
            rotation = Rotation.from_quat(native[[4, 5, 6, 3]])
            tcp = native[:3] + rotation.apply([0.12, 0, 0])
            if np.linalg.norm(tcp - expected) > tracking_limit or (
                br * Rotation.from_matrix(fk[:3, :3]) * rotation.inv()
            ).magnitude() > np.deg2rad(2):
                raise AssertionError("Native TCP tracking failed")
        if "motor_targets" in privileged:
            vector = np.concatenate(
                [
                    np.asarray(row["motor_targets"][k]).reshape(-1)
                    for k in (
                        "left_arm_joint_state",
                        "left_ee_joint_state",
                        "right_arm_joint_state",
                        "right_ee_joint_state",
                    )
                ]
            )
            np.testing.assert_allclose(vector, privileged["motor_targets"][index], rtol=0, atol=1e-7)
    return dict(
        frames=len(frames),
        velocity_limit_rad_s=velocity_limit,
        acceleration_limit_rad_s2=acceleration_limit,
        planning_wrist_clearance_m=wrist_clearance,
        dynamic_tracking_tolerance_m=tracking_limit,
        max_native_velocity_rad_s=peak_velocity,
        max_native_acceleration_rad_s2=peak_acceleration,
        independent_native_motion_passed=True,
    )
