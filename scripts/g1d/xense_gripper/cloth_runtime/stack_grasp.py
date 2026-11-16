"""Select a locally aligned pair of observed cloth surfaces for a two-layer grasp."""

import numpy as np
from scipy.spatial import cKDTree


def choose_stack_patch(
    rest,
    points,
    faces,
    desired_xy,
    min_y=-np.inf,
    max_y=np.inf,
    rest_x_target=None,
    max_rest_x_error=0.008,
    min_normal_z=0.8,
    min_layer_rest_y=0.001,
):
    triangles = points[faces]
    face_normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    normals = np.zeros_like(points)
    for column in range(3):
        np.add.at(normals, faces[:, column], face_normals)
    normals /= np.maximum(1e-10, np.linalg.norm(normals, axis=1, keepdims=True))
    negative = np.flatnonzero(rest[:, 1] < -0.001)
    positive = np.flatnonzero(rest[:, 1] > 0.001)
    distance, nearest = cKDTree(points[positive, :2]).query(points[negative, :2])
    paired = positive[nearest]
    xy = 0.5 * (points[negative, :2] + points[paired, :2])
    delta = xy - np.asarray(desired_xy)
    gap = np.abs(points[negative, 2] - points[paired, 2])
    opposed = np.einsum("ij,ij->i", normals[negative], normals[paired]) < -0.8
    independent = rest[paired, 1] - rest[negative, 1] > 0.008
    valid = (
        (rest[negative, 1] < -min_layer_rest_y)
        & (rest[paired, 1] > min_layer_rest_y)
        & independent
        & (distance < 0.0015)
        & (gap > 0.001)
        & (gap < 0.0045)
    )
    valid &= (np.abs(normals[negative, 2]) > min_normal_z) & (np.abs(normals[paired, 2]) > min_normal_z) & opposed
    if rest_x_target is not None:
        valid &= np.abs(rest[negative, 0] - rest_x_target) < max_rest_x_error
        valid &= np.abs(rest[paired, 0] - rest_x_target) < max_rest_x_error
    valid &= (np.abs(delta[:, 0]) < 0.015) & (np.abs(delta[:, 1]) < 0.025)
    valid &= (xy[:, 1] >= min_y) & (xy[:, 1] <= max_y)
    candidates = np.flatnonzero(valid)
    if not len(candidates):
        raise RuntimeError("No locally aligned, opposed two-layer grasp patch in the allowed search region")
    score = np.linalg.norm(delta[candidates] * [1.5, 1.0], axis=1)
    score += 0.002 * (2 - np.abs(normals[negative[candidates], 2]) - np.abs(normals[paired[candidates], 2]))
    selected = candidates[np.argmin(score)]
    ids = [int(negative[selected]), int(paired[selected])]
    point = np.r_[xy[selected], np.mean(points[ids, 2])]
    report = dict(
        selected_ids=ids,
        rest_points=rest[ids].tolist(),
        observed_points=points[ids].tolist(),
        observed_normals=normals[ids].tolist(),
        xy_pair_distance_m=float(distance[selected]),
        layer_gap_m=float(gap[selected]),
        valid_candidates=int(len(candidates)),
        desired_xy=np.asarray(desired_xy).tolist(),
        target_point=point.tolist(),
    )
    return point, report
