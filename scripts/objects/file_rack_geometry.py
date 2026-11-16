"""Measured outside dimensions and estimated internal geometry, in metres."""

import numpy as np

WIDTH, DEPTH, HEIGHT = 0.252, 0.257, 0.275
WALL = 0.0025  # Estimated from the single product photograph.
FLOOR = 0.004  # Estimated, includes the bottom rim.
FRONT_HEIGHT = 0.080  # Estimated.
SLOT_WIDTH = (WIDTH - 4 * WALL) / 3
PANEL_CENTRES = np.linspace(-WIDTH / 2 + WALL / 2, WIDTH / 2 - WALL / 2, 4)


def side_height(y):
    """Smooth shoulder joining the low front to the high rear."""
    fraction = np.clip((np.asarray(y) + DEPTH / 2) / DEPTH, 0, 1)
    return FRONT_HEIGHT + (HEIGHT - FRONT_HEIGHT) / (1 + np.exp(-18 * (fraction - 0.68)))


def slot_bounds(slot=1):
    if slot not in (0, 1, 2):
        raise ValueError("slot must be 0, 1 or 2, counted from front-left")
    return np.array(
        [
            [PANEL_CENTRES[slot] + WALL / 2, -DEPTH / 2 + WALL, FLOOR],
            [PANEL_CENTRES[slot + 1] - WALL / 2, DEPTH / 2 - WALL, HEIGHT],
        ]
    ) - [0, 0, HEIGHT / 2]


def placement_metrics(corners_in_rack, slot=1):
    """Require all folder corners inside one slot in XY, with bottom on its floor.

    The folder may protrude above the rack. Coordinates use the rack bbox centre.
    """
    corners = np.asarray(corners_in_rack, dtype=float)
    if corners.shape != (8, 3) or not np.isfinite(corners).all():
        raise ValueError("Expected eight finite folder corners in rack coordinates")
    lower, upper = slot_bounds(slot)
    xy_clearance = float(np.min(np.minimum(corners[:, :2] - lower[:2], upper[:2] - corners[:, :2])))
    bottom_error = float(corners[:, 2].min() - lower[2])
    return {
        "slot": slot,
        "xy_clearance_m": xy_clearance,
        "bottom_error_m": bottom_error,
        "inside_slot": xy_clearance >= 0.001,
        "on_floor": abs(bottom_error) <= 0.004,
    }
