"""Cloth tactile inputs retain frame integrity and a tracked material basis."""

import numpy as np
import pytest

from scripts.g1d.xense_gripper.particle_recording import load_particles, material_frame, write_particles


def test_particle_roundtrip_checksum_and_containment(tmp_path):
    positions = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
    state = write_particles(tmp_path, "towel", 0, positions)
    np.testing.assert_array_equal(load_particles(tmp_path, state), positions)
    with pytest.raises(ValueError, match="path or checksum"):
        load_particles(tmp_path, dict(state, particle_centres_file="../outside.npz"))
    (tmp_path / state["particle_centres_file"]).write_bytes(b"changed frame")
    with pytest.raises(ValueError, match="path or checksum"):
        load_particles(tmp_path, state)
    with pytest.raises(ValueError, match="Invalid native"):
        write_particles(tmp_path, "towel", 1, [[np.nan, 0, 0]])


def test_material_frame_follows_same_triangle_after_cloth_rotation():
    positions = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
    triangles = np.array([[0, 1, 2]])
    initial, index = material_frame(positions, triangles, np.zeros(3))
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], dtype=float)
    moved = positions @ rotation.T + [2, 3, 4]
    actual, selected = material_frame(moved, triangles, moved[0], index)
    assert selected == index
    np.testing.assert_allclose(actual[:3, :3], rotation @ initial[:3, :3])
    np.testing.assert_allclose(actual[:3, 3], moved.mean(axis=0))
