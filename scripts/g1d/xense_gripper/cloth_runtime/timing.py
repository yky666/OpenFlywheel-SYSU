"""User-requested physical trajectory timing, independent of video playback."""

import math
import os

from ..timing import speed_scale as registered_speed_scale
from . import model


def speed_scale():
    if model.asset_name() == "g1d_aurora_lite_ws" and "AURORA_SPEED_SCALE" not in os.environ:
        value = 2.0
    else:
        value = registered_speed_scale(model.asset_name())
    if not math.isfinite(value) or not 1 <= value <= 2.5:
        raise ValueError("Aurora speed scale must be between 1 and 2.5")
    return value


def controls(original):
    return max(1, math.ceil(original / speed_scale()))
