"""Rate-bounded motor proposal for turning a table-supported metal-clip grasp."""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from scripts.g1d import scripted_demo as demo
from scripts.g1d.unscrew_runtime.kinematics import Chain
from scripts.g1d.unscrew_runtime.tabletop_planner import PlanningFailure, TabletopPlanner


def supported_target(folder_rotation, corners, clip, clip_world, tcp_offset, hand_rotation, control, count):
    progress = control / count
    smooth = progress**3 * (10 + progress * (-15 + 6 * progress))
    desired = folder_rotation * Rotation.from_euler("x", np.pi / 2 * smooth)
    initial_bottom = folder_rotation.apply(corners - clip)[:, 2].min()
    rise = initial_bottom - desired.apply(corners - clip)[:, 2].min()
    clearance = np.clip(control / 60, 0, 1)
    free_lift = np.clip((control - count + 100) / 100, 0, 1)
    rise += 0.002 * clearance**3 * (10 + clearance * (-15 + 6 * clearance))
    rise += 0.06 * free_lift**3 * (10 + free_lift * (-15 + 6 * free_lift))
    rotation = desired * folder_rotation.inv() * hand_rotation
    point = clip_world + [0, 0, rise] + rotation.apply(tcp_offset)
    return point, rotation, smooth


def plan_supported_peel(controller, count=500):
    """Generate a proposal. The caller must certify every native dispatch."""
    native_limits = dict(
        zip(controller.key.joint_names, demo.as_np(controller.key.data.soft_joint_pos_limits[0]).reshape(-1, 2))
    )
    planner = TabletopPlanner(
        controller.g,
        controller.joints(),
        controller.base(),
        "right",
        [],
        native_limits=native_limits,
        wrist_caps=None,
    )
    folder = controller.t.pose("folder")
    folder_rotation = demo.from_wxyz(folder[3:])
    hand_rotation = controller.arm.pose()[1]
    clip = np.array([0, 0.127, 0.00525])
    clip_world = folder[:3] + folder_rotation.apply(clip)
    tcp_offset = hand_rotation.inv().apply(controller.arm.grasp_point() - clip_world)
    points = np.asarray(controller.t.profile["points"])
    corners = np.array(np.meshgrid(*zip(points.min(0), points.max(0)))).reshape(3, -1).T
    height = controller.lift_position()
    previous = np.r_[controller.robot.hold[controller.arm.arm_key], height, controller.waist_position()]
    initial_yaw, initial_pitch = previous[8:]
    velocity = np.r_[controller.guard.prev_velocity[controller.arm.arm_key], 0, 0, 0]
    waist_limits = np.array([native_limits[name] for name in ("torso_Joint", "Yaw_Joint")])
    lower = np.r_[planner.limits[:, 0], 0, np.maximum(waist_limits[:, 0] + 0.025, [-0.9, 0])]
    upper = np.r_[planner.limits[:, 1], 0.42, np.minimum(waist_limits[:, 1] - 0.025, [0.9, 0.7])]
    maximum_velocity = np.r_[np.full(7, 0.45), 0.0765, 0.12, 0.12]
    maximum_acceleration = np.r_[np.full(7, 1.5), 0.05, 0.3, 0.3]
    body_chain = Chain(
        controller.g.urdf,
        "AGV_link",
        "torso_link",
        ["LZ_mt_Joint", "LZ_it_Joint", "Yaw_Joint", "torso_Joint"],
    )
    base = np.asarray(controller.base())
    base_rotation = demo.from_wxyz(base[3:])
    final_height = controller.placement_lift + 0.22
    commands = []
    for control in range(1, count + 1):
        point, rotation, smooth = supported_target(
            folder_rotation,
            corners,
            clip,
            clip_world,
            tcp_offset,
            hand_rotation,
            control,
            count,
        )
        height_hint = height + smooth * (final_height - height)
        positive_stop = -maximum_acceleration / 30 + np.sqrt(
            (maximum_acceleration / 30) ** 2 + 2 * maximum_acceleration * np.maximum(0, upper - previous)
        )
        negative_stop = -maximum_acceleration / 30 + np.sqrt(
            (maximum_acceleration / 30) ** 2 + 2 * maximum_acceleration * np.maximum(0, previous - lower)
        )
        lo = np.maximum(
            lower,
            np.maximum(
                previous - np.minimum(maximum_velocity, negative_stop) / 30,
                previous + velocity / 30 - maximum_acceleration / 900,
            ),
        )
        hi = np.minimum(
            upper,
            np.minimum(
                previous + np.minimum(maximum_velocity, positive_stop) / 30,
                previous + velocity / 30 + maximum_acceleration / 900,
            ),
        )
        if np.any(hi - lo < 1e-10):
            raise PlanningFailure("Supported clip peel exhausted its native rate interval")

        def residual(values):
            body = body_chain.fk([values[7] / 2, values[7] / 2, values[9], values[8]])
            body_point = base[:3] + base_rotation.apply(body[:3, 3])
            body_rotation = base_rotation * Rotation.from_matrix(body[:3, :3])
            arm = planner.chain.fk(values[:7])
            actual_point = body_point + body_rotation.apply(arm[:3, 3] + arm[:3, :3] @ [0.12, 0, 0])
            actual_rotation = body_rotation * Rotation.from_matrix(arm[:3, :3])
            return np.r_[
                actual_point - point,
                0.15 * (actual_rotation * rotation.inv()).as_rotvec(),
                1e-5 * (values[:7] - previous[:7]),
                0.1 * (values[7] - height_hint),
                0.0005 * (values[8] - initial_yaw),
                0.0005 * (values[9] - initial_pitch * (1 - smooth)),
                10 * max(0, 0.004 - planner.sigma_min(values[:7])),
            ]

        fit = least_squares(
            residual,
            np.clip(previous, lo + 1e-10, hi - 1e-10),
            bounds=(lo, hi),
            max_nfev=100,
            ftol=1e-11,
            xtol=1e-11,
            gtol=1e-11,
        )
        error = residual(fit.x)
        if np.linalg.norm(error[:3]) > 0.002 or np.linalg.norm(error[3:6]) / 0.15 > np.deg2rad(2):
            raise PlanningFailure("Supported clip peel target is unreachable")
        if planner.sigma_min(fit.x[:7]) < 0.0015:
            raise PlanningFailure("Supported clip peel approaches an arm singularity")
        commands.append(dict(motor=fit.x[:7].tolist(), height_m=float(fit.x[7]), waist=fit.x[8:].tolist()))
        velocity, previous = (fit.x - previous) * 30, fit.x.copy()
    return dict(
        phase="lift_clearance",
        commands=commands,
        geometry_certified=False,
        native_segment_certification_required=True,
        strategy="supported_clip_pitch_then_lift",
    )
