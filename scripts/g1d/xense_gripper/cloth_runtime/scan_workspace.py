import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from . import model
from .kinematics import DEFAULT as DEFAULT, ROOT as ROOT, fk as fk, joints as joints, matrix as matrix

by_child = {j["child"]: (name, j) for name, j in joints.items()}


def chain(side):
    result = []
    name = model.mount(side)
    while name != "AGV_link":
        joint, j = by_child[name]
        result.append((joint, j))
        name = j["parent"]
    return result[::-1]


def arm_names(side):
    return [
        side + "_" + n + "_joint"
        for n in ["shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow", "wrist_roll", "wrist_pitch", "wrist_yaw"]
    ]


def solve(side, point, rot, seed=None, continuity_weight=0.0):
    names = arm_names(side)
    c = chain(side)
    seed = np.array([0, 0, 0, -1, 0, 0, 0], float) if seed is None else seed
    lim = np.asarray([joints[n]["limit"] for n in names]) + [0.055, -0.055]

    def forward(q):
        values = dict(DEFAULT, **dict(zip(names, q)))
        T = ROOT.copy()
        for name, j in c:
            angle = values.get(name, 0.0)
            motion = (
                matrix(j["axis"] * angle)
                if j["type"] == "prismatic"
                else matrix(rot=Rotation.from_rotvec(j["axis"] * angle))
                if j["type"] in ["revolute", "continuous"]
                else np.eye(4)
            )
            T = T @ j["origin"] @ motion
        return T

    def residual(q):
        T = forward(q)
        grip = T[:3, 3] + T[:3, :3] @ np.array([model.tcp(), 0, 0])
        return np.r_[grip - point, 0.15 * (rot * Rotation.from_matrix(T[:3, :3]).inv()).as_rotvec()]

    result = least_squares(
        lambda q: np.r_[residual(q), continuity_weight * (q - seed)] if continuity_weight else residual(q),
        np.clip(seed, *lim.T),
        bounds=lim.T,
        ftol=1e-10,
        xtol=1e-10,
        gtol=1e-10,
        max_nfev=150,
    )
    e = residual(result.x)
    return result.x, float(np.linalg.norm(e[:3])), float(np.linalg.norm(e[3:]) / 0.15)
