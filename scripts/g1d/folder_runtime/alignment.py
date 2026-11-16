"""Measured jaw/prop alignment and pre-lift contact stability; no state writes."""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation


def unit(value):
    value = np.asarray(value, dtype=float)
    if value.shape != (3,) or not np.isfinite(value).all() or np.linalg.norm(value) < 1e-9:
        raise ValueError("Invalid measured alignment axis")
    return value / np.linalg.norm(value)


def rotation_wxyz(value):
    value = np.asarray(value, dtype=float)
    return Rotation.from_quat(value[[1, 2, 3, 0]])


def joint_closing_axis(urdf):
    root = ET.parse(urdf).getroot()
    joint = root.find("joint[@name='right_dex1_finger_joint_1']")
    if joint is None:
        joint = root.find("joint[@name='right_aurora_positive_jaw_joint']")
    if joint is None or joint.get("type") != "prismatic":
        raise ValueError("Registered parallel-jaw prismatic closing joint required")
    origin = joint.find("origin")
    rpy = np.fromstring(origin.get("rpy", "0 0 0") if origin is not None else "0 0 0", sep=" ")
    axis = unit(np.fromstring(joint.find("axis").get("xyz"), sep=" "))
    return joint.find("parent").get("link"), Rotation.from_euler("xyz", rpy).apply(axis)


def parallel_error(jaw_axis_world, folder_normal_world):
    return float(np.degrees(np.arccos(np.clip(abs(unit(jaw_axis_world) @ unit(folder_normal_world)), 0, 1))))


def parallel_hand(hand, jaw_axis_hand, folder_normal_world, yaw_degrees=0):
    normal = unit(folder_normal_world)
    axis = unit(hand.apply(jaw_axis_hand))
    target = normal if axis @ normal >= 0 else -normal
    cross = np.cross(axis, target)
    sine = float(np.linalg.norm(cross))
    correction = (
        Rotation.identity() if sine < 1e-10 else Rotation.from_rotvec(cross / sine * np.arctan2(sine, axis @ target))
    )
    return Rotation.from_rotvec(normal * np.deg2rad(yaw_degrees)) * correction * hand


class PinchStability:
    """Require thirty consecutive real-contact samples with a quiet relative pose."""

    def __init__(self, required=30):
        self.required = required
        self.count = 0
        self.longest = 0
        self.reference = None
        self.last = {}

    def update(self, held, hand_pose, folder_pose, parallel_deg, linear_speed, angular_speed):
        hand_pose, folder_pose = np.asarray(hand_pose), np.asarray(folder_pose)
        hand = rotation_wxyz(hand_pose[3:])
        relative = (hand.inv().apply(folder_pose[:3] - hand_pose[:3]), hand.inv() * rotation_wxyz(folder_pose[3:]))
        valid = bool(
            held
            and np.isfinite([parallel_deg, linear_speed, angular_speed]).all()
            and parallel_deg <= 2
            and linear_speed < 0.02
            and angular_speed < 0.15
        )
        translation, angle = 0.0, 0.0
        if not valid:
            self.count, self.reference = 0, None
        else:
            if self.reference is None:
                self.reference = relative
            translation = float(np.linalg.norm(relative[0] - self.reference[0]))
            angle = float(np.degrees((relative[1] * self.reference[1].inv()).magnitude()))
            if translation > 0.001 or angle > 1:
                self.count, self.reference = 0, relative
            self.count += 1
            self.longest = max(self.longest, self.count)
        self.last = dict(
            held=bool(held),
            parallel_deg=float(parallel_deg),
            linear_speed_m_s=float(linear_speed),
            angular_speed_rad_s=float(angular_speed),
            relative_translation_m=translation,
            relative_rotation_deg=angle,
            consecutive_controls=self.count,
            longest_controls=self.longest,
        )
        return self.count >= self.required


class NativePoseSpeed:
    """Control-rate speed from consecutive actual native poses, never repeated samples."""

    def __init__(self, hz=30):
        self.hz = hz
        self.previous = None

    def update(self, step, pose):
        pose = np.asarray(pose, dtype=float)
        if pose.shape != (7,) or not np.isfinite(pose).all():
            raise ValueError("Invalid actual native pose")
        previous = self.previous
        if previous is not None and step != previous[0] + 1:
            raise ValueError("Native pose speed requires distinct consecutive controls")
        self.previous = (step, pose.copy())
        if previous is None:
            return None
        translation = float(np.linalg.norm(pose[:3] - previous[1][:3]) * self.hz)
        turn = rotation_wxyz(pose[3:]) * rotation_wxyz(previous[1][3:]).inv()
        return translation, float(turn.magnitude() * self.hz)
