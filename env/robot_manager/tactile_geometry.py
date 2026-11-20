"""Orthographic observations of recorded simulation collision geometry.

This observes sphere/box poses or native particle positions and collision radii.
It does not apply forces. +Z points from the gel into the gap.
The G1-WS effective FEM area is cropped from the CAD pad, without rescaling CAD.
"""

import numpy as np

GRID_WIDTH = 100
GRID_HEIGHT = 175
ACTIVE_WIDTH_M = 0.0173
ACTIVE_HEIGHT_M = 0.02914
FEM_CENTRE_Y_M = 0.01557


def rotation_wxyz(q):
    q = np.asarray(q, dtype=float)
    norm = np.linalg.norm(q)
    if not np.isfinite(q).all() or abs(norm - 1.0) > 0.01:
        raise ValueError("Invalid quaternion")
    w, x, y, z = q / norm
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def object_matrix(pose_wxyz):
    t = np.eye(4)
    t[:3, :3], t[:3, 3] = rotation_wxyz(pose_wxyz[3:]), pose_wxyz[:3]
    return t


def mesh_surface_distance(vertices, triangles, xx, yy):
    """Intersect the pad's orthographic rays with supplied collision triangles."""
    points = np.asarray(vertices, dtype=float)
    faces = np.asarray(triangles)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("Invalid collision mesh vertices")
    if faces.ndim != 2 or faces.shape[1] != 3 or not np.issubdtype(faces.dtype, np.integer):
        raise ValueError("Invalid collision mesh triangle indices")
    if faces.size and (faces.min() < 0 or faces.max() >= len(points)):
        raise ValueError("Collision mesh triangle index out of bounds")
    triangles = points[faces]
    lower, upper = triangles.min(axis=1), triangles.max(axis=1)
    visible = (
        (lower[:, 0] <= xx.max())
        & (upper[:, 0] >= xx.min())
        & (lower[:, 1] <= yy.max())
        & (upper[:, 1] >= yy.min())
        & (lower[:, 2] <= 0.005)
        & (upper[:, 2] >= -0.004)
    )
    nearest = np.full(xx.shape, np.inf)
    for a, b, c in triangles[visible]:
        denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(denominator) < 1e-18:
            continue
        start_x, end_x = np.searchsorted(xx[0], [min(a[0], b[0], c[0]), max(a[0], b[0], c[0])], side="left")
        start_y, end_y = np.searchsorted(yy[:, 0], [min(a[1], b[1], c[1]), max(a[1], b[1], c[1])], side="left")
        region = np.s_[start_y : min(end_y + 1, len(yy)), start_x : min(end_x + 1, xx.shape[1])]
        x, y = xx[region], yy[region]
        u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / denominator
        v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / denominator
        distance = u * a[2] + v * b[2] + (1 - u - v) * c[2] + 0.004
        hit = (u >= -1e-10) & (v >= -1e-10) & (u + v <= 1 + 1e-10) & (distance >= 0) & (distance <= 0.009)
        nearest[region] = np.minimum(nearest[region], np.where(hit, distance, np.inf))
    return nearest


def depth_from_scene(pad_world, objects, geometry, *, include_clearance=False):
    """Return (H,W) float32 mm; zero=no intrusion, negative=inside gel.

    Pixel centres span the effective FEM area. Row zero is negative local Y;
    this computational convention is not a claim of measured optical alignment.
    Rays start 4 mm behind the CAD contact plane and travel along +Z to 5 mm.
    """
    pad = np.asarray(pad_world, dtype=float)
    if pad.shape != (4, 4) or not np.isfinite(pad).all():
        raise ValueError("Invalid pad matrix")
    x = (np.arange(GRID_WIDTH) + 0.5) / GRID_WIDTH * ACTIVE_WIDTH_M - ACTIVE_WIDTH_M / 2
    y = (np.arange(GRID_HEIGHT) + 0.5) / GRID_HEIGHT * ACTIVE_HEIGHT_M - ACTIVE_HEIGHT_M / 2
    yy, xx = np.meshgrid(y, x, indexing="ij")
    origins = np.stack([xx, yy, np.full_like(xx, -0.004)], -1).reshape(-1, 3)
    world_origins = origins @ pad[:3, :3].T + pad[:3, 3]
    world_dir = pad[:3, 2]
    nearest = np.full(len(origins), np.inf)
    for name, state in objects.items():
        geo = geometry[name]
        if geo["kind"] == "particle_cloud":
            # Use the recorded solver particles and explicitly supplied collision
            # radius. A render mesh or an estimated fabric thickness is insufficient.
            centres = np.asarray(state["particle_centres_world_m"], dtype=float)
            radius = float(geo["collision_radius_m"])
            if centres.ndim != 2 or centres.shape[1] != 3 or not np.isfinite(centres).all():
                raise ValueError("Invalid recorded particle positions")
            if not np.isfinite(radius) or radius <= 0:
                raise ValueError("Invalid solver particle collision radius")
            local = (centres - pad[:3, 3]) @ pad[:3, :3]
            visible = (
                (np.abs(local[:, 0]) <= ACTIVE_WIDTH_M / 2 + radius)
                & (np.abs(local[:, 1]) <= ACTIVE_HEIGHT_M / 2 + radius)
                & (local[:, 2] + radius >= -0.004)
                & (local[:, 2] - radius <= 0.005)
            )
            for centre in local[visible]:
                radial_squared = np.sum((origins[:, :2] - centre[:2]) ** 2, axis=1)
                discriminant = radius**2 - radial_squared
                half_chord = np.sqrt(np.maximum(discriminant, 0))
                entry = centre[2] + 0.004 - half_chord
                inside = (discriminant >= 0) & (entry < 0) & (entry + 2 * half_chord >= 0)
                if np.any(inside):
                    raise ValueError("Particle penetrates behind tactile ray origin")
                valid = (discriminant >= 0) & (entry >= 0) & (entry <= 0.009)
                nearest = np.minimum(nearest, np.where(valid, entry, np.inf))
            continue
        t = object_matrix(state["pose_wxyz"])
        if geo["kind"] == "triangle_mesh":
            vertices = np.asarray(geo["vertices_local_m"], dtype=float)
            world = vertices @ t[:3, :3].T + t[:3, 3]
            local = (world - pad[:3, 3]) @ pad[:3, :3]
            hits = mesh_surface_distance(local, geo["triangles"], xx, yy)
            nearest = np.minimum(nearest, hits.reshape(-1))
            continue
        o = (world_origins - t[:3, 3]) @ t[:3, :3]
        d = world_dir @ t[:3, :3]
        if geo["kind"] == "sphere":
            b = o @ d
            c = np.sum(o * o, axis=1) - geo["radius_m"] ** 2
            disc = b * b - c
            hit = -b - np.sqrt(np.maximum(disc, 0))
            valid = (disc >= 0) & (hit >= 0)
        elif geo["kind"] == "box":
            half = np.asarray(geo["size_m"]) / 2
            entry = np.full_like(o, -np.inf)
            leave = np.full_like(o, np.inf)
            valid = np.ones(len(o), dtype=bool)
            for axis in range(3):
                if abs(d[axis]) < 1e-12:
                    valid &= np.abs(o[:, axis]) <= half[axis]
                else:
                    a = (-half[axis] - o[:, axis]) / d[axis]
                    b = (half[axis] - o[:, axis]) / d[axis]
                    entry[:, axis], leave[:, axis] = np.minimum(a, b), np.maximum(a, b)
            hit = entry.max(axis=1)
            valid &= (leave.min(axis=1) >= hit) & (hit >= 0)
        else:
            raise ValueError("Unsupported geometry; no guessed tactile mask")
        valid &= hit <= 0.009
        nearest = np.minimum(nearest, np.where(valid, hit, np.inf))
    surface = np.where(np.isfinite(nearest), nearest - 0.004, 0.005)
    # FEM needs positive separation to release contacts. A zero-only background
    # means an infinite tool exactly on the rest plane, not an absent object.
    depth = surface if include_clearance else np.minimum(surface, 0.0)
    return (depth.reshape(GRID_HEIGHT, GRID_WIDTH) * 1000).astype(np.float32)


def fem_world_matrix(contact_world):
    """Native FEM nodes have y=[1,30.14] mm, z=[-3,0] mm."""
    shift = np.eye(4)
    shift[1, 3] = -FEM_CENTRE_Y_M
    return np.asarray(contact_world) @ shift
