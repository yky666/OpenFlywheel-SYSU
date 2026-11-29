"""Bounded URDF kinematics for the registered G1-D right arm."""

import xml.etree.ElementTree as ET
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares


class Kinematics:
    def __init__(
        self,
        urdf,
        root,
        initial,
        end_link="right_dex1_base_link",
        tcp_offset=(0.12, 0, 0),
    ):
        self.tcp_offset = np.asarray(tcp_offset, dtype=float)
        self.root = root
        self.initial = dict(initial)
        self.names = [
            "right_" + n + "_joint"
            for n in [
                "shoulder_pitch",
                "shoulder_roll",
                "shoulder_yaw",
                "elbow",
                "wrist_roll",
                "wrist_pitch",
                "wrist_yaw",
            ]
        ]
        self.joints = {}
        for j in ET.parse(urdf).getroot().findall("joint"):
            o = j.find("origin")
            a = j.find("axis")
            limit = j.find("limit")
            xyz = (
                np.fromstring(o.get("xyz", "0 0 0"), sep=" ")
                if o is not None
                else np.zeros(3)
            )
            rpy = (
                np.fromstring(o.get("rpy", "0 0 0"), sep=" ")
                if o is not None
                else np.zeros(3)
            )
            T = np.eye(4)
            T[:3, :3] = Rotation.from_euler("xyz", rpy).as_matrix()
            T[:3, 3] = xyz
            self.joints[j.get("name")] = dict(
                parent=j.find("parent").get("link"),
                child=j.find("child").get("link"),
                kind=j.get("type"),
                T=T,
                axis=np.fromstring(a.get("xyz"), sep=" ")
                if a is not None
                else np.array([1.0, 0, 0]),
                limits=[
                    float(limit.get("lower", -3.14)),
                    float(limit.get("upper", 3.14)),
                ]
                if limit is not None
                else [-3.14, 3.14],
            )
        bychild = {j["child"]: (n, j) for n, j in self.joints.items()}
        self.chain = []
        child = end_link
        while child != "AGV_link":
            n, j = bychild[child]
            self.chain.insert(0, (n, j))
            child = j["parent"]
        self.bounds = np.asarray([self.joints[n]["limits"] for n in self.names]) + [
            0.025,
            -0.025,
        ]

    def fk(self, q):
        values = dict(self.initial, **dict(zip(self.names, q)))
        T = self.root.copy()
        for n, j in self.chain:
            a = values.get(n, 0.0)
            m = np.eye(4)
            if j["kind"] == "prismatic":
                m[:3, 3] = j["axis"] * a
            elif j["kind"] in ["revolute", "continuous"]:
                m[:3, :3] = Rotation.from_rotvec(j["axis"] * a).as_matrix()
            T = T @ j["T"] @ m
        return T[:3, 3] + T[:3, :3] @ self.tcp_offset, Rotation.from_matrix(T[:3, :3])

    def solve(self, point, rotation, seed):
        def residual(q):
            p, r = self.fk(q)
            return np.r_[p - point, 0.15 * (rotation * r.inv()).as_rotvec()]

        result = least_squares(
            residual,
            np.clip(seed, *self.bounds.T),
            bounds=self.bounds.T,
            ftol=1e-9,
            xtol=1e-9,
            gtol=1e-9,
            max_nfev=150,
        )
        err = residual(result.x)
        if np.linalg.norm(err[:3]) > 0.002 or np.linalg.norm(err[3:]) / 0.15 > 0.03:
            raise RuntimeError(
                f"IK unreachable: {np.linalg.norm(err[:3])}m {np.linalg.norm(err[3:]) / 0.15}rad target {point}"
            )
        return result.x
