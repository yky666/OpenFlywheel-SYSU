"""Native motor expert and independent source-bound rack insertion audit."""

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
    return ["lift_joint_state"] if motion_profile().get("lift_assist_m", 0) else []


def audit(privileged, quality):
    expected = rack_binding()

    def bound_reconstruct(raw, profile):
        if raw["rack_asset"] != expected:
            raise AssertionError("Native rack geometry binding changed")
        return reconstruct(raw, profile)

    previous_lift = [None]

    def audit_hand_bounds(frame, geometry):
        from scripts.g1d.unscrew_runtime.tabletop_room_clearance import measured_robot_meshes

        meshes = measured_robot_meshes(geometry, frame["native_link_poses"])
        points = np.concatenate([mesh["vertices"] for mesh in meshes if mesh["name"].startswith("right_dex1_")])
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
        if command is not None:
            height = np.asarray(command, float)
            if height.shape != (1,) or not np.isfinite(height).all() or not 0 <= height[0] <= 0.42:
                raise AssertionError("Invalid recorded native column command")
            if abs(height[0] - measured.sum()) > 0.002:
                raise AssertionError("Native column tracking exceeds 2 mm")
            if previous_lift[0] is not None and abs(height[0] - previous_lift[0]) * 30 > 0.0765001:
                raise AssertionError("Recorded column command exceeds its native speed limit")
            previous_lift[0] = height[0]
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
