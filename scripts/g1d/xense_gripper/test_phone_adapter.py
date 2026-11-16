from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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
