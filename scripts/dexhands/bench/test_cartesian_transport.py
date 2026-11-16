"""Held-object waypoints bound orientation as well as translation."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.joint_segments import cartesian_references


def test_rotation_only_is_subdivided_and_reaches_exact_goal():
    start = np.array([0.2, -0.3, 1.0])
    initial = Rotation.identity()
    final = Rotation.from_euler("z", 90, degrees=True)
    rows = list(cartesian_references(start, initial, start, final))
    assert len(rows) >= 30
    previous = initial
    for point, rotation in rows:
        np.testing.assert_allclose(point, start)
        assert np.degrees((rotation * previous.inv()).magnitude()) <= 3.000001
        previous = rotation
    assert (rows[-1][1] * final.inv()).magnitude() < 1e-12


def test_mixed_motion_bounds_both_parts():
    start, end = np.array([0.0, 0.0, 0.0]), np.array([0.2, 0.1, 0.03])
    previous, orientation = start, Rotation.identity()
    final = Rotation.from_euler("xyz", [35, -20, 70], degrees=True)
    rows = list(cartesian_references(start, orientation, end, final))
    for point, rotation in rows:
        assert np.linalg.norm(point - previous) <= 0.01000001
        assert np.degrees((rotation * orientation.inv()).magnitude()) <= 3.000001
        previous, orientation = point, rotation
    np.testing.assert_allclose(previous, end)
    assert (orientation * final.inv()).magnitude() < 1e-12


@pytest.mark.parametrize("point", [[0, 0], [0, float("nan"), 0]])
def test_bad_endpoints_rejected(point):
    with pytest.raises(ValueError):
        list(cartesian_references([0, 0, 0], Rotation.identity(), point, Rotation.identity()))
