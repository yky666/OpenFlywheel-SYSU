"""Both registered cloth tools retain their frame and jaw direction contracts."""

import inspect

from scripts.g1d.xense_gripper.cloth_runtime import corner_fold_finish, model


def test_dex1_jaws_open_towards_lower_registered_positions(monkeypatch):
    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d")
    joints = {"right_dex1_finger_joint_1": {"limit": [-0.02, 0.0245]}}
    assert model.mount("right") == "right_dex1_base_link"
    assert model.tcp() == 0.12
    assert model.opening_joints(joints, "right", 1) == {"right_dex1_finger_joint_1": -0.02}
    assert model.is_pad("left_dex1_finger_link_1_tip")


def test_aurora_jaws_open_towards_higher_registered_positions(monkeypatch):
    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d_aurora_lite_ws")
    joints = {"right_aurora_negative_jaw_joint": {"limit": [0, 0.0425]}}
    assert model.mount("right") == "right_aurora_mount_link"
    assert model.opening_joints(joints, "right", 1) == {"right_aurora_negative_jaw_joint": 0.0425}
    assert model.is_pad("left_aurora_positive_gel_link")


def test_first_fold_releases_before_lifting_the_material():
    source = inspect.getsource(corner_fold_finish.actions)
    assert source.index('"first_release"') < source.index('"first_release_lift"')


def test_dex1_startup_certifies_abduction_detour_after_direct_chords_fail(monkeypatch):
    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime import startup_route_guard

    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d")
    calls = []

    def validate(kin, root, values, stages, table, steps):
        calls.append((values, stages, steps))
        return {"passed": len(calls) > 2, "minimum_table_clearance_m": 0.01}

    monkeypatch.setattr(startup_route_guard, "validate", validate)
    initial = {side: np.zeros(7) for side in ("left", "right")}
    goals = {side: np.ones(7) for side in initial}

    def names(side):
        return [side + str(i) for i in range(7)]

    stages, reports = startup_route_guard.choose(None, None, {}, initial, goals, names, 0.7)
    assert len(stages) == 3
    assert stages[0]["left"][1] == 0.45
    assert stages[0]["right"][1] == -0.45
    assert stages[0]["left"][3] == -0.8
    assert calls[-1][0]["left1"] == 0.45
    assert all(call[2] == 120 for call in calls)
    assert all(np.array_equal(stages[-1][side], goals[side]) for side in goals)
    assert reports[-1]["passed"]


def test_second_hover_route_loads_with_package_local_dependencies(monkeypatch, tmp_path):
    import importlib
    from types import SimpleNamespace

    import numpy as np

    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d")
    monkeypatch.setenv("AURORA_CLOTH_PLAN_DIR", str(tmp_path))
    route = importlib.import_module("scripts.g1d.xense_gripper.cloth_runtime.second_corner_hover_route")
    module = importlib.import_module("scripts.g1d.xense_gripper.cloth_runtime.second_fold_corners")
    assert module.actions
    monkeypatch.setattr(route, "solve", lambda kin, side, point, rotation, seed: seed)
    monkeypatch.setattr(route, "joint_frames", lambda kin, current, desired, steps: [dict(current, **desired)])
    monkeypatch.setattr(route, "cartesian_frames", lambda kin, current, targets, rotations, steps: [current])
    guard = SimpleNamespace(validate=lambda *args, **kwargs: {"passed": True})
    monkeypatch.setattr(route, "RobotCollisionGuard", lambda *args: guard)
    kin = SimpleNamespace(
        arm_names=lambda side: [side + str(i) for i in range(7)],
        fk=lambda values: {model.mount(side): np.eye(4) for side in ("left", "right")},
    )
    joints = {side: np.zeros(7) for side in ("left", "right")}
    stages, steps, reports = route.plan(kin, tmp_path, {}, joints, joints, 0.7)
    assert len(stages) == 2 and steps == 180
    assert reports[-1]["passed"]
    assert reports[-1]["descent_targets"]["left"] == [0.12, 0.0, 0.0]


def test_second_hover_tries_left_first_when_right_first_crosses_fingers(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime import second_corner_hover_route as route

    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d")
    monkeypatch.setenv("AURORA_CLOTH_PLAN_DIR", str(tmp_path))
    initial = {side: np.zeros(7) for side in ("left", "right")}
    goals = {side: np.ones(7) for side in initial}
    checks = []

    def validate(commands, **kwargs):
        checks.append(commands)
        return {"passed": len(checks) > 1}

    monkeypatch.setattr(route, "RobotCollisionGuard", lambda *args: SimpleNamespace(validate=validate))
    monkeypatch.setattr(route, "solve", lambda kin, side, point, rotation, seed: seed)
    monkeypatch.setattr(route, "joint_frames", lambda kin, current, desired, steps: [dict(current, **desired)])
    monkeypatch.setattr(route, "cartesian_frames", lambda kin, current, targets, rotations, steps: [current])
    kin = SimpleNamespace(
        arm_names=lambda side: [side + str(i) for i in range(7)],
        fk=lambda values: {model.mount(side): np.eye(4) for side in initial},
    )
    values = {name: 0.0 for side in initial for name in kin.arm_names(side)}
    stages, _, reports = route.plan(kin, tmp_path, values, initial, goals, 0.7)
    assert reports[0]["order"] == ["right", "left"] and not reports[0]["passed"]
    assert reports[-1]["order"] == ["left", "right"] and reports[-1]["passed"]
    assert np.array_equal(stages[0]["left"], goals["left"])
    assert np.array_equal(stages[0]["right"], initial["right"])
    assert len(checks) == 3


def test_second_hover_waypoint_rechecks_all_actual_command_samples(monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime import second_corner_hover_route as route

    def names(side):
        return [side + str(i) for i in range(7)]

    values = {name: 0.0 for side in ("left", "right") for name in names(side)}
    kin = SimpleNamespace(arm_names=names, joints={name: {"limit": [-2, 2]} for name in values})
    checked = []

    def validate(commands, **kwargs):
        checked.append((commands, kwargs))
        return {"passed": len(checked) > 1}

    guard = SimpleNamespace(validate=validate, check=lambda *args, **kwargs: {"passed": True})
    monkeypatch.setattr(
        route, "joint_frames", lambda kin, current, target, count: [dict(current), dict(current, **target)]
    )
    stages, reports = route.detour(kin, guard, values, {side: np.ones(7) for side in ("left", "right")})
    assert len(stages) == 3 and reports[-1]["passed"]
    assert all(options["pair_buffer"] == 0.005 for _, options in checked)
    assert len(checked[-1][0]) == 6
    assert reports[0]["seed"] == 20261117
    assert all(value == 0 for value in values.values())
