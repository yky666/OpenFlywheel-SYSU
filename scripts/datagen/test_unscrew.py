"""Adversarial checks for the source-pitch screw task; no Isaac import required."""

import json
from pathlib import Path

import pytest

from scripts.g1d.unscrew_runtime.judge import Judge
from scripts.g1d.unscrew_runtime.screw_profiles import profile
from scripts.g1d.unscrew_runtime.tabletop_screw import task_spec


def nominal():
    spec = task_spec()
    frame = {}
    for key in spec["required_metrics"]:
        section, name = key.split(".")
        frame.setdefault(section, {})[name] = False
    for key, value in {
        "bottle.held": True,
        "bottle.stabilized": True,
        "bottle.tilt_deg": 0.0,
        "cap.held": True,
        "cap.relative_turns": 2.0,
        "cap.axial_rise_m": 0.0054,
        "cap.thread_disengaged": True,
        "cap.separation_m": 0.04,
        "cap.in_zone": True,
        "cap.released": True,
        "cap.stable": True,
        "mechanism.different_hands": True,
    }.items():
        section, name = key.split(".")
        frame[section][name] = value
    return frame


def evaluate(frame, controls=150):
    judge = Judge(task_spec())
    for i in range(controls):
        judge.update(frame, i)
    return judge


def test_source_protocol_and_full_dwell():
    assert profile()["pitch"] == 0.0027
    assert profile()["release_lift"] == 0.0054
    assert evaluate(nominal()).success
    assert not evaluate(nominal(), controls=20).success


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("mechanism", "different_hands", False),
        ("cap", "relative_turns", 1.99),
        ("cap", "axial_rise_m", 0.005),
        ("cap", "thread_disengaged", False),
        ("cap", "released", False),
        ("cap", "separation_m", 0.029),
        ("cap", "stable", False),
        ("bottle", "tilt_deg", 15.01),
        ("safety", "base_moved", True),
        ("safety", "robot_collision", True),
    ],
)
def test_reject_partial_or_unsafe_completion(section, key, value):
    frame = nominal()
    frame[section][key] = value
    assert not evaluate(frame).success


def test_missing_sensor_and_reset_do_not_keep_success():
    frame = nominal()
    del frame["cap"]["relative_turns"]
    assert evaluate(frame).reason.startswith("missing_telemetry")
    judge = evaluate(nominal())
    assert judge.success
    judge.reset()
    assert not judge.success and judge.stage == 0


def test_user_registration_and_instruction_roles():
    root = Path(__file__).resolve().parents[2]
    base = root / "real2sim/tasks/g1d_bimanual_unscrew"
    reg = json.loads((base / "registration.json").read_text())
    assert reg["objects"][0]["candidates"] == ["Articulation/plastic_bottle/00000"]
    assert "5.4mm" in reg["success"] and "8mm" not in reg["success"]
    ins = json.loads((base / "instructions.json").read_text())
    assert set(ins) == {"en", "zh"}
    assert all(len(v) == 5 and len(set(v)) == 5 for v in ins.values())
    assert all("<bottle>" in x and "<cap_zone>" in x for v in ins.values() for x in v)


def test_floor_support_exception_is_exact_and_does_not_hide_penetration():
    import numpy as np

    from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance

    class Geometry:
        margin = 0.003

        def hull(self, name, vertices):
            v = np.asarray(vertices)
            return dict(name=name, vertices=v, lo=v.min(0), hi=v.max(0))

        def overlap(self, a, b, margin):
            return bool(np.all(a["hi"] + margin >= b["lo"]) and np.all(b["hi"] + margin >= a["lo"]))

    floor = dict(
        name="room/native_instance/Background/Colliders/floor",
        label="room",
        intentional_floor=True,
        vertices=[[-2, -2, -0.1], [2, 2, 0]],
    )
    clearance = RoomClearance(Geometry(), [floor])
    wheel = dict(name="Left_Wheel_Link", lo=np.array([-0.1, -0.1, -0.001]), hi=np.array([0.1, 0.1, 0.2]))
    assert clearance.check([wheel])["passed"]
    assert not clearance.check([{**wheel, "name": "AGV_link"}])["passed"]
    assert not clearance.check([{**wheel, "lo": np.array([-0.1, -0.1, -0.004])}])["passed"]
    wall = RoomClearance(Geometry(), [{**floor, "intentional_floor": False}])
    assert not wall.check([wheel])["passed"]


def test_native_expert_iterator_leaves_camera_capture_to_standard_recorder():
    import ast

    from scripts.g1d.unscrew_runtime.expert import SuspendActions

    tree = ast.parse("def emit(self, action):\n    self.env.take_action(action)\n    self.env.get_obs()\n")
    transform = SuspendActions()
    transformed = ast.fix_missing_locations(transform.visit(tree))
    assert transform.count == 1
    code = ast.unparse(transformed)
    assert "yield action" in code
    assert "get_obs" not in code
    compile(transformed, "expert_iterator_contract", "exec")


def test_bottle_preload_can_relieve_an_overshot_target_from_measured_contacts():
    import numpy as np

    from scripts.g1d.unscrew_runtime.gripper_feedback import preload_opening

    measured = np.array([-0.009, -0.009])
    opening = preload_opening(measured, 0.05, [-0.02, 0.025], -1, [0, 1, 0], preload=0.0001, keep_target=False)
    target = 0.025 - opening * 0.045
    assert abs(target - (-0.0089)) < 1e-10
    assert 0 <= opening <= 1


def test_unscrew_rejects_swapped_hands_and_single_finger_contact():
    from scripts.g1d.unscrew_runtime.tabletop_screw import role_holds

    pairs = [
        (side + "_dex1_finger_link_" + str(i) + "_tip", body)
        for side, body in [("left", "bottle"), ("right", "cap")]
        for i in (1, 2)
    ]
    assert role_holds(pairs) == {"bottle": True, "cap": True}
    assert role_holds(pairs[:-1]) == {"bottle": True, "cap": False}
    swapped = [
        (link.replace("left", "other").replace("right", "left").replace("other", "right"), body) for link, body in pairs
    ]
    assert role_holds(swapped) == {"bottle": False, "cap": False}


def test_thread_travel_uses_native_joint_state_not_free_cap_height():
    import math

    import pytest

    from scripts.g1d.unscrew_runtime.unscrew_audit import reconstruct

    def body(z):
        return {"pose": [0.08, -0.52, z, 1, 0, 0, 0], "linear_velocity": [0, 0, 0], "angular_velocity": [0, 0, 0]}

    raw = {
        "mechanism_profile": "nongfu_original_pitch_v1",
        "bodies": {"bottle": body(0.79425), "slider": body(0.905697), "rotor": body(0.905697), "cap": body(0.905697)},
        "native_screw_joint_positions": {"thread_lift": 0.0054},
        "unwrapped_angle_rad": 4 * math.pi,
        "gripper_pairs": [],
        "release_events": [{"step": 1, "angle_rad": 4 * math.pi, "rise_m": 0.0054}],
        "cap_coupler_enabled": False,
        "zone_pose": [0.24, -0.52, 0.681, 1, 0, 0, 0],
        "finger_positions": [-0.02, -0.02],
        "max_forbidden_impulse": 0,
        "contact_sensor_error": None,
    }
    measured = reconstruct(raw)["cap"]
    assert measured["axial_rise_m"] == 0.0054
    assert abs(measured["pose_axial_rise_m"] - 0.005397) < 1e-9
    raw["bodies"]["cap"]["pose"][2] += 0.1
    assert reconstruct(raw)["cap"]["axial_rise_m"] == 0.0054
    raw["native_screw_joint_positions"]["thread_lift"] = 0.005
    with pytest.raises(ValueError, match="joint/pose"):
        reconstruct(raw)
    raw.pop("native_screw_joint_positions")
    with pytest.raises(ValueError, match="Missing native"):
        reconstruct(raw)


def test_standard_collector_can_resolve_unscrew_episode_interface():
    from scripts.datagen.collect import plugin_name
    from scripts.datagen.plugins import g1d_bimanual_unscrew as plugin
    from scripts.g1d.unscrew_runtime.expert import Episode

    assert plugin_name(plugin.TASK) == plugin.__name__
    assert plugin.Episode is Episode
    assert all(callable(getattr(plugin.Episode, key)) for key in ("actions", "step", "privileged", "summary"))


@pytest.mark.parametrize("reject", [False, True])
def test_replay_uses_passive_observer_and_validates_before_sending_logged_actions(tmp_path, monkeypatch, reject):
    from types import SimpleNamespace

    import h5py
    import numpy as np

    from scripts.datagen import replay

    path = tmp_path / "episode.hdf5"
    with h5py.File(path, "w") as f:
        f["state/arms"] = np.array([[0], [1]], dtype=np.float32)
        f["action/arms"] = np.array([[1], [2]], dtype=np.float32)
    calls = []
    env = SimpleNamespace(step_lim=2, end_flag=[False], success=[True], task_success=[True], value=0)
    env.get_obs = lambda: {"state": {"arm": [env.value]}}

    def take_action(action):
        calls.append("motor")
        env.value = float(action["arm"][0])

    env.take_action = take_action

    class Passive:
        def __init__(self, env):
            self.steps = 0

        def before_action(self, action):
            calls.append("validate")
            if reject:
                raise ValueError("unsafe logged action")

        def step(self):
            self.steps += 1
            return self.steps == 2

        def summary(self):
            return {}

    def forbidden_expert(env):
        raise AssertionError("Replay must not instantiate the action-generating expert")

    monkeypatch.setattr(
        replay.importlib,
        "import_module",
        lambda name: SimpleNamespace(Episode=forbidden_expert, ReplayEpisode=Passive, HOLD=1),
    )
    report = replay.replay_episode(
        env, path, dict(plugin="test_passive", state_keys=["arm"], frames=2, layout_id=0, accepted=True)
    )
    if reject:
        assert calls == ["validate"] and report["replayed_frames"] == 0 and not report["accepted"]
        assert "unsafe logged action" in report["replay_failure"]
    else:
        assert calls == ["validate", "motor", "validate", "motor"]
        assert report["accepted"] and report["max_state_deviation"] == {"arm": 0}


def grasp_frames(angle, count=20, turns=0):
    import math

    def wrist(degrees):
        rad = math.radians(degrees)
        return [0.1 * math.cos(rad), 0, 0.1 * math.sin(rad), 1, 0, 0, 0]

    return [
        dict(
            step=i,
            metrics=dict(
                bottle=dict(held=True),
                cap=dict(held=True, relative_turns=turns),
                raw=dict(arm_joint_velocity=[[0] * 7, [0] * 7]),
            ),
            native_link_poses=dict(
                left_elbow_link=[0, 0, 0, 1, 0, 0, 0],
                right_elbow_link=[0, 0, 0, 1, 0, 0, 0],
                left_wrist_roll_link=wrist(58.5),
                right_wrist_roll_link=wrist(angle),
            ),
        )
        for i in range(count)
    ]


@pytest.mark.parametrize("angle,accepted", [(4.0, True), (6.0, True), (3.9999, False), (6.0001, False)])
def test_initial_cap_grasp_native_angle_boundaries(angle, accepted):
    from scripts.g1d.unscrew_runtime.motion_quality import initial_cap_grasp_quality

    report = initial_cap_grasp_quality(grasp_frames(angle))
    assert report["passed"] is accepted
    assert abs(report["measured_deg"]["left"]["mean"] - 58.5) < 1e-8


def test_physical_success_does_not_replace_native_grasp_quality_or_choose_later_good_frames():
    from scripts.g1d.unscrew_runtime.motion_quality import initial_cap_grasp_quality

    assert evaluate(nominal()).success
    assert not initial_cap_grasp_quality(grasp_frames(8) + grasp_frames(5))["passed"]
    assert not initial_cap_grasp_quality(grasp_frames(5, turns=2))["passed"]


def test_initial_cap_grasp_needs_contiguous_stationary_actual_contact_and_native_poses():
    from scripts.g1d.unscrew_runtime.motion_quality import initial_cap_grasp_quality

    assert not initial_cap_grasp_quality(grasp_frames(5, count=19))["passed"]
    frames = grasp_frames(5)
    frames[10]["metrics"]["cap"]["held"] = False
    assert not initial_cap_grasp_quality(frames)["passed"]
    frames = grasp_frames(5)
    frames[0]["metrics"]["raw"]["arm_joint_velocity"][1][0] = float("nan")
    assert not initial_cap_grasp_quality(frames)["passed"]
    frames = grasp_frames(5)
    del frames[0]["native_link_poses"]["right_wrist_roll_link"]
    assert not initial_cap_grasp_quality(frames)["passed"]


def test_grasp_posture_ik_uses_redundancy_without_changing_tcp_or_exceeding_joint_bounds():
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.g1d.unscrew_runtime.posture_ik import solve_grasp_posture

    names = [f"q{i}" for i in range(7)]

    def poses(joints, base):
        elbow, wrist = np.eye(4), np.eye(4)
        wrist[:3, 3] = [0.1, 0, 0.1 * np.tan(joints["q6"])]
        return {"right_elbow_link": elbow, "right_wrist_roll_link": wrist}

    planner = SimpleNamespace(
        limits=np.array([[-1, 1]] * 7),
        side="right",
        names=names,
        q=dict.fromkeys(names, 0),
        base=None,
        geometry=SimpleNamespace(poses=poses),
        tcp=lambda q: (q[:3], Rotation.from_rotvec(q[3:6])),
    )
    point, rotation = np.array([0.1, -0.2, 0.3]), Rotation.from_rotvec([0.1, 0.2, -0.1])
    q, error = solve_grasp_posture(planner, [0, 0, 0, 0, 0, 0, 0.3], point, rotation, 5)
    assert error < 1e-5
    assert (planner.tcp(q)[1] * rotation.inv()).magnitude() < 1e-5
    assert abs(np.degrees(q[6]) - 5) < 0.01
    assert np.all(q >= -1) and np.all(q <= 1)
    with pytest.raises(ValueError, match="endpoint_unreachable"):
        solve_grasp_posture(planner, q, np.array([2, 0, 0]), rotation, 5)


def test_fast_dex1_entry_clears_right_fingers_before_left_grasp(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch

    import numpy as np

    from scripts.g1d.unscrew_runtime import tabletop_unscrew

    monkeypatch.setenv("DEX1_SPEED_SCALE", "2")
    names = ["right_" + str(i) for i in range(7)]
    robot = SimpleNamespace(asset_name="g1d", ee_link_name="right_dex1_base_link")
    arm = SimpleNamespace(robot=robot, REACH=[0.12, 0, 0], arm_key="right", grip_key="grip")
    controller = SimpleNamespace(
        arms={"right": arm},
        g=None,
        joints=lambda: dict(zip(names, [0] * 7)),
        base=lambda: [0, 0, 0, 1, 0, 0, 0],
        obstacles=lambda: [],
        native_limits={},
        guard=SimpleNamespace(prev_velocity={"right": np.zeros(7)}),
        plans=[],
        out=tmp_path,
        robot=SimpleNamespace(grip={"grip": [1.0]}),
    )
    planner = SimpleNamespace(q=dict(zip(names, [0] * 7)), names=names)
    emitted = []
    controller.emit = lambda *args, **kwargs: emitted.append((args, kwargs))

    def certify(planner, target, **kwargs):
        assert target[1] == -0.45 and target[3] == -0.8
        return {"motor": [target.tolist()], "geometry_certified": True}

    with (
        patch.object(tabletop_unscrew, "TabletopPlanner", return_value=planner),
        patch.object(tabletop_unscrew, "plan_joint_entry", side_effect=certify),
    ):
        tabletop_unscrew.DesktopScrew.dex1_startup_clearance(controller)
    assert emitted[0][0][0] == "right"
    assert emitted[0][0][3] == "right_startup_clearance"
    assert emitted[0][1]["certified"]
    assert controller.plans[0]["geometry_certified"]


def test_fast_dex1_clearance_suspends_through_standard_iterator(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch

    import numpy as np

    from scripts.g1d.unscrew_runtime.expert import adapted

    monkeypatch.setenv("DEX1_SPEED_SCALE", "2")
    module = adapted()
    controller = module.DesktopScrew.__new__(module.DesktopScrew)
    names = ["right_" + str(i) for i in range(7)]
    arm = SimpleNamespace(
        robot=SimpleNamespace(asset_name="g1d", ee_link_name="hand"),
        REACH=[0.12, 0, 0],
        arm_key="right",
        grip_key="grip",
    )
    controller.arms = {"right": arm}
    controller.g = None
    controller.joints = lambda: dict(zip(names, [0.0] * 7))
    controller.base = lambda: [0, 0, 0, 1, 0, 0, 0]
    controller.obstacles = lambda: []
    controller.native_limits = {}
    controller.guard = SimpleNamespace(prev_velocity={"right": np.zeros(7)})
    controller.robot = SimpleNamespace(grip={"grip": [1.0]})
    controller.plans, controller.out = [], tmp_path

    def emit(*args, **kwargs):
        yield {"phase": args[3], "certified": kwargs["certified"]}

    controller.emit = emit
    planner = SimpleNamespace(q=controller.joints(), names=names)
    with (
        patch.object(module, "TabletopPlanner", return_value=planner),
        patch.object(module, "plan_joint_entry", return_value={"motor": [[0.0] * 7], "geometry_certified": True}),
    ):
        actions = list(controller.dex1_startup_clearance())
    assert actions == [{"phase": "right_startup_clearance", "certified": True}]


def test_rrt_rejects_thin_obstacle_before_adding_tree_edge(monkeypatch):
    from types import SimpleNamespace

    import numpy as np
    import pytest

    from scripts.g1d.unscrew_runtime import tabletop_joint_entry as entry

    names = ["right" + str(i) for i in range(7)]
    sweeps = []

    def sweep(*args, **kwargs):
        sweeps.append(args)
        return False, {"kind": "thin_cap_contact"}

    planner = SimpleNamespace(
        q=dict(zip(names, np.zeros(7))),
        names=names,
        limits=np.array([[-1.0, 1.0]] * 7),
        geometry=SimpleNamespace(clear=lambda *args, **kwargs: (True, None), certify_segment=sweep),
        base=[],
        side="right",
        obstacles=[],
        carried=[],
        sigma_min=lambda q: 0.1,
    )

    def blocked(*args, **kwargs):
        raise entry.JointEntryFailure("direct path blocked")

    monkeypatch.setattr(entry, "certify_joint_path", blocked)
    with pytest.raises(entry.JointEntryFailure, match="Finite RRT search exhausted") as failure:
        entry.plan_joint_entry(planner, np.ones(7) * 0.05, allow_rrt=True, max_iterations=1)
    assert "'nodes': [1, 1]" in str(failure.value)
    assert sweeps


def test_cap_posture_searches_both_signs_of_the_same_forearm_angle():
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.g1d.unscrew_runtime.posture_ik import solve_grasp_posture

    names = ["joint" + str(i) for i in range(7)]
    seed = np.zeros(7)
    seed[2] = 0.3

    def poses(joints, base):
        elbow, wrist = np.eye(4), np.eye(4)
        wrist[:3, 3] = [0.3, 0, joints["joint2"]]
        return {"right_elbow_link": elbow, "right_wrist_roll_link": wrist}

    planner = SimpleNamespace(
        side="right",
        names=names,
        q=dict(zip(names, seed)),
        base=[],
        limits=np.array([[-1.0, 1.0]] * 7),
        geometry=SimpleNamespace(poses=poses),
        tcp=lambda q: (q[:3], Rotation.identity()),
    )
    point = np.array([0, 0, -0.3 * np.tan(np.deg2rad(5))])
    q, error = solve_grasp_posture(planner, seed, point, Rotation.identity(), 5)
    assert q[2] < 0 and error < 1e-6
    assert abs(np.rad2deg(np.arctan2(abs(q[2]), 0.3)) - 5) < 0.25


def test_cap_neck_support_tracks_the_held_bottle_without_expanding_its_bounds():
    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.g1d.unscrew_runtime.tabletop_geometry import support_contact_allowed

    vertices = np.array([[-0.01, -0.01, 0.010], [0.01, 0.01, 0.011]])
    support = dict(
        initial_bottom_z=0.010,
        until_bottom_z=0.011,
        initial_center_xy=[0.0, 0.0],
        reference_pose_wxyz=[0, 0, 0, 1, 0, 0, 0],
    )
    rotation = Rotation.from_euler("y", 0.01)
    pose = np.r_[[0.001, 0.0, 0.0013], rotation.as_quat()[[3, 0, 1, 2]]]
    moved = dict(vertices=rotation.apply(vertices) + pose[:3])
    assert not support_contact_allowed(moved, support)
    assert support_contact_allowed(moved, support, pose)
    for offset in ([0.003, 0, 0], [0, 0, -0.001], [0, 0, 0.002]):
        invalid = dict(vertices=rotation.apply(vertices + offset) + pose[:3])
        assert not support_contact_allowed(invalid, support, pose)
    assert support_contact_allowed(dict(vertices=vertices), support)
    assert not support_contact_allowed(dict(vertices=vertices), None)


def test_pure_joint_free_entry_preserves_motor_and_geometry_certification():
    import ast

    source = Path(__file__).resolve().parents[1] / "g1d/unscrew_runtime/tabletop_unscrew.py"
    tree = ast.parse(source.read_text())
    entry = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "free_approach")
    planners = [
        node
        for node in ast.walk(entry)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"plan_joint_entry", "certify_joint_path"}
    ]
    assert len(planners) == 3
    for call in planners:
        options = {item.arg: item.value for item in call.keywords}
        assert ast.literal_eval(options["require_nonsingular"]) is False
        assert "previous_velocity" in options
    assert any(isinstance(node, ast.Attribute) and node.attr == "emit" for node in ast.walk(entry))


@pytest.mark.parametrize("asset,expected", [("g1d", 0.0015), ("g1d_aurora_lite_ws", 0.0006)])
def test_dex1_bottle_pressure_preserves_other_registered_bodies(asset, expected):
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    import numpy as np

    from scripts.g1d.unscrew_runtime import tabletop_unscrew as native

    expert = native.DesktopScrew.__new__(native.DesktopScrew)
    robot = SimpleNamespace(
        asset_name=asset,
        gripper_joint_indices=[0, 1],
        gripper_scale=[0, 1],
        gripper_move={"sign": 1, "mimic": [None, 1, 0]},
    )
    expert.arms = {"left": SimpleNamespace(robot=robot, arm_key="arm", grip_key="grip")}
    expert.robot = SimpleNamespace(grip={"grip": [0.1]}, hold={"arm": np.zeros(7)})
    expert.key = SimpleNamespace(data=SimpleNamespace(joint_pos=np.zeros((1, 2))))
    expert.t = SimpleNamespace(frames=[{"metrics": {"bottle": {"held": True}}}])
    expert.motion_profile = {"bottle_preload_m": 0.0006, "dex1_bottle_preload_m": 0.0015}
    expert.emit = Mock()
    expert.grip = Mock(side_effect=RuntimeError("test before pressure dispatch"))
    with patch.object(native, "preload_opening", return_value=0.09) as preload:
        with pytest.raises(RuntimeError, match="test before pressure dispatch"):
            expert.close("left", "bottle", fast=True)
    assert preload.call_args.kwargs["preload"] == expected


def test_recovered_body_entry_uses_a_joint_certificate():
    import ast

    source = Path(__file__).resolve().parents[1] / "g1d/unscrew_runtime/tabletop_unscrew.py"
    tree = ast.parse(source.read_text())
    handler = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ExceptHandler) and "left_entry_recovery.json" in ast.unparse(node)
    )
    calls = [
        node
        for node in ast.walk(handler)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"move", "free_approach"}
    ]
    assert len(calls) == 2 and all(call.func.attr == "free_approach" for call in calls)
    assert ast.literal_eval(calls[-1].args[3]) == "left_grasp_entry"


def test_near_thread_end_selects_finishing_motion_without_relaxing_native_success():
    from scripts.g1d.unscrew_runtime.tabletop_unscrew import near_thread_end

    assert not near_thread_end(1.98)
    assert near_thread_end(1.996284) and near_thread_end(2.0)
    frame = nominal()
    frame["cap"]["relative_turns"] = 1.996284
    assert not evaluate(frame).success
