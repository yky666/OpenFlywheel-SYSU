from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET

import numpy as np

from scripts.datagen.original_phone_expert import preloaded_opening
from scripts.g1d.bounded_cup_expert import Safety
from scripts.g1d.five_scene_tasks import SCENES, scene_spec
from scripts.g1d.unscrew_runtime.tabletop_planner import TabletopPlanner


def test_phone_preload_closes_both_supported_parallel_jaw_conventions():
    dex = SimpleNamespace(gripper_scale=(-0.02, 0.0245), gripper_move={"sign": -1})
    aurora = SimpleNamespace(gripper_scale=(0.0, 0.0425), gripper_move={"sign": 1})
    assert abs(preloaded_opening([0.002, 0.002], dex) - (0.0245 - 0.0035) / 0.0445) < 1e-12
    assert abs(preloaded_opening([0.036, 0.036], aurora) - 0.0345 / 0.0425) < 1e-12
    assert preloaded_opening([0, 0], aurora) == 0


def test_native_phone_hold_uses_the_assigned_aurora_gel_pair():
    safety = Safety.__new__(Safety)
    safety.assignment = {"phone": "right"}
    safety.contact_paths = {"phone": "/phone"}
    safety.finger_prefixes = {"right": ("right_aurora_positive_gel_link", "right_aurora_negative_gel_link")}
    active = {
        index: dict(actor0="/robot/" + name, actor1="/phone")
        for index, name in enumerate(safety.finger_prefixes["right"])
    }
    safety.contacts = SimpleNamespace(active=active)
    assert safety.held("phone")
    active[1]["actor1"] = "/box"
    assert not safety.held("phone")


def test_tabletop_planner_preserves_default_tool_and_accepts_registered_aurora_tcp():
    root = Path(__file__).resolve().parents[3]
    geometry = SimpleNamespace(
        urdf=root / "real2sim/robot/g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf",
        poses=lambda joints, base: {"torso_link": np.eye(4)},
    )
    with patch("scripts.g1d.unscrew_runtime.tabletop_planner.Chain") as chain:
        chain.return_value.fk.return_value = np.eye(4)
        original = TabletopPlanner(geometry, {}, [0, 0, 0, 1, 0, 0, 0], "right")
        assert chain.call_args.args[2] == "right_dex1_base_link"
        np.testing.assert_allclose(original.tcp(np.zeros(7))[0], [0.12, 0, 0])
        aurora = TabletopPlanner(
            geometry, {}, [0, 0, 0, 1, 0, 0, 0], "right", tool_link="right_aurora_mount_link", tcp_reach=0.146276923397
        )
        assert chain.call_args.args[2] == "right_aurora_mount_link"
        np.testing.assert_allclose(aurora.tcp(np.zeros(7))[0], [0.146276923397, 0, 0])


def test_aurora_scene_aliases_retain_registered_room_geometry_and_table_height():
    for scene in SCENES:
        original, aurora = scene_spec(scene), scene_spec("aurora30_" + scene)
        assert aurora["canonical_env_cfg"] == scene
        for key in ["scene", "room", "room_pos", "object_shift", "table_top_m"]:
            assert aurora[key] == original[key]


def test_parallel_tool_binding_retains_dex_asset_and_selects_aurora_asset():
    from scripts.g1d.unscrew_runtime.robot import finger_prefixes, registered_urdf

    dex = registered_urdf(SimpleNamespace(asset_name="g1d"))
    aurora = registered_urdf(SimpleNamespace(asset_name="g1d_aurora_lite_ws"))
    assert dex.as_posix().endswith("Robots/g1d/g1d_dex1.urdf")
    assert aurora.as_posix().endswith("Robots/g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf")
    assert finger_prefixes("g1d", "right") == ("right_dex1_finger_link_1", "right_dex1_finger_link_2")
    assert finger_prefixes("g1d_aurora_lite_ws", "right") == (
        "right_aurora_positive_gel_link",
        "right_aurora_negative_gel_link",
    )


def test_folder_reads_aurora_jaw_axis_from_the_registered_joint(tmp_path):
    from scripts.g1d.folder_runtime.alignment import joint_closing_axis

    urdf = tmp_path / "robot.urdf"
    urdf.write_text(
        '<robot><joint name="right_aurora_positive_jaw_joint" type="prismatic">'
        '<parent link="right_aurora_main_body_link"/><origin rpy="0 0 1.5707963267948966"/>'
        '<axis xyz="1 0 0"/></joint></robot>'
    )
    parent, axis = joint_closing_axis(urdf)
    assert parent == "right_aurora_main_body_link"
    np.testing.assert_allclose(axis, [0, 1, 0], atol=1e-12)


def test_screw_uses_bilateral_gels_from_the_assigned_hands():
    from scripts.g1d.unscrew_runtime.tabletop_screw import role_holds

    pairs = [
        (f"/{side}_aurora_{pad}_gel_link", body)
        for body, side in [("bottle", "left"), ("cap", "right")]
        for pad in ("positive", "negative")
    ]
    assert role_holds(pairs, "g1d_aurora_lite_ws") == dict(bottle=True, cap=True)
    pairs[-1] = ("/left_aurora_negative_gel_link", "cap")
    assert not role_holds(pairs, "g1d_aurora_lite_ws")["cap"]


def test_screw_physical_opening_is_converted_for_each_registered_gripper():
    from scripts.g1d import scripted_demo as demo
    from scripts.g1d.unscrew_runtime.robot import opening_for_gap

    assert opening_for_gap(SimpleNamespace(asset_name="g1d_aurora_lite_ws"), 0.085) == 1
    assert abs(opening_for_gap(SimpleNamespace(asset_name="g1d_aurora_lite_ws"), 0.065) - 0.065 / 0.085) < 1e-12
    assert (
        abs(opening_for_gap(SimpleNamespace(asset_name="g1d"), 0.065) - (0.065 - demo.PAD_CLOSED) / demo.PAD_TRAVEL)
        < 1e-12
    )


def test_tactile_bottle_and_cap_follow_independent_native_bodies():
    from scripts.g1d.xense_gripper.native_recording import NativeTactileRecorder
    from scripts.g1d.xense_gripper.source_expert import native_body_sources

    transforms = np.array([[0, 0, 0.7, 0, 0, 0, 1], [0, 0, 0.9, 0, 0, 0, 1]])
    obj = SimpleNamespace(
        names=["bottle", "cap"],
        usd_prim_path="/bottle_articulation",
        body_view=SimpleNamespace(get_transforms=lambda: transforms),
    )
    recorder = NativeTactileRecorder.__new__(NativeTactileRecorder)
    recorder.object_sources = native_body_sources(obj, ("bottle", "cap"))
    assert recorder.object_sources["cap"]["actor_path"] == "/bottle_articulation/cap"
    transforms[1, 2] += 0.1
    np.testing.assert_allclose(recorder.object_pose("cap"), [0, 0, 1.0, 1, 0, 0, 0])
    np.testing.assert_allclose(recorder.object_pose("bottle"), [0, 0, 0.7, 1, 0, 0, 0])


def test_aurora_precontact_motion_keeps_contact_verification_required_for_task_credit(tmp_path):
    from scripts.g1d.unscrew_runtime.telemetry import RawTelemetry

    class Judge:
        stage = 0
        success = terminal = False
        failure = None

        def update(self, frame, step):
            pass

        def fail(self, reason):
            self.failure = reason

        def result(self):
            return {}

    telemetry = RawTelemetry.__new__(RawTelemetry)
    telemetry.env = SimpleNamespace(take_action_cnt=[101], rsr_contacts=SimpleNamespace(seen=False), success=[False])
    telemetry.robot = SimpleNamespace(arms=[SimpleNamespace(robot=SimpleNamespace(asset_name="g1d_aurora_lite_ws"))])
    telemetry.judge = Judge()
    telemetry.last, telemetry.frames = -1, []
    telemetry.stream = tmp_path / "trace.jsonl"
    telemetry.measure = lambda: {}
    telemetry.update()
    assert telemetry.judge.failure is None
    telemetry.judge.stage = 1
    telemetry.env.take_action_cnt[0] += 1
    telemetry.update()
    assert telemetry.judge.failure == "contact_sensor_unverified"


def test_grasp_sensor_clearance_is_limited_to_assigned_gel_object_pairs():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    geometry.margin = 0.003
    geometry.grasp_sensor_margin = 0.0001
    sensor = "right_aurora_positive_sensor_link"
    gel = "right_aurora_positive_gel_link"
    geometry.grasp_sensor_gels = {sensor: gel}
    allowed = {frozenset((gel, "phone"))}
    assert geometry.scene_pair_margin(sensor, "phone", allowed) == 0.0001
    assert geometry.scene_pair_margin(sensor, "box", allowed) == 0.003
    assert geometry.scene_pair_margin("left_aurora_positive_sensor_link", "phone", allowed) == 0.003
    assert geometry.scene_pair_margin(sensor, "phone", set()) == 0.003
    assert geometry.scene_pair_margin("right_wrist_yaw_link", "phone", allowed) == 0.003


def test_grasp_sensor_clearance_still_rejects_solid_intersection():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    geometry.margin, geometry.grasp_sensor_margin = 0.003, 0.0001
    sensor, gel = "right_aurora_positive_sensor_link", "right_aurora_positive_gel_link"
    geometry.grasp_sensor_gels = {sensor: gel}
    vertices = np.array([[x, y, z] for x in (-0.01, 0.01) for y in (-0.01, 0.01) for z in (-0.01, 0.01)])
    body = geometry.hull(sensor, vertices)
    geometry.world = lambda joints, base: ([body], {})
    geometry.self_pairs = {"right": np.empty((0, 2), dtype=int)}
    geometry.active_indices = {"right": np.array([0])}
    separated = geometry.hull("phone", vertices + [0.0205, 0, 0])
    allowed = [(gel, "phone")]
    assert geometry.clear({}, [], "right", [separated], allowed)[0]
    assert not geometry.clear({}, [], "right", [separated])[0]
    overlap = geometry.hull("phone", vertices + [0.0199, 0, 0])
    assert not geometry.clear({}, [], "right", [overlap], allowed)[0]


def test_grasp_sweep_uses_the_smallest_active_clearance():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    geometry.margin, geometry.grasp_sensor_margin = 0.003, 0.0001
    geometry.grasp_sensor_gels = {"right_aurora_positive_sensor_link": "right_aurora_positive_gel_link"}
    geometry.clear = lambda *args: (True, None)
    vertices = np.array([[x, y, z] for x in (-0.01, 0.01) for y in (-0.01, 0.01) for z in (-0.01, 0.01)])
    sensor = geometry.hull("right_aurora_positive_sensor_link", vertices)
    geometry.world = lambda *args, **kwargs: ([sensor], {})
    target = geometry.hull("phone", vertices + [0.021, 0, 0])
    q0, q1 = {"right_jaw": 0.0}, {"right_jaw": 0.001}
    _, proof = geometry.certify_segment(
        q0, q1, [], "right", obstacles=[target], allowed_pairs=[("right_aurora_positive_gel_link", "phone")]
    )
    assert proof["displacement_bound_m"] <= 0.00005 + 1e-12


def test_aurora_grasp_target_bounds_motor_lead_and_preserves_dex_commands():
    from scripts.g1d.unscrew_runtime.robot import bounded_grasp_opening

    aurora = SimpleNamespace(asset_name="g1d_aurora_lite_ws", gripper_scale=(0.0, 0.0425))
    assert abs(bounded_grasp_opening(aurora, [0.02, 0.021], 0) - 0.0199 / 0.0425) < 1e-12
    assert bounded_grasp_opening(aurora, [0.02, 0.021], 1) == 1
    assert bounded_grasp_opening(SimpleNamespace(asset_name="g1d"), [0.02, 0.021], 0.2) == 0.2


def test_aurora_closure_budget_covers_native_free_stroke(monkeypatch):
    from scripts.g1d.unscrew_runtime.robot import grasp_closing_steps

    aurora = SimpleNamespace(asset_name="g1d_aurora_lite_ws", gripper_scale=(0.0, 0.0425))
    assert grasp_closing_steps(aurora, 100) == 100
    monkeypatch.setenv("AURORA_SPEED_SCALE", "2")
    assert grasp_closing_steps(aurora, 100) == 50
    assert grasp_closing_steps(aurora, 10) >= np.ceil(0.0425 / (0.07 / 30))
    assert grasp_closing_steps(SimpleNamespace(asset_name="g1d"), 100) == 100


def test_native_exact_self_collision_guard_accepts_zero_margin(tmp_path):
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    urdf = tmp_path / "robot.urdf"
    urdf.write_text(
        '<robot><link name="AGV_link"><collision><geometry><box size="1 1 1"/></geometry></collision></link></robot>'
    )
    geometry = RobotGeometry(urdf, margin=0, physics_contract={"filtered_pairs": {}, "grasp_sensor_margin_m": 0.0001})
    assert geometry.margin == geometry.grasp_sensor_margin == 0
    assert geometry.clear({}, [0, 0, 0, 1, 0, 0, 0], "right")[0]


def test_phone_guard_initialization_failure_finalizes_zero_frame_receipt(tmp_path, monkeypatch):
    import json
    from unittest.mock import Mock

    from scripts.g1d.xense_gripper import phone_expert

    monkeypatch.setenv("AURORA_EPISODE_DIR", str(tmp_path))
    monitor = SimpleNamespace(update=lambda: None, summary=lambda: {})
    env = SimpleNamespace(
        task_name="g1d_put_phone_into_the_box", phone_monitor=monitor, step_lim=1500, success=[True], end_flag=[False]
    )
    recorder = SimpleNamespace(close=Mock())
    with (
        patch.object(phone_expert, "NativeTactileRecorder", return_value=recorder),
        patch.object(phone_expert, "SelfCollisionGuard", side_effect=RuntimeError("guard initialization failed")),
        patch.object(phone_expert, "capture_native_rgb"),
    ):
        phone_expert.eval_one_episode(env, None)
    recorder.close.assert_called_once_with(0)
    outcome = json.loads((tmp_path / "native_outcome.json").read_text())
    assert outcome["frames"] == 0 and not outcome["native_task_success"]
    assert "guard initialization failed" in outcome["controller_error"]


def test_distant_grasp_target_keeps_coarse_sweep_only_with_full_displacement_separation():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    geometry.margin, geometry.grasp_sensor_margin = 0.003, 0.0001
    geometry.grasp_sensor_gels = {"right_aurora_positive_sensor_link": "right_aurora_positive_gel_link"}
    vertices = np.array([[x, y, z] for x in (-0.01, 0.01) for y in (-0.01, 0.01) for z in (-0.01, 0.01)])
    sensor = geometry.hull("right_aurora_positive_sensor_link", vertices)
    target = geometry.hull("phone", vertices + [1, 0, 0])
    geometry.world = lambda *args, **kwargs: ([sensor], {"hand": np.eye(4)})
    allowed = {frozenset(("right_aurora_positive_gel_link", "phone"))}
    assert geometry.sweep_margin({}, [], [target], allowed, [], 0.01) == 0.003
    assert geometry.sweep_margin({}, [], [target], allowed, [], 1.0) == 0.0001
    carried = [dict(name="phone", anchor_link="hand", vertices_local=(vertices + [1, 0, 0]).tolist())]
    assert geometry.sweep_margin({}, [], [], allowed, carried, 0.6) == 0.0001


def test_world_geometry_cache_tracks_each_exact_link_transform():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    vertices = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    equations = np.array([[1.0, 0.0, 0.0, -1.0], [0.0, 1.0, 0.0, -1.0]])
    geometry.colliders = [(name, 0, vertices, equations) for name in ("fixed", "moving")]

    def poses(joints, base):
        fixed = np.eye(4)
        fixed[0, 3] = base[0]
        moving = fixed.copy()
        moving[1, 3] = joints["jaw"]
        return {"fixed": fixed, "moving": moving}

    geometry.poses = poses
    first, _ = geometry.world({"jaw": 0.0}, [0.0])
    second, _ = geometry.world({"jaw": 0.1}, [0.0])
    assert first[0] is second[0]
    assert first[1] is not second[1]
    shifted, _ = geometry.world({"jaw": 0.1}, [0.2])
    assert second[0] is not shifted[0]
    assert second[1] is not shifted[1]
    del geometry._world_cache
    fresh, _ = geometry.world({"jaw": 0.1}, [0.2])
    for cached, uncached in zip(shifted, fresh):
        for key in ("vertices", "lo", "hi", "eq"):
            np.testing.assert_array_equal(cached[key], uncached[key])
    assert len(geometry._world_cache) == 2


def test_fine_sensor_collision_is_checked_between_full_geometry_samples():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    geometry.margin = 0.003
    geometry.sweep_margin = lambda *args: 0.0001
    coarse, fine = [], []

    def clear(joints, *args):
        coarse.append(joints["right_jaw"])
        return True, None

    def sensor_clear(joints, *args):
        value = joints["right_jaw"]
        fine.append(value)
        return not 0.00048 <= value <= 0.00052, dict(kind="scene_clearance")

    geometry.clear, geometry.grasp_sensor_clear = clear, sensor_clear
    passed, why = geometry.certify_segment({"right_jaw": 0.0}, {"right_jaw": 0.002}, [], "right")
    assert not passed and why["kind"] == "scene_clearance"
    assert len(coarse) < len(fine)
    assert max(np.diff(fine)) * 1.5 <= 0.00005 + 1e-12


def test_fine_sensor_pairs_preserve_active_scene_and_all_carried_checks():
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.root = ET.Element("robot")
    geometry.margin, geometry.grasp_sensor_margin = 0.003, 0.0001
    geometry.grasp_sensor_gels = {
        side + "_aurora_positive_sensor_link": side + "_aurora_positive_gel_link" for side in ("left", "right")
    }
    vertices = np.array([[x, y, z] for x in (-0.01, 0.01) for y in (-0.01, 0.01) for z in (-0.01, 0.01)])
    sensors = [geometry.hull(name, vertices + [10 * i, 0, 0]) for i, name in enumerate(geometry.grasp_sensor_gels)]
    geometry.world = lambda *args, **kwargs: (sensors, {"hand": np.eye(4)})
    geometry.self_pairs = {side: np.empty((0, 2), dtype=int) for side in ("left", "right")}
    geometry.active_indices = {"left": np.array([0]), "right": np.array([1])}
    allowed = [(gel, "cloth") for gel in geometry.grasp_sensor_gels.values()]
    for displacement in (0.0199, 0.0205):
        target = geometry.hull("cloth", vertices + [displacement, 0, 0])
        carried = [dict(name="cloth", anchor_link="hand", vertices_local=target["vertices"].tolist())]
        for side in ("left", "right"):
            for obstacles, payload in (([target], []), ([], carried)):
                full, _ = geometry.clear({}, [], side, obstacles, allowed, payload)
                fine, _ = geometry.grasp_sensor_clear({}, [], side, obstacles, allowed, payload)
                assert fine == full


def test_force_producing_targets_keep_measured_geometry_only_while_closing():
    from scripts.g1d.unscrew_runtime.robot import force_grasp_opening, planned_finger_positions

    aurora = SimpleNamespace(
        asset_name="g1d_aurora_lite_ws", gripper_scale=(0.0, 0.0425), gripper_move={"sign": 1, "mimic": [None, 1, 0]}
    )
    measured = np.array([0.014, 0.0143])
    opening = force_grasp_opening(aurora, measured, 0.0)
    assert abs(opening * 0.0425 - 0.0103) < 1e-12
    np.testing.assert_array_equal(planned_finger_positions(aurora, measured, opening, compliant=True), measured)
    np.testing.assert_allclose(planned_finger_positions(aurora, measured, 1.0, compliant=True), [0.0425, 0.0425])
    np.testing.assert_allclose(planned_finger_positions(aurora, measured, opening), [0.0103, 0.0103])


def test_requested_speed_profile_leaves_dex_and_success_sampling_unchanged(monkeypatch):
    from scripts.g1d.xense_gripper.timing import controls, motion_limits, speed_scale

    monkeypatch.setenv("AURORA_SPEED_SCALE", "2")
    assert speed_scale("g1d") == 1
    aurora = SimpleNamespace(asset_name="g1d_aurora_lite_ws")
    assert controls(60, aurora) == 30
    assert controls(1, aurora) == 1
    assert motion_limits(aurora) == dict(speed_scale=2.0, velocity=2.4, acceleration=16.0)


def test_conservative_aurora_phone_plan_keeps_dex1_rates_and_rejects_limit_increase(monkeypatch):
    import pytest

    from scripts.datagen.original_phone_expert import planning_rates

    monkeypatch.setenv("AURORA_PHONE_PLANNING_VELOCITY", "0.3")
    monkeypatch.setenv("AURORA_PHONE_PLANNING_ACCELERATION", "0.8")
    assert planning_rates(SimpleNamespace(asset_name="g1d_aurora_lite_ws")) == (0.3, 0.8)
    assert planning_rates(SimpleNamespace(asset_name="g1d")) == (0.6, 2.0)
    for value in ["2.1", "nan", "0"]:
        monkeypatch.setenv("AURORA_PHONE_PLANNING_ACCELERATION", value)
        with pytest.raises(ValueError, match="existing motor bounds"):
            planning_rates(SimpleNamespace(asset_name="g1d_aurora_lite_ws"))
