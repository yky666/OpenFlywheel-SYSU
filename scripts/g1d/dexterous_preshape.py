"""Bounded, hand-specific precontact pinch proposals for thin props and caps.

Query-frame IK is only a preshape proposal: no collision, grasp, force, or native
success is inferred from endpoint residuals. Runtime native gates stay required.
"""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import least_squares

from scripts.g1d.unscrew_runtime.kinematics import Chain


def propose(urdf, hand, seed, clearance_gap_m):
    root = ET.parse(urdf).getroot()
    parents = {joint.find("child").get("link"): joint for joint in root.findall("joint")}
    tips, chains, indices = {}, {}, {}
    for finger in ["thumb", "index"]:
        candidates = [
            link.get("name")
            for link in root.findall("link")
            if finger in link.get("name").split("_") and link.get("name").endswith(("_tip", "_fingertip"))
        ]
        prefix = (
            "l_"
            if hand["root"].startswith("l_")
            else "r_"
            if hand["root"].startswith("r_")
            else "left_"
            if hand["root"].startswith("left_")
            else "right_"
        )
        tip = next(name for name in candidates if name.startswith(prefix))
        names = []
        node = tip
        while node != hand["root"]:
            joint = parents[node]
            if joint.get("name") in hand["joints"]:
                names.append(joint.get("name"))
            node = joint.find("parent").get("link")
        names = [name for name in hand["joints"] if name in names]
        tips[finger] = tip
        chains[finger] = Chain(urdf, hand["root"], tip, names)
        indices[finger] = [hand["joints"].index(name) for name in names]
    active = sorted(set(indices["thumb"] + indices["index"]))
    lower = np.array([hand["limits"][name]["lower"] for name in hand["joints"]])
    upper = np.array([hand["limits"][name]["upper"] for name in hand["joints"]])
    seed = np.clip(np.asarray(seed, float), lower + 1e-6, upper - 1e-6)

    def points(q):
        return np.array([chains[f].fk(q[indices[f]])[:3, 3] for f in ["thumb", "index"]])

    initial = points(seed)
    axis = initial[1] - initial[0]
    axis /= np.linalg.norm(axis)
    targets = initial.mean(0) + np.array([-0.5, 0.5])[:, None] * clearance_gap_m * axis

    def residual(values):
        q = seed.copy()
        q[active] = values
        current = points(q)
        moving_targets = current.mean(0) + np.array([-0.5, 0.5])[:, None] * clearance_gap_m * axis
        return np.r_[(current - moving_targets).ravel(), 0.001 * (values - seed[active])]

    result = least_squares(residual, seed[active], bounds=(lower[active] + 1e-6, upper[active] - 1e-6), max_nfev=200)
    q = seed.copy()
    q[active] = result.x
    targets = points(q).mean(0) + np.array([-0.5, 0.5])[:, None] * clearance_gap_m * axis
    errors = np.linalg.norm(points(q) - targets, axis=1)
    return dict(
        joints=hand["joints"],
        positions_rad=q.tolist(),
        query_links=tips,
        pinch_midpoint_hand_frame_m=points(q).mean(0).tolist(),
        pinch_axis_hand_frame=axis.tolist(),
        query_gap_m=float(np.linalg.norm(np.diff(points(q), axis=0))),
        endpoint_errors_m=errors.tolist(),
        in_manufacturer_joint_limits=bool(((q >= lower) & (q <= upper)).all()),
        proposal_only=True,
        native_grasp_validated=False,
        collision_validated=False,
    )
