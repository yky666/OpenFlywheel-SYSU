from types import SimpleNamespace
import unittest

from scripts.g1d.bounded_cup_expert import Safety


class CupRoleContactTests(unittest.TestCase):
    def observer(self, contacts):
        observer = Safety.__new__(Safety)
        observer.assignment = {"source_cup": "left", "target_cup": "right"}
        observer.contact_paths = {"source_cup": "/source", "target_cup": "/target"}
        observer.finger_prefixes = {
            side: tuple(f"{side}_dex1_finger_link_{index}" for index in (1, 2)) for side in ("left", "right")
        }
        observer.contacts = SimpleNamespace(
            phone_path="/source",
            box_path="/target",
            active={i: dict(actor0=link, actor1=body) for i, (link, body) in enumerate(contacts)},
        )
        return observer

    def test_two_fingers_must_belong_to_assigned_hand_and_body(self):
        observer = self.observer(
            [("/left_dex1_finger_link_1_tip", "/source"), ("/right_dex1_finger_link_2_tip", "/source")]
        )
        self.assertFalse(observer.held("source_cup"))
        observer = self.observer(
            [("/left_dex1_finger_link_1_tip", "/source"), ("/left_dex1_finger_link_2_tip", "/target")]
        )
        self.assertFalse(observer.held("source_cup"))

    def test_distinct_real_bilateral_contacts_pass_both_roles(self):
        observer = self.observer(
            [
                (f"/{side}_dex1_finger_link_{index}_tip", body)
                for side, body in [("left", "/source"), ("right", "/target")]
                for index in [1, 2]
            ]
        )
        self.assertTrue(observer.held("source_cup"))
        self.assertTrue(observer.held("target_cup"))

    def test_release_of_one_finger_invalidates_hold(self):
        observer = self.observer([("/left_dex1_finger_link_1_tip", "/source")])
        self.assertFalse(observer.held("source_cup"))


def test_school_dex1_backoff_preserves_side_wall_pinch_height():
    import ast
    import inspect
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.g1d.bounded_cup_expert import actions

    tree = ast.parse(inspect.getsource(actions))
    definition = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "clear_palm_grasp"
    )
    hand = Rotation.from_euler("y", 35, degrees=True)
    point = np.array([0.0, 0.0, 0.8])
    for scene, body, preserve in [
        ("real_scene4_school", "g1d", True),
        ("real_scene1_office", "g1d", False),
        ("real_scene4_school", "g1d_aurora_lite_ws", False),
    ]:
        safety = SimpleNamespace(
            world={"platform_scene": scene},
            robot=SimpleNamespace(arms=[SimpleNamespace(robot=SimpleNamespace(asset_name=body))]),
        )
        demo = SimpleNamespace(cup_grasp=lambda *args, **kwargs: (point.copy(), hand, 1.0, 0.04, 0.9))
        namespace = {"safety": safety, "demo": demo}
        exec(
            compile(ast.fix_missing_locations(ast.Module(body=[definition], type_ignores=[])), "<cup-grasp>", "exec"),
            namespace,
        )
        result = namespace["clear_palm_grasp"](label="source_cup")[0]
        assert result[0] < point[0]
        if preserve:
            assert np.isclose(result[2], point[2])
        else:
            assert result[2] > point[2]


def test_phone_release_support_is_confined_to_verified_box_floor(monkeypatch):
    import numpy as np

    from scripts.datagen import original_phone_geometry

    observer = Safety.__new__(Safety)
    observer.env = SimpleNamespace(task_name="g1d_put_phone_into_the_box")
    observer.robot = SimpleNamespace(arms=[SimpleNamespace(robot=SimpleNamespace(asset_name="g1d"))])
    observer.assignment = {"phone": "right"}
    observer.held = lambda label: True
    observer.tool_links, observer.previous = {"right": "hand"}, {}
    observer.root_pose = lambda: [0, 0, 0, 1, 0, 0, 0]
    observer.pose = lambda label: [0, 0, 0, 1, 0, 0, 0]
    observer.geometry = SimpleNamespace(
        poses=lambda *args: {"hand": np.eye(4)}, margin=0.003, overlap=lambda *args: True
    )
    obstacles = [
        dict(
            name="phone/hull",
            label="phone",
            vertices=np.array([[0, 0, 0.003], [0.01, 0.01, 0.01]]),
            lo=np.array([0, 0, 0.003]),
            hi=np.array([0.01, 0.01, 0.01]),
        ),
        dict(name="box/collision/hull_00", label="box", hi=np.array([1, 1, 0])),
        dict(name="box/collision/hull_01", label="box", hi=np.array([1, 1, 0])),
    ]
    observer.obstacles = lambda: obstacles
    metrics = dict(inside=True, box_tilt_degrees=0.0, floor_gap_m=0.003)
    monkeypatch.setattr(original_phone_geometry, "geometry_metrics", lambda *args: metrics)
    _, carried = observer.planning_geometry()
    assert set(carried[0]["support_contacts"]) == {"box/collision/hull_00"}
    metrics["inside"] = False
    assert observer.planning_geometry()[1][0]["support_contacts"] == {}
    metrics.update(inside=True, floor_gap_m=-0.001)
    assert observer.planning_geometry()[1][0]["support_contacts"] == {}


def test_global_cup_waypoint_recovery_cannot_move_a_held_object():
    import pytest

    from scripts.g1d.bounded_cup_expert import unheld_waypoint_plan

    safety = SimpleNamespace(
        assignment={"source_cup": "left", "target_cup": "right"}, held=lambda label: label == "source_cup"
    )
    with pytest.raises(RuntimeError, match="both cups to be unheld"):
        unheld_waypoint_plan(None, safety)


def test_native_cup_expert_keeps_the_registered_roll_range():
    import ast
    import inspect
    from types import SimpleNamespace

    from scripts.g1d.bounded_cup_expert import actions

    source = ast.parse(inspect.getsource(actions))
    limits = [node.value for node in ast.walk(source) if isinstance(node, ast.keyword) and node.arg == "C2C_TILT"]
    assert len(limits) == 1
    sentinel = object()
    expression = ast.Expression(body=limits[0])
    assert (
        eval(compile(expression, "native_cup_roll_range", "eval"), {"demo": SimpleNamespace(C2C_TILT=sentinel)})
        is sentinel
    )


def test_hardware_cup_constructor_uses_registered_wrist_bounds(monkeypatch):
    import ast
    import os
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "g1d/bounded_cup_expert.py"
    tree = ast.parse(source.read_text())
    node = next(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "DrivingArm")

    class Base:
        def __init__(self, asset):
            self.robot = SimpleNamespace(asset_name=asset)

    scope = dict(ContinuousArm=Base, os=os, driving_arms=[])
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), scope)
    monkeypatch.setenv("DEX1_HARDWARE_LIMITS", "1")
    assert scope["DrivingArm"]("g1d").wrist_caps is None
    assert scope["DrivingArm"]("g1d_aurora_lite_ws").wrist_caps == (1.2, 1.1)
    monkeypatch.delenv("DEX1_HARDWARE_LIMITS")
    assert scope["DrivingArm"]("g1d").wrist_caps == (1.2, 1.1)


def test_cup_failure_finishes_iterator_with_explicit_failed_prefix(tmp_path, monkeypatch):
    import json
    import sys
    from unittest.mock import Mock

    import pytest

    from scripts.g1d import bounded_cup_expert as native

    monkeypatch.setitem(
        sys.modules,
        "carb",
        SimpleNamespace(settings=SimpleNamespace(get_settings=lambda: SimpleNamespace(set_bool=lambda *args: None))),
    )
    layout = SimpleNamespace(
        get_instance_name=lambda index, label: label,
        get_scene_object=lambda index, label: SimpleNamespace(usd_prim_path="/" + label),
    )
    env = SimpleNamespace(
        scene_manager=SimpleNamespace(layout_manager=layout),
        cup_contacts=object(),
        take_action_cnt=[0],
        success=[True],
        end_flag=[False],
        step_lim=100,
    )
    safety = SimpleNamespace(
        robot=SimpleNamespace(arms=[SimpleNamespace(robot=SimpleNamespace(asset_name="g1d"))]),
        world={"platform_scene": "real_scene1_office"},
        base=[0, -0.73, 0],
        check=lambda action: action,
        observe=Mock(),
    )
    action = {"arm": [0.0] * 7}

    def expert(*args, **kwargs):
        yield action
        raise RuntimeError("native planning failure")

    monkeypatch.setattr(native, "Safety", lambda *args: safety)
    monkeypatch.setattr(native, "retimed_expert", lambda namespace: expert)
    monkeypatch.setattr(native.tempfile, "mkdtemp", lambda **kwargs: str(tmp_path))
    iterator = native.actions(env)
    assert next(iterator) == action
    env.take_action_cnt[0] += 1
    with pytest.raises(StopIteration):
        next(iterator)
    assert env.success == [False] and env.end_flag == [True]
    assert "native planning failure" in env.cup_expert_failure
    report = json.loads((tmp_path / "expert_report.json").read_text())
    assert report["executed_controls"] == 1 and report["expert_failure"] == env.cup_expert_failure
