"""Black parts of the G1-D that the official URDF meshes do not separate (numpy only; applied by g1d.add_black_trim).

Arms (BLACK_FACES): black faces of the metal arm links, chosen by face centroid in the link frame.

Chassis shell (AGV_link): on the real chassis (product photo, front view) a black panel covers the upper 3/4 of the
front face, 0.32 m of the 0.525 m width, and a black bumper runs round its foot, the lowest 12 % of the face. The wall
triangles of the mesh span its full height, so material subsets cannot follow these edges: the wall triangles are
clipped to the two regions and laid 1 mm proud of the shell as visual-only geometry. A lidar puck (LIDAR), which the URDF
lacks, sits on the top face. AGV_link frame: x forward, z up; the shell spans z -0.078..0.086.
"""

import numpy as np

# Link name suffix (after left_/right_) -> selector of face centroids c (n, 3). The forearm ring at the end of the
# elbow link (x 7.5..20 cm, just below the curved wrist link; the elbow bracket and ribbed motor section stay metal),
# and the elbow motor's end cap: the boss of radius 3.2 cm round the elbow axis (x 0.0158, z -0.0805) standing out of
# the upper arm's inner face (|y| > 2.85 cm; the rest of the link ends at 2.8 cm).
BLACK_FACES = {
    "elbow_link": lambda c: (c[:, 0] > 0.075) & (c[:, 0] < 0.2),
    "shoulder_yaw_link": lambda c: (np.abs(c[:, 1]) > 0.0285) & (np.hypot(c[:, 0] - 0.0158, c[:, 2] + 0.0805) < 0.034),
}

FRONT_WALL_X = 0.25  # outer face of the front wall (0.258..0.273, bowed); its inner face lies at 0.24
PANEL = {1: (-0.16, 0.16), 2: (-0.038, 0.09)}  # axis -> (low, high)
BUMPER = {2: (-0.1, -0.059)}
PROUD = 0.001
# Glossy black puck on the top face (z 0.0855) just in front of the lift column (x +-0.079); the official 215 mm chassis
# height leaves it out. Product photo: a wider foot ring, a slightly bulging body about 9.5 cm across and a rounded top
# edge, 4 cm tall. Estimated from the photo, not measured. Profile: strips of (r, z) above `base`; normals are smoothed
# within a strip and break between strips (the foot's edges stay crisp).
_FILLET = [(0.041 + 0.006 * np.cos(t), 0.034 + 0.006 * np.sin(t)) for t in np.linspace(0.0, np.pi / 2, 7)]
LIDAR = dict(
    base=(0.135, 0.0, 0.0845),  # seated 1 mm into the top face
    strips=[
        [(0.054, 0.0), (0.054, 0.008)],  # foot ring
        [(0.054, 0.008), (0.047, 0.0095)],
        [(0.047, 0.0095), (0.0478, 0.018), (0.048, 0.025), (0.0477, 0.031), *_FILLET, (0.03, 0.0405), (0.0, 0.041)],
    ],
)


def lidar_mesh(segments=96):
    """Points, face vertex counts, indices and vertex normals of the LIDAR puck, its profile strips turned about z.
    (UsdGeom.Cylinder renders as a 12-sided prism in RTX.)"""
    a = np.linspace(0.0, 2 * np.pi, segments, endpoint=False)
    cos, sin = np.cos(a)[:, None], np.sin(a)[:, None]
    i = np.arange(segments)
    j = (i + 1) % segments
    points, normals, faces = [], [], []
    for strip in LIDAR["strips"]:
        p = np.array(strip)
        d = np.diff(p, axis=0)
        seg = np.stack([d[:, 1], -d[:, 0]], axis=1)  # outward normal of each profile segment
        seg /= np.linalg.norm(seg, axis=1, keepdims=True)
        n = np.concatenate([seg[:1], seg[:-1] + seg[1:], seg[-1:]])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        start = sum(len(q) for q in points)
        for k, ((r, z), (nr, nz)) in enumerate(zip(p, n)):
            points.append(np.concatenate([r * cos, r * sin, np.full((segments, 1), z)], axis=1))
            normals.append(np.concatenate([nr * cos, nr * sin, np.full((segments, 1), nz)], axis=1))
            if k:
                lo, hi = start + (k - 1) * segments, start + k * segments
                faces.append(np.stack([lo + i, lo + j, hi + j, hi + i], axis=1))
    faces = np.concatenate(faces)
    return np.concatenate(points) + LIDAR["base"], [4] * len(faces), faces.ravel(), np.concatenate(normals)


def _clip(poly, axis, low, high):
    """Sutherland-Hodgman: the part of convex polygon `poly` (k, 3) with low <= poly[:, axis] <= high."""
    for bound, sign in ((low, 1.0), (high, -1.0)):
        if len(poly) == 0:
            break
        d = sign * (poly[:, axis] - bound)
        out = []
        for i in range(len(poly)):
            a, b, da, db = poly[i - 1], poly[i], d[i - 1], d[i]
            if (da >= 0) != (db >= 0):
                out.append(a + (b - a) * (da / (da - db)))
            if db >= 0:
                out.append(b)
        poly = np.array(out).reshape(-1, 3)
    return poly


def trim_polygons(triangles):
    """Polygons (list of (k, 3) arrays, link frame) of the black panel and bumper over the shell `triangles` (n, 3, 3).

    Winding is not trusted: each wall normal is turned to face away from the chassis axis, so the inner skin's
    pieces move into the wall thickness and stay hidden."""
    tris = np.asarray(triangles, dtype=float)
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12
    centre = tris.mean(1)
    wall = np.abs(normal[:, 2]) < 0.5
    normal *= np.where(np.einsum("ij,ij->i", normal[:, :2], centre[:, :2]) < 0, -1.0, 1.0)[:, None]
    front = wall & (np.abs(normal[:, 0]) > 0.5) & (centre[:, 0] > FRONT_WALL_X)
    polygons = []
    for keep, region in ((front, PANEL), (wall, BUMPER)):
        for tri, n in zip(tris[keep], normal[keep]):
            poly = tri
            for axis, (low, high) in region.items():
                poly = _clip(poly, axis, low, high)
            if len(poly) >= 3:
                polygons.append(poly + PROUD * n)
    return polygons
