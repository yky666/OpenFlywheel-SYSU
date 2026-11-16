"""Physical expert timing requested by the user; camera and physics clocks stay fixed."""

import math
import os


def speed_scale(asset_name):
    if asset_name != "g1d_aurora_lite_ws":
        return 1.0
    value = float(os.environ.get("AURORA_SPEED_SCALE", "1"))
    if not math.isfinite(value) or not 1 <= value <= 2.5:
        raise ValueError("Aurora speed scale must lie between 1 and 2.5")
    return value


def controls(count, robot):
    return max(1, math.ceil(count / speed_scale(robot.asset_name)))


def motion_limits(robot):
    scale = speed_scale(robot.asset_name)
    return dict(speed_scale=scale, velocity=1.2 * scale, acceleration=4.0 * scale * scale)
