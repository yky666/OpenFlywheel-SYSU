"""Verified deforming-particle inputs and material frames for tactile observations."""

import hashlib
from pathlib import Path

import numpy as np


def write_particles(recording, label, frame_id, positions):
    if Path(label).name != label or label in (".", ".."):
        raise ValueError("Invalid particle actor label")
    points = np.asarray(positions, dtype=np.float32)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("Invalid native particle positions")
    relative = Path("particles") / label / f"{frame_id:05d}.npz"
    path = Path(recording) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".pending")
    with temporary.open("wb") as stream:
        np.savez_compressed(stream, positions_world_m=points)
    temporary.replace(path)
    return dict(
        particle_centres_file=relative.as_posix(), particle_centres_sha256=hashlib.sha256(path.read_bytes()).hexdigest()
    )


def load_particles(recording, state):
    root = Path(recording).resolve()
    path = (root / state["particle_centres_file"]).resolve()
    if (
        not path.is_relative_to(root)
        or hashlib.sha256(path.read_bytes()).hexdigest() != state["particle_centres_sha256"]
    ):
        raise ValueError("Particle data path or checksum does not match its recorded frame")
    with np.load(path, allow_pickle=False) as data:
        positions = data["positions_world_m"].copy()
    if positions.ndim != 2 or positions.shape[1] != 3 or not np.isfinite(positions).all():
        raise ValueError("Invalid recorded cloth state")
    return positions


def material_frame(positions, triangles, contact_point, triangle_index=None):
    positions, triangles = np.asarray(positions), np.asarray(triangles, dtype=np.int64)
    if triangle_index is None:
        vertex = int(np.argmin(np.sum((positions - contact_point) ** 2, axis=1)))
        matches = np.flatnonzero((triangles == vertex).any(axis=1))
        if not len(matches):
            raise ValueError("The contacted cloth particle has no material triangle")
        triangle_index = int(matches[0])
    points = positions[triangles[triangle_index]]
    tangent = points[1] - points[0]
    normal = np.cross(tangent, points[2] - points[0])
    if min(np.linalg.norm(tangent), np.linalg.norm(normal)) < 1e-12:
        raise ValueError("The contacted material triangle is degenerate")
    tangent /= np.linalg.norm(tangent)
    normal /= np.linalg.norm(normal)
    transform = np.eye(4)
    transform[:3, :3] = np.column_stack([tangent, np.cross(normal, tangent), normal])
    transform[:3, 3] = points.mean(axis=0)
    return transform, triangle_index
