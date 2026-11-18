"""Native motor expert and independent source-bound rack insertion audit."""

import json

import numpy as np

from scripts.datagen.plugins.g1d_folder_return import audit as audit_folder
from scripts.g1d.rack_native import (
    PROFILE,
    TASK,
    Episode as Episode,
    ReplayEpisode as ReplayEpisode,
    motion_profile,
    rack_binding,
    reconstruct,
)

ACCEPTANCE = "native_blue_three_slot_rack_v1"
STEP_LIM = 3000
HOLD = 1
TAIL = 0


def extra_state_keys(env):
    profile = motion_profile()
    keys = ["lift_joint_state"] if profile.get("lift_assist_m", 0) else []
    if profile.get("entry_waist_joint_state") is not None:
        keys.append("waist_joint_state")
    return keys


def audit(privileged, quality):
    expected = rack_binding()

    def bound_reconstruct(raw, profile):
        if raw["rack_asset"] != expected:
            raise AssertionError("Native rack geometry binding changed")
        return reconstruct(raw, profile)

    from scripts.g1d.folder_runtime.shape import load_profile

    expected_profile = load_profile(PROFILE)
    previous_lift = [None]
    previous_seating_xy = [None]
    seating_arm = [None]
    previous_waist = [None]
    previous_waist_velocity = [np.zeros(2)]
    trace = json.loads(np.asarray(privileged["native_trace_json"], dtype=np.uint8).tobytes())
    support_phases = ("rack_supported_seat", "rack_supported_release_dwell")
    support_controls = [frame["step"] for frame in trace["frames"] if frame["phase"] in support_phases]
    if quality.get("rack_motion_profile", {}).get("supported_slot_release", False):
        if not support_controls or quality.get("supported_release_controls") != support_controls:
            raise AssertionError("Controlled seating intervals differ from the native trace")
    elif support_controls:
        raise AssertionError("Unregistered controlled seating phase")
    waist_names = ("torso_Joint", "Yaw_Joint")
    native_limits = trace["reset"]["native_limits"]

    def audit_hand_bounds(frame, geometry):
        from scripts.g1d.unscrew_runtime.tabletop_room_clearance import measured_robot_meshes

        meshes = measured_robot_meshes(geometry, frame["native_link_poses"])
        raw = frame["metrics"]["raw"]
        links = raw.get("hand_link_poses_world_wxyz")
        if links is None:
            selected = [mesh for mesh in meshes if mesh["name"].startswith("right_dex1_")]
        else:
            selected = [mesh for mesh in meshes if mesh["name"] in links]
        points = np.concatenate([mesh["vertices"] for mesh in selected])
        expected_bounds = np.array([points.min(0), points.max(0)])
        raw = frame["metrics"]["raw"]
        names = frame["all_joint_names"]
        positions = np.asarray(frame["all_joint_positions"], float)
        measured = positions[[names.index("LZ_mt_Joint"), names.index("LZ_it_Joint")]]
        if not np.allclose(measured.sum(), raw["lift_position_m"], rtol=0, atol=1e-7):
            raise AssertionError("Column readback differs from native joint state")
        if np.any(measured < -1e-4) or np.any(measured > 0.2101) or abs(raw["lift_velocity_m_s"]) > 0.0766:
            raise AssertionError("Column exceeds the source-native position or velocity limits")
        command = frame["command_joint_positions"].get("lift_joint_state")
        if frame["phase"] in support_phases:
            diagnostics = bound_reconstruct(raw, expected_profile)["diagnostics"]
            if (
                not diagnostics["inside_slot"]
                or diagnostics["folder_upright_deg"] > 5
                or diagnostics["rack_tilt_deg"] > 5
                or diagnostics["bottom_error_m"] < -0.0005
            ):
                raise AssertionError("Controlled seating left the bounded middle-slot support region")
            point = np.asarray(raw["folder_pose"][:2])
            if previous_seating_xy[0] is None:
                previous_seating_xy[0] = point.copy()
                seating_arm[0] = np.asarray(frame["command_joint_positions"]["right_arm_joint_state"])
            if np.linalg.norm(point - previous_seating_xy[0]) > 0.002:
                raise AssertionError("Controlled seating lateral step exceeds2mm")
            previous_seating_xy[0] = point.copy()
            if not np.allclose(
                frame["command_joint_positions"]["right_arm_joint_state"],
                seating_arm[0],
                rtol=0,
                atol=1e-7,
            ):
                raise AssertionError("Controlled seating changed the active-arm target")
            if command is None or previous_lift[0] is None or abs(command[0] - previous_lift[0]) > 0.0002:
                raise AssertionError("Controlled seating column command exceeds200um per control")
        if command is not None:
            height = np.asarray(command, float)
            if height.shape != (1,) or not np.isfinite(height).all() or not 0 <= height[0] <= 0.42:
                raise AssertionError("Invalid recorded native column command")
            if abs(height[0] - measured.sum()) > 0.002:
                raise AssertionError("Native column tracking exceeds 2 mm")
            if previous_lift[0] is not None and abs(height[0] - previous_lift[0]) * 30 > 0.0765001:
                raise AssertionError("Recorded column command exceeds its native speed limit")
            previous_lift[0] = height[0]
        waist_command = frame["command_joint_positions"].get("waist_joint_state")
        if waist_command is not None:
            waist_command = np.asarray(waist_command, float)
            waist_indices = [names.index(name) for name in ("torso_Joint", "Yaw_Joint")]
            measured_waist = positions[waist_indices]
            waist_velocity = np.asarray(raw["waist_velocity_rad_s"], float)
            if waist_command.shape != (2,) or not np.isfinite(waist_command).all():
                raise AssertionError("Invalid recorded waist command")
            if not np.allclose(measured_waist, raw["waist_position_rad"], rtol=0, atol=1e-7):
                raise AssertionError("Waist readback differs from native joint state")
            waist_limits = np.asarray([native_limits[name] for name in waist_names])
            if np.any(waist_command < waist_limits[:, 0] + 0.025) or np.any(waist_command > waist_limits[:, 1] - 0.025):
                raise AssertionError("Recorded waist command exceeds source joint margins")
            if np.max(abs(waist_command - measured_waist)) > 0.002:
                raise AssertionError("Native waist tracking exceeds 2 mrad")
            if abs(waist_velocity).max() > 1.2 or abs((waist_velocity - previous_waist_velocity[0]) * 30).max() > 4.001:
                raise AssertionError("Native waist rate exceeds source limits")
            if previous_waist[0] is not None and abs(waist_command - previous_waist[0]).max() * 30 > 0.45001:
                raise AssertionError("Recorded waist staging exceeds bounded command speed")
            previous_waist[0], previous_waist_velocity[0] = waist_command, waist_velocity
        recorded = np.asarray(raw.get("hand_bounds_world", raw.get("hand_collision_vertices_world")))
        if not np.allclose([recorded.min(0), recorded.max(0)], expected_bounds, rtol=0, atol=1e-6):
            raise AssertionError("Hand clearance bounds differ from native poses and source collision geometry")

    return audit_folder(
        privileged,
        quality,
        task=TASK,
        reconstruct_frame=bound_reconstruct,
        profile_id=PROFILE,
        frame_audit=audit_hand_bounds,
    )
