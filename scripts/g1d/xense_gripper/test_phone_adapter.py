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
