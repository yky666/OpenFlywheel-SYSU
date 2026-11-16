"""Original-pitch wrist proposals preserve their material contact radius."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.wuji22_screw import screw_orbit


def test_quarter_turn_preserves_radial_offset_and_native_pitch():
    point, centre = np.array([0.1, 0.0, 1.0]), np.array([0.0, 0.0, 1.0])
    result, orientation = screw_orbit(point, Rotation.identity(), centre, [0, 0, 1], 90, 0.0027)
    np.testing.assert_allclose(result, [0.0, 0.1, 1.000675], atol=1e-12)
    np.testing.assert_allclose(orientation.apply([1, 0, 0]), [0, 1, 0], atol=1e-12)


def test_two_turns_have_original_5_4_mm_rise():
    point, centre, orientation = np.array([0.1, 0.0, 1.0]), np.array([0.0, 0.0, 1.0]), Rotation.identity()
    for _ in range(8):
        point, orientation = screw_orbit(point, orientation, centre, [0, 0, 1], 90, 0.0027)
        centre = centre + [0, 0, 0.0027 / 4]
    np.testing.assert_allclose(point, [0.1, 0.0, 1.0054], atol=1e-12)
    assert orientation.magnitude() < 1e-12


@pytest.mark.parametrize(
    "axis,angle,pitch",
    [([0, 0, 0], 30, 0.0027), ([0, 0, 1], 91, 0.0027), ([0, 0, 1], 30, 0.004), ([0, 0, float("nan")], 30, 0.0027)],
)
def test_invalid_or_modified_mechanism_proposal_rejected(axis, angle, pitch):
    with pytest.raises(ValueError):
        screw_orbit([0.1, 0, 1], Rotation.identity(), [0, 0, 1], axis, angle, pitch)
