"""Bounded waypoint choices for the fixed-base A4 expert.

These parameters change commanded motion only. Contact, geometry, actuator
limits and the task's success definition remain independent.
"""

import math

DEFAULT = dict(
    schema="g1d.tabletop.folder_motion.v1",
    transport_raise_m=0.0,
    release_height_m=0.055,
    release_retreat_m=[0.0, 0.0, 0.0],
    retreat_steps=80,
)


def validate(profile):
    if (
        profile.get("schema") != DEFAULT["schema"]
        or not set(DEFAULT).issubset(profile)
        or set(profile) - set(DEFAULT) - {"release_offset_xy_m"}
    ):
        raise ValueError("Invalid folder motion profile schema/fields")
    result = dict(profile)
    for name, low, high in (("transport_raise_m", 0.0, 0.08), ("release_height_m", 0.04, 0.10)):
        value = float(profile[name])
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError("Invalid folder motion parameter: " + name)
        result[name] = value
    retreat = profile["release_retreat_m"]
    if not isinstance(retreat, list | tuple) or len(retreat) != 3:
        raise ValueError("Folder retreat must be a three-dimensional displacement")
    result["release_retreat_m"] = [float(v) for v in retreat]
    if any(not math.isfinite(v) or abs(v) > 0.15 for v in result["release_retreat_m"]):
        raise ValueError("Invalid folder retreat displacement")
    if "release_offset_xy_m" in profile:
        offset = profile["release_offset_xy_m"]
        if not isinstance(offset, list | tuple) or len(offset) != 2:
            raise ValueError("Folder release offset must have two coordinates")
        result["release_offset_xy_m"] = [float(v) for v in offset]
        if any(not math.isfinite(v) or abs(v) > 0.03 for v in result["release_offset_xy_m"]):
            raise ValueError("Invalid folder release motor offset")
    steps = profile["retreat_steps"]
    if type(steps) is not int or not 30 <= steps <= 180:
        raise ValueError("Invalid folder retreat duration")
    return result


def grasp_anchor_error(reference, hand_pose, object_pose):
    """Track the same grasp material point; object-center rotation is not slip."""
    import numpy as np
    from scipy.spatial.transform import Rotation

    def rotation(pose):
        return Rotation.from_quat(np.asarray(pose)[[4, 5, 6, 3]])

    anchor_hand, relative_rotation, anchor_object = reference
    hand_pose, object_pose = np.asarray(hand_pose), np.asarray(object_pose)
    hand, body = rotation(hand_pose), rotation(object_pose)
    anchor_world = body.apply(anchor_object) + object_pose[:3]
    current = hand.inv().apply(anchor_world - hand_pose[:3])
    return float(np.linalg.norm(current - anchor_hand)), float(
        ((hand.inv() * body) * relative_rotation.inv()).magnitude()
    )
