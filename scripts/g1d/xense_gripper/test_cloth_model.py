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


def test_cloth_cartesian_dispatch_retimes_its_joint_rate_cap(monkeypatch):
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.g1d.xense_gripper.cloth_runtime import corner_motion

    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d")

    def names(side):
        return [side + str(i) for i in range(7)]

    initial = {name: 0.0 for side in ("left", "right") for name in names(side)}
    kin = SimpleNamespace(
        DEFAULT={}, arm_names=names, fk=lambda values: {model.mount(side): np.eye(4) for side in ("left", "right")}
    )
    monkeypatch.setattr(
        corner_motion, "solve", lambda kin, side, point, rotation, seed: np.r_[point[0] - 0.12, np.zeros(6)]
    )
    lengths = []
    for scale in [1, 2]:
        monkeypatch.setenv("DEX1_SPEED_SCALE", str(scale))
        frames = corner_motion.cartesian_frames(
            kin,
            initial,
            {side: np.array([1.12, 0, 0]) for side in ("left", "right")},
            {side: Rotation.identity() for side in ("left", "right")},
            12,
        )
        lengths.append(len(frames))
        commands = np.array([0.0] + [frame["left0"] for frame in frames])
        assert np.max(np.abs(np.diff(commands))) * 30 <= 0.7 * scale + 1e-8
    assert lengths == [44, 22]


def test_second_fold_ik_uses_the_same_commanded_body_as_cad_validation():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np

    path = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    tree = ast.parse(path.read_text())
    function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "solve")
    weights = []

    def solve(*args, continuity_weight=0.0):
        weights.append(continuity_weight)
        return np.zeros(7), 0.0, 0.0

    kin = SimpleNamespace(DEFAULT={"Yaw_Joint": 0.549}, solve=solve)
    left = object()
    planned = {"Yaw_Joint": 0.55, "torso_Joint": -0.3}
    namespace = {"kin": kin, "left": left, "planned_body": planned, "rotations": {left: None}}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
    namespace["solve"](left, np.zeros(3), np.zeros(7))
    assert kin.DEFAULT == planned
    namespace["solve"](left, np.zeros(3), np.zeros(7), continuity=0.001)
    assert weights == [0.0, 0.001]


def test_dex1_scene_contact_override_preserves_other_body_priors(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    import xml.etree.ElementTree as ET

    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime import prepare

    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d_aurora_lite_ws")
    urdf = tmp_path / "robot.urdf"
    urdf.write_text("<robot/>")

    def geometry(robot):
        dex = robot.asset_name == "g1d"
        mounts = {side + ("_dex1_base_link" if dex else "_aurora_mount_link"): np.eye(4) for side in ["left", "right"]}
        colliders = []
        for side in ["left", "right"]:
            body = side + ("_dex1_finger_link_1_tip" if dex else "_aurora_positive_gel_link")
            mounts[body] = np.eye(4)
            colliders.append((body, 0, np.array([[0.14, -0.01, -0.01], [0.15, 0.01, 0.01]]), np.zeros((1, 4))))
        return SimpleNamespace(root=ET.Element("robot"), urdf=urdf, colliders=colliders, poses=lambda *args: mounts)

    monkeypatch.setattr(prepare, "source_geometry", geometry)
    prepare.prepare("g1d", tmp_path / "dex", "g1d")
    prepare.prepare("g1d", tmp_path / "aurora", "g1d_aurora_lite_ws")
    dex = json.loads((tmp_path / "dex/scene_profile.json").read_text())["second_corner"]
    aurora = json.loads((tmp_path / "aurora/scene_profile.json").read_text())["second_corner"]
    assert dex["tool_pitch_deg"] == 35 and dex["right_tool_yaw_deg"] == 150
    assert dex["minimum_patch_span_m"] == 0.003 and dex["right_table_clearance_m"] == 0.0005
    assert dex["ik_seeds"]["left"] == aurora["ik_seeds"]["left"]
    assert aurora["tool_pitch_deg"] == 70 and "right_tool_yaw_deg" not in aurora


def test_fold_retreat_waits_for_measured_jaw_opening():
    from pathlib import Path
    from types import SimpleNamespace

    import pytest

    from scripts.g1d.xense_gripper.cloth_runtime.corner_fold_finish import wait_for_open

    step = [0]
    positions = [0.71, 0.80, 0.90, 0.97, 0.99]
    env = SimpleNamespace(
        grasp=SimpleNamespace(hands=[0, 1], _openness=lambda hand: [positions[min(step[0], len(positions) - 1)]])
    )

    def hold(count, opening, phase):
        step[0] += 1
        yield {"opening": opening, "phase": phase}

    commands = list(wait_for_open(env, hold, "second_release"))
    assert len(commands) == 4 and all(row["phase"] == "second_release" for row in commands)
    assert list(wait_for_open(env, hold, "first_release")) == []
    env.grasp._openness = lambda hand: [0.70]
    with pytest.raises(RuntimeError, match="Actual grippers did not reach the release opening"):
        list(wait_for_open(env, hold, "first_release"))
    directory = Path(__file__).with_name("cloth_runtime")
    source = (directory / "second_fold_corners.py").read_text()
    assert "release_grip = yield from release_open(" in source
    assert "target=release_grip, increment=release_increment" in source


def test_release_open_limits_jaw_speed_and_waits_for_actual_opening():
    from types import SimpleNamespace

    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime.corner_fold_finish import release_open

    arms = [object(), object()]
    commands = []
    hands = [{"index": index, "scale": (0.0112, 0.0332, 1)} for index in range(2)]
    initial = [0.05, 0.12]
    measured = initial.copy()
    access = SimpleNamespace(hands=hands, _openness=lambda hand: [measured[hand["index"]]])
    env = SimpleNamespace(grasp=access)

    def hold(count, opening, phase):
        targets = [opening[arm] for arm in arms] if isinstance(opening, dict) else [opening] * 2
        for _ in range(count):
            commands.append(targets)
            for index, goal in enumerate(targets):
                measured[index] += np.clip(goal - measured[index], -0.03, 0.03)
            yield {"opening": targets, "phase": phase}

    result = list(release_open(env, hold, "second_release", arms))
    speeds = np.diff(np.vstack([initial, commands]), axis=0) * 0.022 * 30
    assert np.all(speeds >= -1e-12) and np.max(speeds) <= 0.04
    assert min(measured) >= 0.98 and commands[-1] == [1.0, 1.0]
    assert all(command["phase"] == "second_release" for command in result)


def test_vertical_retreat_clears_the_observed_stack_height():
    from scripts.g1d.xense_gripper.cloth_runtime.gripper_envelope import GripperEnvelope

    envelope = GripperEnvelope.__new__(GripperEnvelope)
    envelope.table = 0.7
    envelope.clearance = 0.001
    envelope.floor = lambda opening: 0.73
    height = envelope.clearance_height(0.72)
    relative_bottom = envelope.table + envelope.clearance - envelope.floor(1.0)
    assert abs(height + relative_bottom - 0.725) < 1e-12
    assert abs(envelope.clearance_height(0.74) - height - 0.02) < 1e-12


def test_partial_release_stops_before_full_opening_and_retains_speed_bound():
    from types import SimpleNamespace

    import numpy as np
    import pytest

    from scripts.g1d.xense_gripper.cloth_runtime.corner_fold_finish import release_open

    arms = [object(), object()]
    initial = np.array([0.03, 0.05])
    measured = initial.copy()
    hands = [{"index": index, "scale": (-0.02, 0.0245)} for index in range(2)]
    env = SimpleNamespace(grasp=SimpleNamespace(hands=hands, _openness=lambda hand: [measured[hand["index"]]]))
    commands = []

    def hold(count, opening, phase):
        targets = [opening[arm] for arm in arms] if isinstance(opening, dict) else [opening] * 2
        for _ in range(count):
            measured[:] += np.clip(np.asarray(targets) - measured, -0.01, 0.01)
            commands.append(targets)
            yield targets

    list(release_open(env, hold, "second_release", arms, target=0.12))
    assert np.allclose(measured, 0.12)
    assert np.max(commands) <= 0.12
    assert np.min(measured - initial) > 0.025
    velocities = np.diff(np.vstack([initial, commands]), axis=0) * 0.0445 * 30
    assert np.max(velocities) <= 0.04
    for target in [0.01, 1.1, float("nan")]:
        with pytest.raises(ValueError, match="Release target"):
            list(release_open(env, hold, "second_release", arms, target=target))


def test_second_corner_terminal_clearance_preserves_earlier_arc(monkeypatch):
    from types import SimpleNamespace

    import numpy as np
    import pytest
    from scipy.spatial.transform import Rotation

    from scripts.g1d.xense_gripper.cloth_runtime import corner_motion

    monkeypatch.setattr(corner_motion, "speed_scale", lambda: 1.0)
    monkeypatch.setattr(corner_motion, "solve", lambda kin, side, point, rotation, seed: np.asarray(point))
    initial = {"left0": 0.15, "left1": -0.4, "left2": 0.78, "right0": 0.15, "right1": -0.3, "right2": 0.78}
    initial.update(Yaw_Joint=0.55, torso_Joint=-0.3)
    kin = SimpleNamespace(DEFAULT={}, arm_names=lambda side: [side + str(axis) for axis in range(3)])
    arguments = dict(
        kinematics=kin,
        initial=initial,
        starts={"left": np.array([0.15, -0.4, 0.78]), "right": np.array([0.15, -0.3, 0.78])},
        offsets={side: np.zeros(3) for side in ("left", "right")},
        radii={side: 0.15 for side in ("left", "right")},
        center=np.array([0.0, 0.0, 0.75]),
        rotations={side: Rotation.identity() for side in ("left", "right")},
        envelopes={side: SimpleNamespace(floor=lambda opening: 0.75) for side in ("left", "right")},
        openings={side: 0.04 for side in ("left", "right")},
        moving_sign=1,
        table=0.75,
        placement_floor_m=0.008,
        yaw_amplitude=0.3,
    )
    original, _ = corner_motion.corner_arc_frames(**arguments)
    continuous, _ = corner_motion.corner_arc_frames(**arguments, preserve_start=True)
    for side in ("left", "right"):
        assert continuous[0][side + "2"] >= initial[side + "2"]
        for axis in range(3):
            assert continuous[-1][side + str(axis)] == pytest.approx(original[-1][side + str(axis)])
    raised, _ = corner_motion.corner_arc_frames(**arguments, terminal_clearance_m=0.01)
    assert len(original) == len(raised) == 360
    assert original[:270] == raised[:270]
    for old, new in zip(original, raised):
        for side in ("left", "right"):
            assert old[side + "0"] == new[side + "0"]
            assert old[side + "1"] == new[side + "1"]
            assert new[side + "2"] >= old[side + "2"] - 1e-12
    for side in ("left", "right"):
        assert raised[-1][side + "2"] - original[-1][side + "2"] == pytest.approx(0.01)
    recovered, _ = corner_motion.corner_arc_frames(**arguments, terminal_right_y_recovery_m=0.008)
    assert len(recovered) == len(original)
    assert recovered[:270] == original[:270]
    for old, new in zip(original, recovered):
        for key in old:
            if key != "right1":
                assert new[key] == old[key]
        assert -0.008 - 1e-12 <= new["right1"] - old["right1"] <= 1e-12
    assert recovered[-1]["right1"] - original[-1]["right1"] == pytest.approx(-0.008)
    for value in [-0.01, float("nan"), float("inf")]:
        with pytest.raises(ValueError, match="Terminal corner recovery"):
            corner_motion.corner_arc_frames(**arguments, terminal_right_y_recovery_m=value)
    for value in [-0.01, float("nan"), float("inf")]:
        with pytest.raises(ValueError, match="Terminal cloth clearance"):
            corner_motion.corner_arc_frames(**arguments, terminal_clearance_m=value)


def test_corner_arc_retains_measured_start_without_changing_final_fold():
    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime.corner_motion import corner_arc_point

    start = np.array([0.1471006, -0.3941219, 0.7615156])
    arguments = dict(
        start=start,
        center=np.array([-0.0001574, 0, 0.749]),
        radius=0.145,
        axis=0,
        moving_sign=1,
        table=0.749,
        floor=0.757,
    )
    np.testing.assert_array_equal(corner_arc_point(**arguments, angle=0, preserve_start=True), start)
    first = corner_arc_point(**arguments, angle=1e-6, preserve_start=True)
    assert first[2] >= start[2] and np.linalg.norm(first - start) < 1e-6
    np.testing.assert_array_equal(
        corner_arc_point(**arguments, angle=np.pi, preserve_start=True),
        corner_arc_point(**arguments, angle=np.pi),
    )
    assert corner_arc_point(**arguments, angle=0)[2] < start[2] - 0.004


def test_release_increment_moves_unequal_grasps_by_the_same_amount():
    from types import SimpleNamespace

    import numpy as np
    import pytest

    from scripts.g1d.xense_gripper.cloth_runtime.corner_fold_finish import release_open

    arms = ["left", "right"]
    measured = {"left": 0.02, "right": 0.064}
    env = SimpleNamespace(
        grasp=SimpleNamespace(
            hands=[{"side": side, "scale": [0, 0.0445]} for side in arms],
            _openness=lambda hand: [measured[hand["side"]]],
        )
    )
    rows = []

    def hold(steps, grip, phase):
        for _ in range(steps):
            measured.update(grip)
            rows.append([grip[side] for side in arms])
            yield grip

    generator = release_open(env, hold, "second_release", arms, increment=0.04)
    while True:
        try:
            next(generator)
        except StopIteration as result:
            targets = result.value
            break
    deltas = np.asarray(rows) - [0.02, 0.064]
    np.testing.assert_allclose(deltas[:, 0], deltas[:, 1], atol=1e-15)
    assert targets == pytest.approx({"left": 0.06, "right": 0.104})
    assert max(np.diff(np.vstack([[0.02, 0.064], rows]), axis=0).ravel()) * 0.0445 * 30 <= 0.04
    for value in [0, -0.01, float("nan")]:
        with pytest.raises(ValueError, match="Release increment"):
            list(release_open(env, hold, "second_release", arms, increment=value))


def test_wait_for_open_checks_distinct_targets_for_both_hands():
    from types import SimpleNamespace

    import pytest

    from scripts.g1d.xense_gripper.cloth_runtime.corner_fold_finish import wait_for_open

    measured = [0.06, 0.08]
    env = SimpleNamespace(grasp=SimpleNamespace(hands=[0, 1], _openness=lambda hand: [measured[hand]]))
    targets = {"left": 0.06, "right": 0.104}

    def hold(steps, target, phase):
        for _ in range(steps):
            measured[1] += 0.01
            yield target

    assert len(list(wait_for_open(env, hold, "second_release", targets))) == 2
    with pytest.raises(ValueError, match="every measured hand"):
        list(wait_for_open(env, hold, "second_release", {"left": 0.06}))


def test_second_fold_spreads_the_acquired_far_corner_before_planning_the_arc():
    import ast
    from pathlib import Path

    import numpy as np
    import pytest

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    action = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "actions"
    )
    start = next(
        index
        for index, node in enumerate(action.body)
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "spread"
    )
    block = action.body[start : start + 3]
    function = ast.FunctionDef(
        name="spread",
        args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=block,
        decorator_list=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))

    class Arm:
        def __init__(self, point):
            self.point = np.asarray(point)

        def grasp_point(self):
            return self.point

    left, right = Arm([0.14, -0.42, 0.90]), Arm([0.14, -0.34, 0.87])
    arms = [left, right]
    calls = []

    def path(targets, steps, grip, phase):
        calls.append((targets, steps, grip, phase))
        yield phase

    scope = dict(
        np=np,
        config={},
        arms=arms,
        right=right,
        closed=0.015,
        path=path,
        check_pose=lambda targets, phase: calls.append(phase),
    )
    exec(compile(module, str(source), "exec"), scope)
    assert list(scope["spread"]()) == []
    scope["config"] = {"post_capture_spread_m": 0.015}
    assert list(scope["spread"]()) == ["second_capture_lift"]
    targets, steps, opening, phase = calls[0]
    np.testing.assert_array_equal(targets[left], left.grasp_point())
    np.testing.assert_allclose(targets[right], right.grasp_point() + [0, 0.015, 0])
    assert steps == 45 and opening == 0.015 and phase == "second_capture_lift"
    assert calls[1] == "capture_spread"
    assert right.grasp_point()[1] == -0.34
    for invalid in [-0.001, np.nan, np.inf]:
        scope["config"] = {"post_capture_spread_m": invalid}
        with pytest.raises(ValueError, match="finite and nonnegative"):
            list(scope["spread"]())


def test_shenzhen_separates_both_released_hands_before_full_opening():
    import json
    from pathlib import Path

    directory = Path(__file__).with_name("cloth_runtime")
    source = (directory / "second_fold_corners.py").read_text()
    begin = source.index('clear_spread = float(config.get("clear_open_spread_m"')
    opening = source.index('yield from release_open(env, release_callback(), "second_clear_open"')
    block = source[begin:opening]
    assert "clear_targets[left][1] -= clear_spread" in block
    assert "clear_targets[right][1] += clear_spread" in block
    assert 'yield from path(clear_targets, 60, release_grip, "second_retreat")' in block
    assert 'check_pose(clear_targets, "clear_open_separation")' in block
    prior = json.loads((directory / "scene_priors.json").read_text())["g1d_shenzhen_lab"]["dex1_second_corner"]
    assert prior["release_opening"] == 0.12 and prior["clear_open_spread_m"] == 0.01


def test_first_fold_terminal_clearance_changes_only_the_final_quarter(monkeypatch):
    from itertools import islice
    from types import SimpleNamespace

    import numpy as np
    import pytest
    from scipy.spatial.transform import Rotation

    rest = np.array([[-0.14, -0.14, 0], [0.14, -0.14, 0]])
    now = rest + [0, 0, 0.702]
    access = SimpleNamespace(cpu=lambda: SimpleNamespace(numpy=lambda: now))
    env = SimpleNamespace(grasp=SimpleNamespace(nodes=lambda index: access, held_nodes=lambda index: [[0], [1]]))

    class Arm:
        def __init__(self, side, index):
            self.arm_key = side
            self.index = index

        def grasp_point(self):
            return now[self.index].copy()

        def q(self):
            return np.zeros(7)

    arms = [Arm("left", 0), Arm("right", 1)]
    monkeypatch.setattr(
        corner_fold_finish, "GripperEnvelope", lambda *args, **kwargs: SimpleNamespace(floor=lambda opening: 0.701)
    )
    configuration = {}
    monkeypatch.setattr(corner_fold_finish, "profile", lambda: configuration)

    def path(targets, count, grip, phase, offsets=None):
        yield np.array([targets[arm] for arm in arms])

    def arc():
        return list(
            islice(
                corner_fold_finish.actions(
                    env,
                    None,
                    arms,
                    {arm: Rotation.identity() for arm in arms},
                    [0, 0, 0.7],
                    0.7,
                    rest,
                    path,
                    None,
                    0.015,
                    None,
                    None,
                    None,
                ),
                60,
            )
        )

    baseline = np.array(arc())
    configuration["first_corner_terminal_clearance_m"] = 0.006
    raised = np.array(arc())
    np.testing.assert_array_equal(raised[:45], baseline[:45])
    np.testing.assert_array_equal(raised[:, :, :2], baseline[:, :, :2])
    np.testing.assert_allclose(raised[-1, :, 2] - baseline[-1, :, 2], 0.006)
    assert np.all(np.diff((raised - baseline)[:, :, 2], axis=0) >= -1e-12)
    for invalid in [-0.001, np.nan, np.inf]:
        configuration["first_corner_terminal_clearance_m"] = invalid
        with pytest.raises(ValueError, match="finite and nonnegative"):
            arc()

    configuration.clear()
    configuration["first_corner_arc_height_m"] = 0.14
    lifted = np.array(arc())
    np.testing.assert_array_equal(lifted[:, :, :2], baseline[:, :, :2])
    np.testing.assert_allclose(lifted[-1], baseline[-1], atol=1e-15)
    np.testing.assert_allclose(lifted[29, :, 2] - baseline[29, :, 2], 0.04)
    for invalid in [0, -0.01, 0.21, np.nan, np.inf]:
        configuration["first_corner_arc_height_m"] = invalid
        with pytest.raises(ValueError, match="arc height"):
            arc()


def test_contact_sampling_preserves_qualified_boundaries_and_restores_lost_layers():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np

    source = Path(__file__).with_name("cloth_runtime") / "contact_kinematic_grasp.py"
    tree = ast.parse(source.read_text())
    helper = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "sample_contact_patches"
    )
    scope = dict(torch=SimpleNamespace(cat=np.concatenate, unique=np.unique, argmin=np.argmin, argmax=np.argmax))
    exec(compile(ast.Module(body=[helper], type_ignores=[]), str(source), "exec"), scope)
    sample = scope["sample_contact_patches"]
    available = np.arange(62)
    rest_y = np.r_[np.full(58, -0.015), np.full(4, 0.015)]
    np.testing.assert_array_equal(sample([available], rest_y, True)[0], available)
    np.testing.assert_array_equal(sample([available], rest_y, False)[0], available[::5][:12])

    # Recorded Counter contact groups retain the exact accepted 13/4 boundary.
    negative = np.array(
        [
            25299,
            25538,
            25539,
            25540,
            25778,
            25779,
            25780,
            25781,
            26020,
            26021,
            26022,
            26260,
            26261,
            26262,
            26263,
            26501,
            26502,
            26503,
            26504,
            26743,
            26744,
            26986,
        ]
    )
    positive = np.array([33495, 33496, 33736, 33977])
    rest_y = (np.arange(58081) // 241 - 120) * 0.00125
    sampled = sample([negative, positive], rest_y, True)
    np.testing.assert_array_equal(sampled[0], np.r_[negative[:12], negative[-1]])
    np.testing.assert_array_equal(sampled[1], positive)
    assert [int(np.sum(rest_y[np.concatenate(sampled)] * sign > 0.008)) for sign in [-1, 1]] == [13, 4]
    full = sample([negative, positive], rest_y, True, retain_full=True)
    np.testing.assert_array_equal(full[0], negative)
    np.testing.assert_array_equal(full[1], positive)
    np.testing.assert_array_equal(sample([negative], rest_y, False, retain_full=True)[0], negative[::1][:12])


def test_two_layer_capture_requires_the_actual_retained_nodes_to_match_data_qa():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np

    source = Path(__file__).with_name("cloth_runtime") / "contact_kinematic_grasp.py"
    tree = ast.parse(source.read_text())
    update = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "update")
    assignment = next(
        node
        for node in ast.walk(update)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "independent_counts"
    )
    condition = next(
        node
        for node in ast.walk(update)
        if isinstance(node, ast.If)
        and any(isinstance(part, ast.Name) and part.id == "independent_counts" for part in ast.walk(node.test))
    )
    guard = [assignment, condition]
    marker = ast.parse("accepted.append(True)").body
    wrapper = ast.For(
        target=ast.Name(id="iteration", ctx=ast.Store()),
        iter=ast.List(elts=[ast.Constant(0)], ctx=ast.Load()),
        body=guard + marker,
        orelse=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[]))
    for require_layers, lower_nodes, expected in [(True, 4, [True]), (True, 1, []), (False, 1, [True])]:
        rest_y = np.r_[np.full(25, -0.015), np.full(lower_nodes, 0.015)]
        scope = dict(
            self=SimpleNamespace(rest_y=rest_y),
            ids=np.arange(len(rest_y)),
            require_layers=require_layers,
            attempt={},
            accepted=[],
        )
        exec(compile(module, str(source), "exec"), scope)
        assert scope["accepted"] == expected
        if not expected:
            assert scope["attempt"]["reason"] == "retained_layer_area"
            assert scope["attempt"]["retained_independent_layer_counts"] == [25, 1]


def test_second_approach_reuses_the_checked_joint_branch_in_reverse():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    tree = ast.parse(source.read_text())
    branch = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Call)
        and any(isinstance(arg, ast.Constant) and arg.value == "reuse_verified_approach" for arg in node.test.args)
    )
    wrapper = ast.FunctionDef(
        name="run_branch",
        args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=[branch],
        decorator_list=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[]))

    import numpy as np

    class Arm:
        arm_key = "left_arm_joint_state"

    arm = Arm()
    points = [np.array([index, index + 1]) for index in range(21)]
    calls = []

    def joint_path(targets, steps, grip, phase):
        calls.append((targets[arm], steps, grip, phase))
        yield phase

    def path(targets, steps, grip, phase):
        yield "direct"

    scope = dict(
        config={"reuse_verified_approach": True},
        plan={},
        save=lambda: None,
        approach_joints={arm: points},
        arms=[arm],
        joint_path=joint_path,
        path=path,
        approach={},
        pre_pinch={arm: 0.18},
    )
    exec(compile(module, str(source), "exec"), scope)
    assert list(scope["run_branch"]()) == ["second_approach"] * 21
    for index, call in enumerate(calls):
        np.testing.assert_array_equal(call[0], points[20 - index])
        assert call[1] == (60 if index == 0 else 3)
        assert call[2] == {arm: 0.18}
    scope["config"] = {}
    assert list(scope["run_branch"]()) == ["direct"]


def test_first_fold_clearance_is_applied_only_to_the_registered_dex1_body():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("cloth_runtime") / "prepare.py"
    tree = ast.parse(source.read_text())
    prepare = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "prepare")
    index = next(
        index
        for index, node in enumerate(prepare.body)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "first_clearance"
    )
    module = ast.fix_missing_locations(ast.Module(body=prepare.body[index : index + 2], type_ignores=[]))
    for asset in ["g1d", "g1d_aurora_lite_ws"]:
        profile = {"dex1_first_corner_terminal_clearance_m": 0.006}
        exec(compile(module, str(source), "exec"), dict(profile=profile, robot_asset=asset))
        assert "dex1_first_corner_terminal_clearance_m" not in profile
        assert profile == ({"first_corner_terminal_clearance_m": 0.006} if asset == "g1d" else {})
    profile = {}
    exec(compile(module, str(source), "exec"), dict(profile=profile, robot_asset="g1d"))
    assert profile == {}


def test_second_corner_hover_refresh_reobserves_before_rebuilding_descent():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np
    import pytest

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    action = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "actions"
    )
    block = next(
        node for node in action.body if isinstance(node, ast.If) and "refresh_pickup_at_hover" in ast.unparse(node.test)
    )
    function = ast.parse("def refresh(approach_joints, plan):\n    pass").body[0]
    function.body = [block, ast.Return(ast.Name(id="approach_joints", ctx=ast.Load()))]
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))

    class Arm:
        def __init__(self, key):
            self.arm_key = key

    left, right = arms = [Arm("left"), Arm("right")]
    latest = np.array([[0.15, -0.42, 0.76], [0.15, -0.30, 0.762]])
    selected = []
    calls = []

    def select_pair(rest, observed, faces, near, far, span, near_x, far_x):
        selected.append((observed.copy(), near.copy(), far.copy()))
        return observed[0].copy(), observed[1].copy(), {"new": "left"}, {"new": "right"}, []

    def joint_path(goals, count, grip, phase):
        calls.append((goals, phase))
        yield phase

    def hold(count, grip, phase):
        yield phase

    scope = dict(
        np=np,
        config={},
        stagger_height=0,
        arms=arms,
        left=left,
        right=right,
        env=SimpleNamespace(
            grasp=SimpleNamespace(
                nodes=lambda index: SimpleNamespace(cpu=lambda: SimpleNamespace(numpy=lambda: latest))
            )
        ),
        rest=np.array([[0.15, -0.15, 0], [0.15, 0.15, 0]]),
        faces=[],
        corner_x=0.1475,
        far_corner_x=0.1475,
        required_span=0.003,
        select_pair=select_pair,
        pickup_for=lambda points, reports: (points, {"fresh": True}),
        envelopes={arm: SimpleNamespace(y_min=[-0.01], y_max=[0.01]) for arm in arms},
        solve=lambda arm, point, seed: point.copy(),
        save=lambda: None,
        pre_pinch={left: 0.18, right: 0.18},
        joint_path=joint_path,
        hold=hold,
        check_pose=lambda points, phase: calls.append((points, phase)),
    )
    exec(compile(module, str(source), "exec"), scope)
    original = {arm: [np.zeros(3)] for arm in arms}
    plan = {"grasp_patches": {"old": True}}
    assert list(scope["refresh"](original, plan)) == []
    assert plan == {"grasp_patches": {"old": True}} and not selected
    scope["config"] = {"refresh_pickup_at_hover": True}
    assert list(scope["refresh"](original, plan)) == ["second_pickup_refresh", "second_pickup_refresh_settle"]
    np.testing.assert_array_equal(selected[0][0], latest)
    assert selected[0][1][1] == pytest.approx(-0.40)
    assert selected[0][2][1] == pytest.approx(-0.31)
    assert plan["initial_grasp_patches"] == {"old": True}
    assert plan["pickup_refreshed_at_hover"] and plan["pickup_heights"]["fresh"]
    assert plan["grasp_patches"] == {"left": {"new": "left"}, "right": {"new": "right"}}
    for index, arm in enumerate(arms):
        np.testing.assert_allclose(calls[0][0][arm], latest[index] + [0, 0, 0.06])
        np.testing.assert_allclose(calls[1][0][arm], latest[index] + [0, 0, 0.06])
    scope["stagger_height"] = 0.03
    with pytest.raises(ValueError, match="both hands above"):
        list(scope["refresh"](original, plan))


def test_released_observation_preserves_default_and_physical_duration():
    import ast
    from pathlib import Path

    import numpy as np
    import pytest

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    action = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "actions"
    )
    statements = action.body[-4:-1]
    module = ast.fix_missing_locations(ast.Module(body=statements, type_ignores=[]))
    for scale in [1.0, 2.0, 2.5]:
        for duration in [0.0, 6.0, 6.01]:
            scope = dict(config={"released_observation_seconds": duration}, np=np, speed_scale=lambda: scale)
            exec(compile(module, str(source), "exec"), scope)
            steps = scope["observation_steps"]
            if duration == 0:
                assert steps == 90
            else:
                assert np.ceil(steps / scale) / 30 >= duration
    for duration in [-1, np.inf, np.nan]:
        with pytest.raises(ValueError, match="finite and nonnegative"):
            exec(
                compile(module, str(source), "exec"),
                dict(config={"released_observation_seconds": duration}, np=np, speed_scale=lambda: 2.5),
            )


def test_explicit_release_observation_cannot_pass_on_early_success():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    source = Path(__file__).with_name("cloth_expert.py")
    episode = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "eval_one_episode"
    )
    attempt = next(node for node in episode.body if isinstance(node, ast.Try))
    assignments = [
        node
        for node in attempt.finalbody
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id in {"released_frames", "observation_complete", "successful"}
            for target in node.targets
        )
    ]
    module = ast.fix_missing_locations(ast.Module(body=assignments, type_ignores=[]))
    for required, recorded_frames, end_flag, replay, failure, expected in [
        (0, 30, True, None, None, True),
        (0, 30, False, object(), None, True),
        (180, 30, True, None, None, False),
        (180, 179, False, None, None, False),
        (180, 180, False, None, None, True),
        (180, 180, False, None, "interrupted", False),
    ]:
        scope = dict(
            phases=["second_place"] * 60 + ["released"] * recorded_frames,
            required_release_frames=required,
            recorded=replay,
            failure=failure,
            env=SimpleNamespace(end_flag=[end_flag], success=[True], fold_hold=30),
        )
        exec(compile(module, str(source), "exec"), scope)
        assert scope["successful"] is expected


def test_release_compensation_keeps_the_inner_dex1_finger_fixed(monkeypatch):
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    action = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "actions"
    )
    factory = next(
        node for node in action.body if isinstance(node, ast.FunctionDef) and node.name == "release_callback"
    )
    module = ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[]))

    class Arm:
        def __init__(self, point):
            self.point = np.array(point)

        def grasp_point(self):
            return self.point.copy()

        def q(self):
            return np.zeros(7)

    arms = [Arm([-0.15, 0.0, 0.8]), Arm([-0.15, 0.15, 0.8])]
    rotations = dict(
        zip(
            arms,
            [
                Rotation.from_euler("y", 90, degrees=True) * Rotation.from_euler("x", 90, degrees=True),
                Rotation.from_euler("z", 150, degrees=True) * Rotation.from_euler("y", 35, degrees=True),
            ],
        )
    )
    starts = [0.02, 0.06]
    hands = [dict(scale=[0.0245, -0.02], opening=value) for value in starts]

    def joint_path(goals, steps, grip, phase):
        yield dict(goals=goals, steps=steps, grip=grip, phase=phase)

    hold = object()
    scope = dict(
        config={},
        model=model,
        arms=arms,
        env=SimpleNamespace(grasp=SimpleNamespace(hands=hands, _openness=lambda hand: [hand["opening"]])),
        rotations=rotations,
        last_commanded=None,
        solve=lambda arm, point, seed, continuity=0.0: point,
        joint_path=joint_path,
        hold=hold,
    )
    exec(compile(module, str(source), "exec"), scope)
    assert scope["release_callback"]() is hold
    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d")
    scope["config"] = {"compensate_release_opening": True}
    exec(compile(module, str(source), "exec"), scope)
    callback = scope["release_callback"]()
    for opening in [0.1, 0.5, 1.0, 1.0]:
        grip = {arm: opening for arm in arms}
        (row,) = callback(1, grip, "second_release")
        assert row["grip"] is grip and row["phase"] == "second_release"
        for arm, start in zip(arms, starts):
            inner_finger_motion = rotations[arm].apply([0.0, 0.0445 * (opening - start), 0.0])
            np.testing.assert_allclose(row["goals"][arm] + inner_finger_motion, arm.point, atol=1e-12)
            assert row["goals"][arm][2] == arm.point[2]
    for arm, hand in zip(arms, hands):
        arm.point += [0.01, -0.01, 0.1]
        hand["opening"] = 0.12
    callback = scope["release_callback"]()
    grip = {arm: 1.0 for arm in arms}
    (row,) = callback(1, grip, "second_clear_open")
    for arm in arms:
        inner_finger_motion = rotations[arm].apply([0.0, 0.0445 * 0.88, 0.0])
        np.testing.assert_allclose(row["goals"][arm] + inner_finger_motion, arm.point, atol=1e-12)
    monkeypatch.setenv("CLOTH_ROBOT_ASSET", "g1d_aurora_lite_ws")
    import pytest

    with pytest.raises(ValueError, match="symmetric Dex1"):
        scope["release_callback"]()


def test_terminal_material_validation_rejects_unfolding_after_latched_success():
    import numpy as np

    from scripts.g1d.xense_gripper.cloth_runtime.replay import released_state

    x, y = np.meshgrid(np.linspace(-0.15, 0.15, 11), np.linspace(-0.15, 0.15, 11))
    rest = np.c_[x.ravel(), y.ravel(), np.zeros(x.size)]
    folded = np.c_[-np.abs(rest[:, 0]), np.abs(rest[:, 1]), np.full(len(rest), 0.004)]
    frames = [folded] * 180
    phases = ["released"] * len(frames)
    held = [[0, 0]] * len(frames)
    metrics, valid = released_state(rest, frames, phases, held, (-1, 1))
    assert valid == 30 and metrics["p95_target_error_m"] < 1e-12
    metrics, valid = released_state(rest, frames[:-1] + [rest], phases, held, (-1, 1))
    assert valid == 0 and metrics["p95_target_error_m"] > 0.03
    _, valid = released_state(rest, [rest] + [folded] * 15, phases[:16], held[:16], (-1, 1))
    assert valid == 15
    _, valid = released_state(rest, frames, phases, held[:-1] + [[1, 0]], (-1, 1))
    assert valid == 0
    assert released_state(rest, [], [], [], (-1, 1)) == ({}, 0)


def test_release_retreat_lift_preserves_the_table_clearance_floor():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np
    import pytest

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    action = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "actions"
    )
    begin = next(
        i
        for i, node in enumerate(action.body)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "retreat_lift"
    )
    module = ast.fix_missing_locations(ast.Module(body=action.body[begin : begin + 3], type_ignores=[]))
    arms = ["left", "right"]
    for lift, expected in [(0.0, [0.81, 0.9]), (0.08, [0.88, 0.98])]:
        retreat = dict(left=np.array([0.0, 0.0, 0.8]), right=np.array([0.0, 0.0, 0.9]))
        scope = dict(
            config={"minimum_retreat_lift_m": lift},
            np=np,
            arms=arms,
            retreat=retreat,
            envelopes={arm: SimpleNamespace(clearance_height=lambda surface: 0.81) for arm in arms},
            surface_top=0.78,
        )
        exec(compile(module, str(source), "exec"), scope)
        np.testing.assert_allclose([retreat[arm][2] for arm in arms], expected)
    for lift in [-0.01, np.nan, np.inf]:
        with pytest.raises(ValueError, match="finite and nonnegative"):
            exec(compile(module, str(source), "exec"), dict(config={"minimum_retreat_lift_m": lift}, np=np))


def test_second_place_minimum_dwell_retains_physical_duration_when_sped_up():
    import ast
    from pathlib import Path

    import numpy as np
    import pytest

    source = Path(__file__).with_name("cloth_runtime") / "second_fold_corners.py"
    function = next(
        node
        for node in ast.parse(source.read_text()).body
        if isinstance(node, ast.FunctionDef) and node.name == "place_hold_steps"
    )
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
    for scale in [1.0, 2.0, 2.5]:
        scope = dict(np=np, speed_scale=lambda: scale)
        exec(compile(module, str(source), "exec"), scope)
        steps = scope["place_hold_steps"]
        assert steps({}) == 60
        assert steps({"minimum_place_hold_seconds": 0}) == 60
        for seconds in [1.1, 2.0, 5.0]:
            actual_seconds = np.ceil(steps({"minimum_place_hold_seconds": seconds}) / scale) / 30
            assert actual_seconds >= seconds
        for invalid in [-1, 5.1, np.nan, np.inf]:
            with pytest.raises(ValueError, match="Placement hold"):
                steps({"minimum_place_hold_seconds": invalid})
