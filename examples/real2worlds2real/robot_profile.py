"""Read-only tool profiles for registered G1-D Dex1-1 and V7 Aurora Lite."""

from dataclasses import dataclass
from itertools import combinations
import xml.etree.ElementTree as ET
import numpy as np


@dataclass(frozen=True)
class RobotProfile:
    asset_id: str
    urdf_name: str
    usd_name: str
    mount: str
    tcp: tuple
    jaw_names: tuple
    pad_links: tuple
    open_q: float
    close_q: float
    stiffness: float
    force_limit: float
    velocity_limit: float

    def closing_target(self, requested, measured):
        if self.asset_id == "g1d":
            return min(requested, float(np.min(measured)) + 0.002)
        # Aurora q increases to OPEN. Both jaws share a20N preload estimate
        # (target lag = force / registered drive stiffness), below40N limit.
        # Native gel separation and sensor-shell clearance are independently audited.
        return max(requested, float(np.max(measured)) - 20.0 / self.stiffness)


def load_profile(root, variant):
    if variant == "dex1":
        return RobotProfile(
            "g1d",
            "g1d_dex1.urdf",
            "g1d_dex1.usd",
            "right_dex1_base_link",
            (0.12, 0, 0),
            tuple("right_dex1_finger_joint_" + str(i) for i in [1, 2]),
            tuple("right_dex1_finger_link_" + str(i) + "_tip" for i in [1, 2]),
            -0.02,
            0.0245,
            36000,
            55,
            0.064,
        )
    urdf = ET.parse(root / "g1d_aurora_lite_ws.urdf").getroot()
    j = urdf.find("joint[@name='right_aurora_tcp_fixed']")
    if j is None or j.find("parent").get("link") != "right_aurora_mount_link":
        raise ValueError("Registered Aurora mount/TCP is missing")
    o = j.find("origin")
    if not np.allclose(np.fromstring(o.get("rpy", "0 0 0"), sep=" "), 0):
        raise ValueError("Expected aligned registered mount and TCP axes")
    tcp = tuple(np.fromstring(o.get("xyz"), sep=" "))
    return RobotProfile(
        "g1d_aurora_lite_ws",
        "g1d_aurora_lite_ws.urdf",
        "g1d_aurora_lite_ws.usd",
        "right_aurora_mount_link",
        tcp,
        tuple(
            "right_aurora_" + side + "_jaw_joint" for side in ["positive", "negative"]
        ),
        tuple(
            "right_aurora_" + side + "_gel_link" for side in ["positive", "negative"]
        ),
        0.0425,
        0.0,
        10000,
        40,
        0.07,
    )


def fixed_assembly_pairs(urdf):
    """Match platform aurora_contract.fixed_assembly_pairs for rigid subassemblies."""
    root = ET.parse(urdf).getroot()
    parents = {
        j.find("child").get("link"): j.find("parent").get("link")
        for j in root.findall("joint")
        if j.get("type") == "fixed"
    }
    groups = {}
    for link in root.findall("link"):
        if not link.findall("collision"):
            continue
        representative = link.get("name")
        while representative in parents:
            representative = parents[representative]
        groups.setdefault(representative, []).append(link.get("name"))
    return [
        pair for group in groups.values() for pair in combinations(sorted(group), 2)
    ]
