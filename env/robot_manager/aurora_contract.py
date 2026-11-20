"""Simulation-only Aurora Lite opening contract, shared by URDF and MJCF adapters.

Public opening is the physical inner-pad gap in metres. Existing policy actions
remain normalized (0 closed, 1 open). No real-device SDK is imported here.
"""

from itertools import combinations
import json
import math
import xml.etree.ElementTree as ET


def fixed_assembly_pairs(urdf_text):
    """Collision links joined through fixed joints form one rigid assembly."""
    root = ET.fromstring(urdf_text)
    parents = {
        joint.find("child").get("link"): joint.find("parent").get("link")
        for joint in root.findall("joint")
        if joint.get("type") == "fixed"
    }
    groups = {}
    for link in root.findall("link"):
        if not link.findall("collision"):
            continue
        name = link.get("name")
        representative = name
        while representative in parents:
            representative = parents[representative]
        groups.setdefault(representative, []).append(name)
    return [list(pair) for group in groups.values() for pair in combinations(sorted(group), 2)]


MAX_OPENING_M = 0.085
# The frozen sensor convex shell is at least 0.393 mm behind the gel face.
GRASP_SENSOR_MARGIN_M = 0.0001
GRASP_MOTOR_LEAD_M = 0.0001
CAD_TO_MOUNT_Z_M = 0.07850000009999997
CHANNELS = tuple(f"{arm}_{finger}" for arm in ("left", "right") for finger in ("positive", "negative"))


def registered_tcp_offset(urdf, side):
    import numpy as np

    joint = ET.parse(urdf).getroot().find(f"joint[@name='{side}_aurora_tcp_fixed']")
    if joint is None or joint.find("parent").get("link") != f"{side}_aurora_mount_link":
        raise ValueError("Aurora TCP does not belong to the registered mount")
    origin = joint.find("origin")
    if not np.allclose(np.fromstring(origin.get("rpy", "0 0 0"), sep=" "), 0):
        raise ValueError("This arm adapter requires aligned mount/TCP axes")
    value = np.fromstring(origin.get("xyz"), sep=" ")
    if value.shape != (3,) or not np.isfinite(value).all():
        raise ValueError("Invalid registered TCP offset")
    return value


def checked_opening(opening_m):
    value = float(opening_m)
    if not math.isfinite(value) or not 0.0 <= value <= MAX_OPENING_M:
        raise ValueError("Aurora opening must be finite and in [0, 0.085] metres")
    return value


def urdf_jaw_positions(opening_m):
    """Equal outward travel from the URDF's closed reference."""
    q = checked_opening(opening_m) / 2.0
    return q, q


def mjcf_closure_positions(opening_m):
    """Equal inward travel from the supplier CAD's fully open reference."""
    q = (MAX_OPENING_M - checked_opening(opening_m)) / 2.0
    return q, q


def measured_opening(first_jaw_m, second_jaw_m, *, convention="urdf"):
    values = float(first_jaw_m), float(second_jaw_m)
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Non-finite measured jaw position")
    if convention == "urdf":
        return sum(values)
    if convention == "mjcf":
        return MAX_OPENING_M - sum(values)
    raise ValueError("Unknown jaw convention")


def normalized_action(opening_m):
    return checked_opening(opening_m) / MAX_OPENING_M


def planning_collision_contract(path):
    """Mirror native fixed-assembly, adjacent-link and internal rack filtering."""
    contract = json.loads(path.with_name("physics_contract.json").read_text())
    contract["grasp_sensor_margin_m"] = GRASP_SENSOR_MARGIN_M
    pairs = list(contract["additional_internal_slider_carrier_pairs"])
    pairs.extend(fixed_assembly_pairs(path.read_text()))
    pairs.extend(
        (joint.find("parent").get("link"), joint.find("child").get("link"))
        for joint in ET.parse(path).getroot().findall("joint")
    )
    for first, second in pairs:
        contract["filtered_pairs"].setdefault(first, []).append(second)
    return contract
