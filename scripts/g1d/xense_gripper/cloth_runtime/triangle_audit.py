"""Recorded cloth self-intersections with conservative spatial candidate pruning."""

import numpy as np
from scipy.spatial import cKDTree

# This bounds temporary candidate storage. Large or degenerate meshes use the
# installed reference implementation with the same intersection semantics.
MAX_CANDIDATE_PAIRS = 8_000_000
ROUND_OFF_M = 1e-12


def _reference_pairs(points, faces):
    import open3d as o3d

    mesh = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(points), o3d.utility.Vector3iVector(faces))
    pairs = np.asarray(mesh.get_self_intersecting_triangles()).copy()
    if len(pairs):
        shared = (faces[pairs[:, 0], :, None] == faces[pairs[:, 1], None, :]).any(axis=(1, 2))
        pairs = pairs[~shared]
    return pairs[np.lexsort((pairs[:, 1], pairs[:, 0]))]


def intersecting_pairs(points, faces):
    """Find intersecting non-neighbor triangles, including coplanar contact.

    Bounding spheres and AABBs only remove impossible pairs. The narrow phase
    uses triangle face normals, edge cross products and in-plane edge normals.
    Shared-vertex neighbors are excluded explicitly. This audits the recorded
    surfaces and does not measure finite-thickness or physics-substep contact.
    """
    points = np.asarray(points, dtype=np.float64)
    faces = np.asarray(faces)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("Cloth points must be a finite N by3 array")
    if faces.ndim != 2 or faces.shape[1] != 3 or not np.issubdtype(faces.dtype, np.integer):
        raise ValueError("Cloth faces must be integer triangle indices")
    if not len(faces):
        return np.empty((0, 2), dtype=np.int64)
    if np.any(faces < 0) or np.any(faces >= len(points)):
        raise ValueError("Cloth triangle indices are outside the recorded points")
    vertices = points[faces]
    normals = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
    if np.any(np.linalg.norm(normals, axis=1) == 0):
        return _reference_pairs(points, faces)
    lower, upper = vertices.min(axis=1), vertices.max(axis=1)
    centers = (lower + upper) * 0.5
    radius = float((np.linalg.norm(upper - lower, axis=1) * 0.5).max())
    tree = cKDTree(centers)
    search_radius = 2 * radius + 2 * ROUND_OFF_M
    # count_neighbors includes each pair twice and each triangle itself once.
    count = (int(tree.count_neighbors(tree, search_radius)) - len(faces)) // 2
    if count > MAX_CANDIDATE_PAIRS:
        return _reference_pairs(points, faces)
    pairs = tree.query_pairs(search_radius, output_type="ndarray")
    first, second = pairs.T
    overlap = np.all(lower[first] <= upper[second] + ROUND_OFF_M, axis=1)
    overlap &= np.all(lower[second] <= upper[first] + ROUND_OFF_M, axis=1)
    pairs = pairs[overlap]
    if not len(pairs):
        return pairs
    shared = (faces[pairs[:, 0], :, None] == faces[pairs[:, 1], None, :]).any(axis=(1, 2))
    pairs = pairs[~shared]
    if not len(pairs):
        return pairs
    first, second = pairs.T
    a, b = vertices[first], vertices[second]
    origin = a[:, 0].copy()
    a, b = a - origin[:, None, :], b - origin[:, None, :]
    edges_a, edges_b = np.roll(a, -1, axis=1) - a, np.roll(b, -1, axis=1) - b
    normal_a = np.cross(edges_a[:, 0], edges_a[:, 1])
    normal_b = np.cross(edges_b[:, 0], edges_b[:, 1])
    axes = np.concatenate(
        [
            normal_a[:, None, :],
            normal_b[:, None, :],
            np.cross(edges_a[:, :, None, :], edges_b[:, None, :, :]).reshape(-1, 9, 3),
            np.cross(normal_a[:, None, :], edges_a),
            np.cross(normal_b[:, None, :], edges_b),
        ],
        axis=1,
    )
    lengths = np.linalg.norm(axes, axis=2)
    axes = np.divide(axes, lengths[:, :, None], out=np.zeros_like(axes), where=lengths[:, :, None] > 0)
    projection_a = np.einsum("nvi,nai->nav", a, axes)
    projection_b = np.einsum("nvi,nai->nav", b, axes)
    separate = projection_a.max(axis=2) < projection_b.min(axis=2) - ROUND_OFF_M
    separate |= projection_b.max(axis=2) < projection_a.min(axis=2) - ROUND_OFF_M
    pairs = pairs[~separate.any(axis=1)]
    return pairs[np.lexsort((pairs[:, 1], pairs[:, 0]))]
