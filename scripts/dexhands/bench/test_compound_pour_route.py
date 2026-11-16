"""Kinematic post-lift orchestration regression; no native physics success credit."""

from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour


class HeldArm:
    def __init__(self, key, point):
        self.arm_key = key
        self.point = np.asarray(point, float)
        self.rotation = Rotation.from_euler("xyz", [10, 20, 30], degrees=True)

    def grasp_point(self):
        return self.point.copy()

    def pose(self):
        return self.point.copy(), self.rotation


def held_route(table):
    expert = OpposedPinchPour.__new__(OpposedPinchPour)
    expert.table_hull = {"hi": np.array([0.5, 0.1, table])}
    bodies = {
        "source_cup": [np.array([-0.12, -0.33, table + 0.1475]), Rotation.from_euler("x", 6, degrees=True)],
        "target_cup": [np.array([0.13, -0.34, table + 0.1125]), Rotation.from_euler("x", 12, degrees=True)],
    }
    source = HeldArm("left", bodies["source_cup"][0] + [0, 0, 0.035])
    receiver = HeldArm("right", bodies["target_cup"][0] + [0, 0, 0.0075])
    expert.arms = [source, receiver]
    labels = {"left": "source_cup", "right": "target_cup"}
    expert.grasp_hand = {arm.arm_key: np.zeros(20) for arm in expert.arms}
    expert.planners = {arm.arm_key: SimpleNamespace(preferred_seeds=[]) for arm in expert.arms}
    expert.planning_reports = {}
    extent = np.array([0.072, 0.072, 0.095])
    corners = np.array([[x, y, z] for x in [-0.036, 0.036] for y in [-0.036, 0.036] for z in [-0.0475, 0.0475]])

    def object_pose(label):
        centre, rotation = bodies[label]
        vertices = centre + rotation.apply(corners)
        return centre.copy(), rotation, extent.copy(), vertices[:, 2].min(), vertices[:, 2].max()

    def measurements():
        rows = {}
        for arm in expert.arms:
            label = labels[arm.arm_key]
            centre, rotation, _, bottom, _ = object_pose(label)
            rows[label] = dict(
                fingers=["thumb", "index"],
                sensor_error=None,
                height=bottom - table,
                relative=arm.rotation.inv().apply(centre - arm.point),
                upright_deg=np.degrees(rotation.magnitude()),
            )
        return rows

    expert.object = object_pose
    expert.telemetry = SimpleNamespace(sample=measurements)
    expert.gate = GraspGate()
    expert.gate.acquired = expert.gate.lifted = set(bodies)
    expert.gate.reference = {label: row["relative"].copy() for label, row in measurements().items()}
    events = []

    def move(arm, point, rotation, hand, frames, phase):
        assert np.isfinite(point).all()
        label = labels[arm.arm_key]
        centre, body_rotation = bodies[label]
        turn = rotation * arm.rotation.inv()
        bodies[label] = [np.asarray(point) + turn.apply(centre - arm.point), turn * body_rotation]
        arm.point, arm.rotation = np.asarray(point), rotation
        expert.phase = phase
        expert.gate.require_pour(measurements())
        events.append(phase)
        yield {"phase": phase}

    expert.move = move
    expert.wait_pose = lambda *args: iter(())
    expert.command = lambda *args: {"phase": expert.phase}
    expert.pour_alignment = dict(
        profile="compound_low_lip_v1",
        receiver_centre_world_m=[0, -0.34, table + 0.142144277],
        receiver_yaw_deg=30,
        lip_clearance_m=0.03,
        lip_clearances_m=[0.03, 0.05, 0.075, 0.1, 0.12, 0.12, 0.12, 0.12],
        lip_outside_start_m=0.05,
        lip_outside_end_m=0.015,
        azimuth_deg=0,
        angles_deg=[0, 15, 30, 45, 60, 75, 82, 85],
        source_spins_deg=[0, 0, -30, -60, -90, -120, -150, -165],
    )
    return expert, bodies, events


@pytest.mark.parametrize("table", [0.715, 0.9])
def test_post_lift_compound_route_uses_measured_table_and_returns_upright(table):
    expert, bodies, events = held_route(table)
    original_rotation = bodies["source_cup"][1]
    actions = list(expert.low_lip_pour())
    assert events[0] == "align_receiver_for_pour"
    assert len([phase for phase in events if phase.startswith("lip_pour_")]) == 8
    assert len([phase for phase in events if phase.startswith("return_upright_")]) == 7
    assert len([row for row in actions if row["phase"] == "pour_hold"]) == 90
    assert len([row for row in actions if row["phase"] == "final_hold"]) == 30
    assert (bodies["source_cup"][1] * original_rotation.inv()).magnitude() < 1e-12
    expert.gate.require_pour(expert.telemetry.sample())


def test_receiver_alignment_cannot_lower_cup_below_original_airborne_gate():
    expert, _, events = held_route(0.9)
    expert.pour_alignment["receiver_centre_world_m"][2] = 0.94
    with pytest.raises(GraspFailure, match="receiver_alignment_would_lose_airborne_clearance"):
        next(expert.low_lip_pour())
    assert events == []
