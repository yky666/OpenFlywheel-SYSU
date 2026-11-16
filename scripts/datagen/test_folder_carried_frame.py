"""Carried support must start at measured world geometry despite native tracking lag."""

from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.g1d.folder_runtime.controller import DesktopFolder


@pytest.mark.parametrize("yaw", [0, 37])
def test_support_world_hull_does_not_shift_to_native_hand_frame(yaw):
    rotation = Rotation.from_euler("z", yaw, degrees=True)
    anchor = np.eye(4)
    anchor[:3, :3] = rotation.as_matrix()
    anchor[:3, 3] = [0.1, -0.6, 0.7]
    vertices = np.array([[x, y, z] for x in [0, 0.2] for y in [-0.5, -0.3] for z in [0.68, 0.696]])
    folder = dict(name="folder/hull", label="folder", vertices=vertices, lo=vertices.min(0), hi=vertices.max(0))
    support = dict(name="room/table", label="room", hi=np.array([1, 1, 0.68]))
    controller = DesktopFolder.__new__(DesktopFolder)
    controller.arm = SimpleNamespace(
        robot=SimpleNamespace(ee_link_name="right_dex1_base_link"),
        pose=lambda: (np.array([0.112, -0.6, 0.7]), rotation),
    )
    controller.g = SimpleNamespace(
        poses=lambda *_: {"right_dex1_base_link": anchor}, overlap=lambda *_: True, margin=0.003
    )
    controller.obstacles = lambda: [folder, support]
    controller.joints, controller.base = lambda: {}, lambda: []
    controller.t = SimpleNamespace(table=0.68)
    body = controller.carried(support=True)[0]
    reconstructed = rotation.apply(body["vertices_local"]) + anchor[:3, 3]
    np.testing.assert_allclose(reconstructed, vertices, rtol=0, atol=1e-12)
    assert body["support_contacts"]["room/table"]["initial_bottom_z"] == pytest.approx(vertices[:, 2].min())


def test_grasp_anchor_does_not_confuse_object_center_arc_with_slip():
    from scipy.spatial.transform import Rotation

    from scripts.g1d.folder_runtime.motion import grasp_anchor_error

    hand = np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0])
    turn = Rotation.from_euler("x", 6, degrees=True)
    anchor_object = np.array([0.0, -0.155, 0.0])
    reference = (np.zeros(3), Rotation.identity(), anchor_object)
    # The folder pivots about the same grasp material point.
    centre = -turn.apply(anchor_object)
    current = np.r_[centre, turn.as_quat()[[3, 0, 1, 2]]]
    drift, angle = grasp_anchor_error(reference, hand, current)
    assert drift < 1e-12
    assert angle < np.deg2rad(10)
    assert np.linalg.norm(centre - np.array([0.0, 0.155, 0.0])) > 0.015
    translated = current.copy()
    translated[0] += 0.016
    assert grasp_anchor_error(reference, hand, translated)[0] > 0.015
