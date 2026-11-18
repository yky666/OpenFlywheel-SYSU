"""Triangle broad-phase pruning retains proper crossing and contact cases."""

import numpy as np
import pytest

from scripts.g1d.xense_gripper.cloth_runtime import triangle_audit

BASE = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)


@pytest.mark.parametrize(
    "other,expected",
    [
        ([[0.2, 0.2, -1], [0.2, 0.2, 1], [0.8, 0.2, 0]], [[0, 1]]),
        ([[0.1, 0.1, 0], [0.3, 0.1, 0], [0.1, 0.3, 0]], [[0, 1]]),
        ([[0.8, 0.8, 0], [1, 0.8, 0], [0.8, 1, 0]], []),
        ([[1, 0, 0], [2, 0, 0], [1, -1, 0]], [[0, 1]]),
        ((BASE + [0, 0, 0.01]).tolist(), []),
    ],
)
def test_non_neighbor_crossing_coplanar_contact_and_separation(other, expected):
    points = np.concatenate([BASE, np.asarray(other)])
    faces = np.arange(6).reshape(2, 3)
    expected = np.asarray(expected, dtype=np.int64).reshape(-1, 2)
    np.testing.assert_array_equal(triangle_audit.intersecting_pairs(points, faces), expected)
    from scipy.spatial.transform import Rotation

    rotation = Rotation.from_euler("xyz", [0.3, -0.5, 0.7]).as_matrix()
    transformed = points @ rotation.T + [3, -5, 7]
    np.testing.assert_array_equal(triangle_audit.intersecting_pairs(transformed, faces[:, ::-1]), expected)


def test_shared_vertex_topological_neighbors_are_excluded():
    points = np.concatenate([BASE, [[0.2, 0.2, -1], [0.2, 0.2, 1]]])
    assert len(triangle_audit.intersecting_pairs(points, np.array([[0, 1, 2], [2, 3, 4]]))) == 0


def test_large_candidate_set_uses_the_reference_without_truncation(monkeypatch):
    points = np.concatenate([BASE, BASE + [0.1, 0.1, 0]])
    faces = np.arange(6).reshape(2, 3)
    calls = []
    monkeypatch.setattr(triangle_audit, "MAX_CANDIDATE_PAIRS", 0)
    monkeypatch.setattr(triangle_audit, "_reference_pairs", lambda p, f: calls.append((p, f)) or np.array([[0, 1]]))
    np.testing.assert_array_equal(triangle_audit.intersecting_pairs(points, faces), [[0, 1]])
    assert len(calls) == 1
    np.testing.assert_array_equal(calls[0][0], points)
    np.testing.assert_array_equal(calls[0][1], faces)


def test_degenerate_triangles_use_the_reference(monkeypatch):
    points = np.concatenate([BASE, [[0, 0, 0], [0.5, 0.5, 0], [1, 1, 0]]])
    faces = np.arange(6).reshape(2, 3)
    monkeypatch.setattr(triangle_audit, "_reference_pairs", lambda p, f: np.array([[0, 1]]))
    np.testing.assert_array_equal(triangle_audit.intersecting_pairs(points, faces), [[0, 1]])


def test_empty_faces_have_no_intersections():
    assert triangle_audit.intersecting_pairs(BASE, np.empty((0, 3), dtype=np.int64)).shape == (0, 2)


@pytest.mark.parametrize("points,faces", [(BASE * np.nan, [[0, 1, 2]]), (BASE, [[0, 1, 3]]), (BASE, [[0.0, 1, 2]])])
def test_invalid_recorded_geometry_is_reported(points, faces):
    with pytest.raises(ValueError):
        triangle_audit.intersecting_pairs(points, faces)
