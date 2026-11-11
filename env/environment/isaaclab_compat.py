"""Differences between the IsaacLab versions the Isaac backends run on (env/sim_backend.py)."""

from functools import cache
import importlib.util

from env import sim_backend


@cache
def quats_are_xyzw():
    """IsaacLab 3 (the package split into isaaclab_physx / isaaclab_newton) returns asset quaternions in Warp's xyzw
    order; IsaacLab 2, and the MuJoCo backend that mirrors its API, in wxyz."""
    return sim_backend.current() != sim_backend.MUJOCO and importlib.util.find_spec("isaaclab_physx") is not None


def wxyz(quat):
    """`quat` (..., 4) of an IsaacLab asset's data in wxyz, for numpy arrays and torch tensors."""
    quat = getattr(quat, "torch", quat)  # IsaacLab 3's ProxyArray
    if not quats_are_xyzw():
        return quat
    return quat[..., [3, 0, 1, 2]]


def isaaclab_quat(quat_wxyz):
    """A wxyz quaternion as IsaacLab's cfgs and asset writes take it (e.g. ArticulationCfg.InitialStateCfg.rot)."""
    if not quats_are_xyzw():
        return tuple(quat_wxyz)
    w, x, y, z = quat_wxyz
    return (x, y, z, w)


def pose_wxyz(pose):
    """`pose` (..., 7) [position, quaternion] of an IsaacLab asset's data with the quaternion in wxyz."""
    pose = getattr(pose, "torch", pose)
    if not quats_are_xyzw():
        return pose
    return pose[..., [0, 1, 2, 6, 3, 4, 5]]
