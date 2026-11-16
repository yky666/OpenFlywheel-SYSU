"""User-requested physical trajectory timing, independent of video playback."""

import math
import os


def speed_scale():
    value = float(os.environ.get("AURORA_SPEED_SCALE", "2"))
    if not math.isfinite(value) or not 1 <= value <= 2.5:
        raise ValueError("Aurora speed scale must be between 1 and 2.5")
    return value


def controls(original):
    return max(1, math.ceil(original / speed_scale()))
