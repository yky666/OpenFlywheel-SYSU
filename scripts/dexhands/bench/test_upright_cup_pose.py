"""Cup-axis correction preserves the material grasp rather than moving an object state."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.grasp_gate import GraspFailure
from scripts.dexhands.bench.wuji22_pinch_pour import upright_cup_pose


def test_axis_correction_preserves_relative_material_pose():
    centre = np.array([0.1, -0.3, 0.85])
    cup = Rotation.from_euler("xyz", [12, -9, 37], degrees=True)
    hand = Rotation.from_euler("xyz", [-45, 80, 20], degrees=True)
    tcp = centre + cup.apply([0.02, 0.03, 0.01])
    point, rotation, tilt = upright_cup_pose(centre, cup, tcp, hand)
    turn = rotation * hand.inv()
    corrected = turn * cup
    np.testing.assert_allclose(corrected.apply([0, 0, 1]), [0, 0, 1], atol=1e-12)
    np.testing.assert_allclose(corrected.inv().apply(point - centre), cup.inv().apply(tcp - centre), atol=1e-12)
    assert (corrected.inv() * rotation * (cup.inv() * hand).inv()).magnitude() < 1e-12
    assert 12 < tilt < 20


def test_excessive_tilt_is_rejected_instead_of_relaxing_lift_gate():
    with pytest.raises(GraspFailure):
        upright_cup_pose(np.zeros(3), Rotation.from_euler("x", 40, degrees=True), np.zeros(3), Rotation.identity())
