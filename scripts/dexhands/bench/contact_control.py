"""Bounded tracking-bias estimate and per-digit native-contact closure latch."""

import numpy as np


def measured_object_grasp_pose(point, hand_rotation, reference_centre, reference_rotation, centre, rotation):
    """Retain the measured object-relative grasp after rigid object motion."""
    turn = rotation * reference_rotation.inv()
    return np.asarray(centre) + turn.apply(np.asarray(point) - reference_centre), turn * hand_rotation


def grasp_feature_relative(centre, object_rotation, local_feature, hand_position, hand_rotation):
    """Track the registered material grasp point, retaining rotation about it."""
    feature = np.asarray(local_feature, dtype=float)
    if feature.shape != (3,) or not np.isfinite(feature).all():
        raise ValueError("A finite registered object grasp point is required")
    world = np.asarray(centre, dtype=float) + object_rotation.apply(feature)
    return hand_rotation.inv().apply(world - np.asarray(hand_position, dtype=float))


def contact_patch_anchor(active, target_path, digit_map, centre, object_rotation):
    """Return the object material point between two measured contact patches."""
    patches = {"thumb": [], "index": []}
    for row in active.values():
        if target_path not in (row["actor0"], row["actor1"]):
            continue
        for actor in (row["actor0"], row["actor1"]):
            digit = digit_map.get(actor.rsplit("/", 1)[-1])
            if digit not in patches:
                continue
            points = np.asarray(row.get("positions_world_m", []), dtype=float).reshape(-1, 3)
            if not np.isfinite(points).all():
                raise ValueError("Nonfinite measured contact position")
            patches[digit].extend(points.tolist())
    if not all(patches.values()):
        return None
    midpoint = np.mean([np.mean(patches[digit], axis=0) for digit in ["thumb", "index"]], axis=0)
    return object_rotation.inv().apply(midpoint - np.asarray(centre, dtype=float))


def tracking_bias(previous, commanded, measured):
    # Estimate the position-servo load error, never change the actuator itself.
    residual = np.asarray(commanded) - np.asarray(measured)
    if not np.isfinite(residual).all():
        raise ValueError("Nonfinite native joint tracking error")
    return np.clip(0.8 * np.asarray(previous) + 0.2 * residual, -0.22, 0.22)


def digit_indices(names):
    result = {}
    for digit in ["thumb", "index", "middle", "ring", "little"]:
        aliases = [digit] if digit != "little" else ["little", "pinky"]
        result[digit] = [i for i, name in enumerate(names) if any(alias in name.lower() for alias in aliases)]
    if set(sum(result.values(), [])) != set(range(len(names))):
        raise ValueError("Every native hand joint must map to one physical digit")
    return result


def preshape_waypoints(start, target, names, order):
    """Move complete digits in an explicit order, preserving the others' targets."""
    start, target = np.asarray(start, float), np.asarray(target, float)
    groups = digit_indices(names)
    if start.shape != target.shape or target.shape != (len(names),) or not np.isfinite([start, target]).all():
        raise ValueError("Finite complete hand preshape required")
    if len(order) != len(groups) or set(order) != set(groups):
        raise ValueError("Preshape order must contain each registered digit exactly once")
    current, result = start.copy(), []
    for digit in order:
        current[groups[digit]] = target[groups[digit]]
        result.append(current.copy())
    return result


class ContactClosure:
    def __init__(
        self,
        names,
        preload_rad=0.0,
        confirmation_frames=2,
        recovery_step_rad=0.0,
        balance_digits=(),
        preload_by_digit_rad=None,
        joint_limits=None,
    ):
        if not np.isfinite(preload_rad) or not 0 <= preload_rad <= 0.08:
            raise ValueError("Bounded closure preload required")
        if type(confirmation_frames) is not int or confirmation_frames < 1:
            raise ValueError("Positive native contact confirmation count required")
        if not np.isfinite(recovery_step_rad) or not 0 <= recovery_step_rad <= 0.01:
            raise ValueError("Bounded lost-contact recovery step required")
        self.recovery_step_rad = float(recovery_step_rad)
        self.confirmation_frames = confirmation_frames
        self.preload_rad = float(preload_rad)
        self.indices = digit_indices(names)
        self.joint_limits = None
        if joint_limits is not None:
            limits = np.asarray(joint_limits, dtype=float)
            if limits.shape != (len(names), 2) or not np.isfinite(limits).all() or np.any(limits[:, 0] > limits[:, 1]):
                raise ValueError("Finite ordered manufacturer hand limits required")
            self.joint_limits = limits.copy()
        overrides = {} if preload_by_digit_rad is None else preload_by_digit_rad
        if not isinstance(overrides, dict) or not set(overrides) <= set(self.indices):
            raise ValueError("Registered digit names required for closure preload")
        values = np.asarray(list(overrides.values()), dtype=float)
        if values.shape != (len(overrides),) or not np.isfinite(values).all() or np.any((values < 0) | (values > 0.08)):
            raise ValueError("Bounded finite per-digit closure preload required")
        self.preload_by_digit_rad = dict(zip(overrides, values.tolist()))
        self.balance_digits = tuple(balance_digits)
        if len(set(self.balance_digits)) != len(self.balance_digits) or not set(self.balance_digits) <= set(
            self.indices
        ):
            raise ValueError("Unique registered balance digits required")
        self.balanced = not self.balance_digits
        self.balanced_frames = 0
        self.counts = {digit: 0 for digit in self.indices}
        self.latched = {}

    def update(self, requested, previous, fingers, sensor_error=None, measured=None, loaded_fingers=None):
        if sensor_error:
            raise RuntimeError("Native contact sensor unavailable during closure")
        target = np.asarray(requested, float).copy()
        anchor = np.asarray(previous if measured is None else measured, float)
        if anchor.shape != target.shape or not np.isfinite(anchor).all():
            raise ValueError("Complete finite native closure state required")
        if self.joint_limits is not None:
            lower, upper = self.joint_limits.T
            if (
                target.shape != lower.shape
                or not np.isfinite(target).all()
                or np.any((target < lower) | (target > upper))
            ):
                raise ValueError("Requested closure target exceeds manufacturer hand limits")
            # A physical joint may slightly overshoot its stop. Its contact
            # anchor is a motor target and must stay inside that same stop.
            anchor = np.clip(anchor, lower, upper)
        loaded = set(fingers if loaded_fingers is None else loaded_fingers)
        both = set(self.balance_digits) <= set(fingers)
        self.balanced_frames = self.balanced_frames + 1 if both else 0
        self.balanced |= self.balanced_frames >= 2
        for digit, indices in self.indices.items():
            recovery = self.recovery_step_rad if self.balanced or digit not in fingers else 0.0
            preload = self.preload_by_digit_rad.get(digit, self.preload_rad) if self.balanced else 0.0
            self.counts[digit] = self.counts[digit] + 1 if digit in fingers else 0
            if self.counts[digit] >= self.confirmation_frames and digit not in self.latched:
                self.latched[digit] = anchor[indices].copy()
            missing_load = digit not in loaded if self.balance_digits else self.counts[digit] == 0
            if digit in self.latched and missing_load:
                self.latched[digit] += np.clip(target[indices] - self.latched[digit], -recovery, recovery)
            if digit in self.latched:
                target[indices] = self.latched[digit] + np.clip(
                    target[indices] - self.latched[digit], -preload, preload
                )
        return target


class ClosureTrajectory:
    """Interpolate a prescreened full-hand path inside manufacturer joint limits."""

    def __init__(self, waypoints, contract, opened, closed):
        from scripts.g1d.dexterous_prop_adapter import validate_hand_target

        values = np.asarray(waypoints, float)
        if values.ndim != 2 or len(values) < 2 or values.shape[1] != len(contract["joints"]):
            raise ValueError("Full-hand closure waypoints required")
        self.values = np.asarray(
            [validate_hand_target(dict(joints=contract["joints"], positions_rad=row), contract) for row in values]
        )
        if not np.allclose(self.values[0], opened, rtol=0, atol=1e-6) or not np.allclose(
            self.values[-1], closed, rtol=0, atol=1e-6
        ):
            raise ValueError("Closure endpoints must match the admitted preshape and closed pose")

    def target(self, fraction):
        if not np.isfinite(fraction) or not 0 <= fraction <= 1:
            raise ValueError("Closure fraction must be in [0, 1]")
        position = float(fraction) * (len(self.values) - 1)
        index = min(int(position), len(self.values) - 2)
        return self.values[index] + (position - index) * (self.values[index + 1] - self.values[index])


class BalancedContactClosure:
    """Hold the first contacting digit until the opposing digit catches up."""

    def __init__(self, names, required_digits=("thumb", "index")):
        self.indices = digit_indices(names)
        self.required_digits = set(required_digits)
        if (
            "thumb" not in self.required_digits
            or len(self.required_digits) < 2
            or not self.required_digits <= self.indices.keys()
        ):
            raise ValueError("Opposing configured thumb and finger contact groups required")
        self.latched = {}
        self.both_frames = 0
        self.bilateral = False

    def update(self, requested, previous, fingers, sensor_error=None):
        if sensor_error:
            raise RuntimeError("Native contact sensor unavailable during balanced closure")
        target = np.asarray(requested, float).copy()
        observed = self.required_digits.intersection(fingers)
        self.both_frames = self.both_frames + 1 if observed == self.required_digits else 0
        if not self.bilateral and self.both_frames >= 2:
            self.bilateral = True
            for digit in self.required_digits:
                self.latched.setdefault(digit, np.asarray(previous)[self.indices[digit]].copy())
        if not self.bilateral:
            for digit in observed:
                self.latched.setdefault(digit, np.asarray(previous)[self.indices[digit]].copy())
        for digit, anchor in self.latched.items():
            indices = self.indices[digit]
            if self.bilateral or digit == "thumb":
                preload = anchor + np.clip(target[indices] - anchor, -0.06, 0.06)
                target[indices] = np.asarray(previous)[indices] + np.clip(
                    preload - np.asarray(previous)[indices], -0.02, 0.02
                )
            else:
                target[indices] = anchor
        return target


def certified_contact_closure(expert, arm, source, points, normals, report_key, inset_m=0.0):
    """Fit measured-wrist finger targets and check the existing whole-body guard."""
    import json
    from pathlib import Path

    from scripts.dexhands.bench.grasp_gate import GraspFailure
    from scripts.dexhands.bench.pose_plan import array
    from scripts.g1d.hand_pad_geometry import HandPadGeometry

    if not np.isfinite(inset_m) or not 0 <= inset_m <= 0.001:
        raise ValueError("Contact closure inset must stay within one millimeter")
    side = "left" if arm.arm_key.startswith("left") else "right"
    root = Path(__file__).resolve().parents[3] / "Assets/Robots" / expert.model
    contract = json.loads((root / "model_contract.json").read_text())["hands"][side]
    geometry = HandPadGeometry(root / "robot.urdf", contract, tuple(source["contact_digits"][1:]))
    measured = array(arm.key.data.joint_pos[0, list(arm.robot.gripper_joint_indices)])
    proposal = geometry.solve_targets(measured, points + inset_m * normals, normals)
    proposal["inset_m"] = float(inset_m)
    proposal["closure_start_positions_rad"] = np.clip(measured, geometry.lower, geometry.upper).tolist()
    expert.planning_reports[report_key] = proposal
    if max(proposal["endpoint_errors_m"]) > 0.002 or max(proposal["pad_normal_errors_deg"]) > 60:
        raise GraspFailure("measured_contact_closure_targets_unreachable")
    guard = expert.arm_mesh_guard
    start, base_pose = guard.snapshot(arm)
    finish = dict(start)
    finish.update(zip(arm.robot.gripper_joints_name, proposal["positions_rad"]))
    clear, certificate = guard.geometry.certify_segment(
        start,
        finish,
        base_pose,
        side,
        obstacles=guard.scene_obstacles,
        allowed_pairs=guard.scene_allowed_pairs,
        carried=guard.scene_carried,
    )
    proposal["mesh_sweep"] = dict(passed=clear, **certificate)
    if not clear:
        raise GraspFailure("no_source_clear_measured_contact_closure")
    return proposal
