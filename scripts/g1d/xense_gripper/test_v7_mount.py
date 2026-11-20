import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.xense_gripper.build_v7_mount import GRIPPER_RPY, MOUNT_X_M, V7_PROXIMAL_FACE_M, V7_RPY, WRIST_FACE_M


def test_v7_proximal_cad_face_meets_original_wrist_face():
    assembly_origin = np.array([MOUNT_X_M - 0.008, 0, 0])
    seating_point = Rotation.from_euler("xyz", V7_RPY).apply([0, 0, V7_PROXIMAL_FACE_M]) + assembly_origin
    np.testing.assert_allclose(seating_point, [WRIST_FACE_M, 0, 0], atol=1e-12)
    assert abs(MOUNT_X_M - 0.075) < 1e-12


def test_v7_source_layout_matches_retained_aurora_cad_frames():
    # The source V7 renderer rotates the original gripper by 180 degrees around
    # X and translates it -86.5 mm along assembly Z. The URDF retains the
    # gripper's existing +78.5 mm CAD base normalization and jaw/contact frames.
    source_points = np.array([[42.5, 0, 67.776923397], [-42.5, 0, 67.776923397], [0, 0, -78.5]]) * 0.001
    assembly_points = Rotation.from_euler("x", np.pi).apply(source_points) - [0, 0, 0.0865]
    assembled = Rotation.from_euler("xyz", V7_RPY).apply(assembly_points) + [MOUNT_X_M - 0.008, 0, 0]
    retained = Rotation.from_euler("xyz", GRIPPER_RPY).apply(source_points + [0, 0, 0.0785])
    retained += [MOUNT_X_M, 0, 0]
    np.testing.assert_allclose(assembled, retained, atol=1e-12)


def test_v7_camera_side_points_up_in_the_canonical_tool_frame():
    direction = Rotation.from_euler("xyz", V7_RPY).apply([0, 1, 0])
    np.testing.assert_allclose(direction, [0, 0, 1], atol=1e-12)
