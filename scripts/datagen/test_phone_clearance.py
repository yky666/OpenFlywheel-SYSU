"""Phone clearance retries are planning-only and never hide an executed failure."""

import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


def method():
    path = Path(__file__).with_name("original_phone_expert.py")
    tree = ast.parse(path.read_text())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "clearance_move")
    namespace = {"np": np}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    return namespace["clearance_move"]


def test_clearance_rejects_unreachable_hover_before_native_dispatch():
    calls, reports = [], []
    env = SimpleNamespace(take_action_cnt=[0])

    def move(point, *args, **kwargs):
        calls.append(point[2])
        if point[2] > 0.11:
            raise ValueError("unreachable endpoint")
        yield "native-action"

    fake = SimpleNamespace(env=env, move=move, report=lambda **kw: reports.append(kw))
    actions = method()(fake, np.zeros(3), None, 10, "approach", (0.12, 0.10))
    assert next(actions) == "native-action"
    env.take_action_cnt[0] += 1
    assert list(actions) == []
    assert calls == [0.12, 0.10]
    assert reports[-1]["clearance_proposals"][-1]["admitted"]


def test_clearance_never_retries_after_a_dispatched_native_action():
    calls = []
    env = SimpleNamespace(take_action_cnt=[0])

    def move(point, *args, **kwargs):
        calls.append(point[2])
        yield "native-action"
        raise ValueError("measured endpoint failed")

    fake = SimpleNamespace(env=env, move=move, report=lambda **kw: None)
    actions = method()(fake, np.zeros(3), None, 10, "approach", (0.12, 0.10))
    assert next(actions) == "native-action"
    env.take_action_cnt[0] += 1
    with pytest.raises(ValueError, match="measured endpoint"):
        next(actions)
    assert calls == [0.12]


@pytest.mark.parametrize("phase", ["transfer", "withdraw_clearance", "pinch_hover_shift"])
@pytest.mark.parametrize("nominal_reachable", [True, False])
def test_offset_phone_transfer_certifies_carried_payload_in_joint_space(monkeypatch, phase, nominal_reachable):
    from types import SimpleNamespace
    from unittest.mock import patch

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.datagen.original_phone_expert import Expert
    from scripts.g1d.folder_runtime import prepare
    from scripts.g1d.unscrew_runtime import tabletop_joint_entry, tabletop_planner

    monkeypatch.setenv("ORIGINAL_PHONE_PINCH_OFFSET_M", "-0.05")
    names = ["right_joint_" + str(i) for i in range(7)]
    bounds = np.array([[-2.0, 2.0]] * 7)
    key = SimpleNamespace(joint_names=names, data=SimpleNamespace(soft_joint_pos_limits=bounds[None]))
    arm = SimpleNamespace(
        key=key,
        robot=SimpleNamespace(ee_link_name="right_hand"),
        REACH=[0.12, 0, 0],
        arm_key="right",
        grip_key="grip",
        grasp_point=lambda: np.zeros(3),
        pose=lambda: (np.zeros(3), Rotation.identity()),
    )
    carried = [{"name": "phone", "vertices_local": [[0, 0, 0]]}]
    allowed = [("right_finger", "phone")]
    expert = Expert.__new__(Expert)
    expert.arm, expert.grip = arm, 0.5
    expert.limit = SimpleNamespace(lim={"right": bounds})
    expert.safety = SimpleNamespace(
        geometry=SimpleNamespace(clear=lambda *args, **kwargs: (True, None)),
        previous=dict(zip(names, [0.0] * 7)),
        allowed=allowed,
        root_pose=lambda: [0, 0, 0, 1, 0, 0, 0],
        planning_geometry=lambda: ([], carried),
        guard=SimpleNamespace(prev_velocity={"right": np.zeros(7)}),
    )
    expert.robot = SimpleNamespace(hold={"right": np.zeros(7)}, grip={"grip": [0.5]})
    expert.report = lambda **kwargs: None

    def emit(action):
        yield action

    expert.emit = emit
    planner = SimpleNamespace(
        limits=bounds.copy(),
        names=names,
        q=expert.safety.previous,
        br=Rotation.identity(),
        bp=np.zeros(3),
        tcp_reach=0.12,
        chain=SimpleNamespace(solve=lambda *args, **kwargs: (np.zeros(7), 0.0 if nominal_reachable else 0.01)),
        geometry=expert.safety.geometry,
        tcp=lambda target: (np.zeros(3), Rotation.identity()),
    )
    with (
        patch.object(tabletop_planner, "TabletopPlanner", return_value=planner) as constructor,
        patch.object(prepare, "alternate_entry_endpoint", return_value=np.zeros(7)) as alternate,
        patch.object(
            tabletop_joint_entry, "plan_joint_entry", return_value={"motor": [[0.0] * 7], "geometry_certified": True}
        ) as certify,
    ):
        actions = list(expert.move(np.zeros(3), Rotation.identity(), 150, phase))
    assert len(actions) == 1
    assert alternate.called == (not nominal_reachable)
    assert constructor.call_args.kwargs["carried"] is carried
    assert certify.call_args.kwargs["allowed_pairs"] is allowed
    assert certify.call_args.kwargs["allow_rrt"]


def test_cartesian_plan_certifies_deceleration_into_stationary_hold():
    from scipy.spatial.transform import Rotation

    from scripts.g1d.unscrew_runtime.tabletop_planner import TabletopPlanner

    planner = TabletopPlanner.__new__(TabletopPlanner)
    planner.q, planner.names = {"joint": 0.0}, ["joint"]
    planner.br, planner.bp = Rotation.identity(), np.zeros(3)
    planner.prev_velocity = np.zeros(1)
    planner.hz, planner.velocity, planner.acceleration = 30, 1.0, 4.0
    planner.limits, planner.tcp_reach = np.array([[-2.0, 2.0]]), 0.12
    planner.side, planner.base, planner.obstacles, planner.carried = "right", [], [], []
    planner.tcp = lambda q: (np.array([q[0], 0.0, 0.0]), Rotation.identity())
    planner.sigma_min = lambda q: 0.1
    planner.chain = SimpleNamespace(solve=lambda seed, point, rotation, *args, **kwargs: (point[:1].copy(), 0.0))
    result = planner.plan([(np.array([0.1, 0.0, 0.0]), Rotation.identity(), 30)], certify=False)
    motor = np.asarray(result["motor"])
    assert np.array_equal(motor[-1], motor[-2])
    velocity = np.diff(np.vstack([[0.0], motor, motor[-1]]), axis=0) * 30
    assert np.max(np.abs(np.diff(np.vstack([[0.0], velocity]), axis=0) * 30)) <= 4.0
    assert np.array_equal(planner.prev_velocity, np.zeros(1))


def test_native_audit_uses_recorded_scale_and_legacy_default():
    from scripts.datagen.native_motion_audit import recorded_motion_limits

    assert recorded_motion_limits({}) == (1.2, 4.0)
    assert recorded_motion_limits({"requested_physical_speed_scale": 2.5}) == (3.0, 25.0)
    for value in [0, 2.6, float("nan"), float("inf")]:
        with pytest.raises(AssertionError):
            recorded_motion_limits({"requested_physical_speed_scale": value})


def test_hardware_mode_preserves_native_shoulder_range_and_mesh_dispatch(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET

    from scripts.g1d.unscrew_runtime import tabletop_planner as motion

    root = ET.Element("robot")
    for side in ("left", "right"):
        for suffix in (
            "shoulder_pitch",
            "shoulder_roll",
            "shoulder_yaw",
            "elbow",
            "wrist_roll",
            "wrist_pitch",
            "wrist_yaw",
        ):
            joint = ET.SubElement(root, "joint", name=side + "_" + suffix + "_joint")
            ET.SubElement(joint, "limit", lower="-1", upper="1", velocity="5")
    urdf = tmp_path / "g1d_dex1.urdf"
    ET.ElementTree(root).write(urdf)
    geometry = SimpleNamespace(urdf=urdf, poses=lambda *args: {"torso_link": np.eye(4)})
    monkeypatch.setattr(motion, "Chain", lambda *args: None)
    monkeypatch.setenv("DEX1_SPEED_SCALE", "1")
    monkeypatch.delenv("DEX1_HARDWARE_LIMITS", raising=False)
    legacy = motion.TabletopPlanner(geometry, {}, [0, 0, 0, 1, 0, 0, 0], "right")
    assert legacy.limits[1, 1] == -0.15
    monkeypatch.setenv("DEX1_HARDWARE_LIMITS", "1")
    for side in ("left", "right"):
        native = motion.TabletopPlanner(geometry, {}, [0, 0, 0, 1, 0, 0, 0], side)
        assert np.allclose(native.limits[1], [-0.975, 0.975])
        assert native.geometry is geometry
