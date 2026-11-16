"""Physical expert timing requested by the user; camera and physics clocks stay fixed."""

import math
import os


def speed_scale(asset_name):
    variable = "AURORA_SPEED_SCALE" if asset_name == "g1d_aurora_lite_ws" else "DEX1_SPEED_SCALE"
    if asset_name not in {"g1d_aurora_lite_ws", "g1d", "g1d_dex1"}:
        return 1.0
    value = float(os.environ.get(variable, "1"))
    if not math.isfinite(value) or not 1 <= value <= 2.5:
        raise ValueError("Physical speed scale must lie between 1 and 2.5")
    return value


def controls(count, robot):
    return max(1, math.ceil(count / speed_scale(robot.asset_name)))


def motion_limits(robot):
    scale = speed_scale(robot.asset_name)
    return dict(speed_scale=scale, velocity=1.2 * scale, acceleration=4.0 * scale * scale)
