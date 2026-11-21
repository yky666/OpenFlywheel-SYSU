"""Unsigned closest-surface distance and outward normal for points outside a convex hull."""

import torch


def convex_surface_distance(points, triangles, facet_normals):
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    ab, ac = b - a, c - a
    pa = points[:, None, :] - a[None, :, :]
    normal = torch.linalg.cross(ab, ac, dim=-1)
    normal = normal / torch.linalg.vector_norm(normal, dim=-1).clamp_min(1e-20)[:, None]
    perpendicular = (pa * normal[None]).sum(-1)
    projected = points[:, None, :] - perpendicular[:, :, None] * normal[None]
    d00, d01, d11 = (ab * ab).sum(-1), (ab * ac).sum(-1), (ac * ac).sum(-1)
    d20, d21 = (pa * ab[None]).sum(-1), (pa * ac[None]).sum(-1)
    determinant = (d00 * d11 - d01 * d01).clamp_min(1e-30)
    u = (d11[None] * d20 - d01[None] * d21) / determinant[None]
    v = (d00[None] * d21 - d01[None] * d20) / determinant[None]
    inside = (u >= 0) & (v >= 0) & (u + v <= 1)
    best_distance = torch.where(inside, perpendicular.square(), torch.full_like(perpendicular, float("inf")))
    closest = projected
    for start, edge in [(a, ab), (b, c - b), (c, a - c)]:
        displacement = points[:, None, :] - start[None]
        t = ((displacement * edge[None]).sum(-1) / (edge * edge).sum(-1).clamp_min(1e-30)[None]).clamp(0, 1)
        q = start[None] + t[:, :, None] * edge[None]
        squared = (points[:, None, :] - q).square().sum(-1)
        better = squared < best_distance
        closest = torch.where(better[:, :, None], q, closest)
        best_distance = torch.minimum(best_distance, squared)
    squared, index = best_distance.min(dim=1)
    q = closest[torch.arange(len(points), device=points.device), index]
    distance = squared.clamp_min(0).sqrt()
    outward = (points - q) / distance.clamp_min(1e-12)[:, None]
    outward = torch.where((distance > 1e-8)[:, None], outward, facet_normals[index])
    return distance, outward
