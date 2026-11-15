"""Manufacturer-frame pinch targets and contact provenance for restored props.

These are planner adapters, not physical certificates or a task evaluator.
No two-finger 0..1 command is mapped onto a multi-joint hand.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.dexterous_contacts import finger_contacts


def basis(axis, tangent):
    axis, tangent = np.asarray(axis, float), np.asarray(tangent, float)
    if axis.shape != (3,) or tangent.shape != (3,) or not np.isfinite([axis, tangent]).all():
        raise ValueError("Finite three-dimensional pinch frame required")
    if np.linalg.norm(axis) < 1e-9:
        raise ValueError("Zero pinch axis")
    axis = axis / np.linalg.norm(axis)
    tangent = tangent - axis * np.dot(axis, tangent)
    if np.linalg.norm(tangent) < 1e-9:
        raise ValueError("Pinch tangent must not be parallel to axis")
    tangent /= np.linalg.norm(tangent)
    return np.c_[axis, tangent, np.cross(axis, tangent)]


def wrist_target(proposal, pinch_point, closing_axis, tangent, hand_tangent):
    """Pose of the registered hand root, from its own solved query midpoint.

    The caller supplies measured object-frame/world-frame targets. Thin phone,
    folder and cap poses share this transform but never a Dex1 12 cm TCP offset.
    """
    local = basis(proposal["pinch_axis_hand_frame"], hand_tangent)
    world = basis(closing_axis, tangent)
    rotation = Rotation.from_matrix(world @ local.T)
    point = np.asarray(pinch_point, float)
    if point.shape != (3,) or not np.isfinite(point).all():
        raise ValueError("Finite measured pinch point required")
    position = point - rotation.apply(proposal["pinch_midpoint_hand_frame_m"])
    return position, rotation


def validate_hand_target(proposal, hand_contract):
    if list(proposal["joints"]) != list(hand_contract["joints"]):
        raise ValueError("Native manufacturer joint order mismatch")
    q = np.asarray(proposal["positions_rad"], float)
    limits = np.array([[hand_contract["limits"][n][k] for k in ["lower", "upper"]] for n in proposal["joints"]])
    if q.shape != (len(proposal["joints"]),) or not np.isfinite(q).all():
        raise ValueError("Finite full hand vector required")
    if np.any(q < limits[:, 0]) or np.any(q > limits[:, 1]):
        raise ValueError("Preshape exceeds manufacturer joint limits")
    return q.copy()


def pinch_contact(active, target_actor, side, robot_root, finger_links):
    digits = finger_contacts(active, target_actor, side, robot_root, finger_links)
    return dict(digits=sorted(digits), native_pinch_contact={"thumb", "index"} <= digits, grasp_validated=False)


def released(active, target_actor, robot_root):
    prefix = robot_root.rstrip("/") + "/"
    for contact in active.values():
        first, second = contact["actor0"], contact["actor1"]
        if target_actor in (first, second):
            other = second if first == target_actor else first
            if other.startswith(prefix):
                return False
    return True
