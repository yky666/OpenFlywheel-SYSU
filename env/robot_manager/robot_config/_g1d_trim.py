"""Black parts of the G1-D that the official URDF meshes do not separate (numpy only; applied by g1d.add_black_trim).

Arms (BLACK_FACES): black faces of the metal arm links, chosen by face centroid in the link frame.

Chassis shell (AGV_link): on the real chassis (product photo, front view) a black panel covers the upper 3/4 of the
front face, 0.32 m of the 0.525 m width. The wall triangles of the mesh span its full height, so material subsets
cannot follow its edges: the wall triangles are clipped to the panel and laid 1 mm proud of the shell. The URDF also
lacks the rubber bumper round the foot (BUMPER) and the lidar puck on the top face (LIDAR). All are visual-only
geometry. AGV_link frame: x forward, z up; the shell spans z -0.078..0.086.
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
PROUD = 0.001


def _arc(cn, cz, r, t0, t1, k=7):
    return [(cn + r * np.cos(t), cz + r * np.sin(t)) for t in np.linspace(t0, t1, k)]


# Profiles are strips of (n, z): n is the outward offset from a path, z the height; normals are smoothed within a strip
# and break between strips. Estimated from product photos, not measured.
# Glossy black puck on the top face (z 0.0855), on the axis between the lift column (x +-0.079) and the front edge (the
# front-left product view puts it ~2/3 of the way out); the official 215 mm chassis height leaves it out. A wider foot
# ring, a slightly bulging body about 9.5 cm across and a rounded top edge, 4 cm tall; turned about its axis.
LIDAR = dict(
    base=(0.17, 0.0, 0.0845),  # seated 1 mm into the top face
    strips=[
        [(0.054, 0.0), (0.054, 0.008)],  # foot ring
        [(0.054, 0.008), (0.047, 0.0095)],
        [(0.047, 0.0095), (0.0478, 0.018), (0.048, 0.025), (0.0477, 0.031), *_arc(0.041, 0.034, 0.006, 0, np.pi / 2)]
        + [(0.03, 0.0405), (0.0, 0.041)],
    ],
)
# Black rubber bumper round the foot of the shell, standing 12 mm out of it with rounded edges (the official 557 mm
# length is the 538 mm shell plus this on both ends; at the sides it comes out to the wheel arches, y +-0.262). Swept
# along the shell's outline at its height (ray-cast: x -0.264..0.267, y +-0.246, corners r ~0.1); its inner edge sits
# 12 mm inside the shell, past where the rounded-rectangle fit departs from the real corners.
BUMPER = dict(
    outline=dict(x=(-0.264, 0.267), y=(-0.246, 0.246), r=0.1),
    strip=[(-0.012, -0.083), *_arc(0.006, -0.077, 0.006, -np.pi / 2, 0), *_arc(0.006, -0.063, 0.006, 0, np.pi / 2)]
    + [(-0.012, -0.057)],
)


def _sweep(path, path_normals, strips, z0=0.0):
    """Points, face vertex counts, indices and vertex normals of the profile `strips` swept along the closed
    counter-clockwise `path` (m, 2) with outward unit `path_normals` (m, 2), lifted by `z0`."""
    m = len(path)
    i = np.arange(m)
    j = (i + 1) % m
    points, normals, faces = [], [], []
    for strip in strips:
        p = np.array(strip)
        d = np.diff(p, axis=0)
        seg = np.stack([d[:, 1], -d[:, 0]], axis=1)  # outward normal of each profile segment
        seg /= np.linalg.norm(seg, axis=1, keepdims=True)
        n = np.concatenate([seg[:1], seg[:-1] + seg[1:], seg[-1:]])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        start = len(points) * m
        for k, ((off, z), (nn, nz)) in enumerate(zip(p, n)):
            points.append(np.concatenate([path + off * path_normals, np.full((m, 1), z + z0)], axis=1))
            normals.append(np.concatenate([nn * path_normals, np.full((m, 1), nz)], axis=1))
            if k:
                lo, hi = start + (k - 1) * m, start + k * m
                faces.append(np.stack([lo + i, lo + j, hi + j, hi + i], axis=1))
    faces = np.concatenate(faces)
    return np.concatenate(points), [4] * len(faces), faces.ravel(), np.concatenate(normals)


def lidar_mesh(segments=96):
    """_sweep of the LIDAR puck. (UsdGeom.Cylinder renders as a 12-sided prism in RTX.)"""
    a = np.linspace(0.0, 2 * np.pi, segments, endpoint=False)
    radial = np.stack([np.cos(a), np.sin(a)], axis=1)
    centre = np.tile(LIDAR["base"][:2], (segments, 1))
    return _sweep(centre, radial, LIDAR["strips"], LIDAR["base"][2])


def bumper_mesh(per_corner=16):
    """_sweep of the BUMPER along its rounded-rectangle outline."""
    (x0, x1), (y0, y1), r = BUMPER["outline"]["x"], BUMPER["outline"]["y"], BUMPER["outline"]["r"]
    path, radial = [], []
    for k, (cx, cy) in enumerate([(x1 - r, y1 - r), (x0 + r, y1 - r), (x0 + r, y0 + r), (x1 - r, y0 + r)]):
        t = np.linspace(k * np.pi / 2, (k + 1) * np.pi / 2, per_corner)
        radial.append(np.stack([np.cos(t), np.sin(t)], axis=1))
        path.append(np.array([cx, cy]) + r * radial[-1])
    return _sweep(np.concatenate(path), np.concatenate(radial), [BUMPER["strip"]])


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
    """Polygons (list of (k, 3) arrays, link frame) of the black front panel over the shell `triangles` (n, 3, 3).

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
    for tri, n in zip(tris[front], normal[front]):
        poly = tri
        for axis, (low, high) in PANEL.items():
            poly = _clip(poly, axis, low, high)
        if len(poly) >= 3:
            polygons.append(poly + PROUD * n)
    return polygons
