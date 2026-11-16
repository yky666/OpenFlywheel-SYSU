"""Original scene binding regressions; never count offline checks as native success."""

from pathlib import Path
import unittest

import yaml

from scripts.g1d.five_scene_tasks import SCENES, scene_spec, validation_matrix


class FiveSceneTests(unittest.TestCase):
    def test_original_room_station_and_heights(self):
        expected = {
            "g1d": ("real_scene1_office", 0.715),
            "g1d_counter": ("real_scene2_counter", 0.833),
            "g1d_lab": ("real_scene3_lab", 0.749),
            "g1d_school": ("real_scene4_school", 0.7628),
            "g1d_shenzhen_lab": ("real_scene5_shenzhen_lab", 0.750),
        }
        for env_cfg, (scene, height) in expected.items():
            with self.subTest(env_cfg=env_cfg):
                spec = scene_spec(env_cfg)
                self.assertEqual(spec["scene"], scene)
                self.assertAlmostEqual(spec["table_top_m"], height)
                self.assertTrue(spec["robot_config"].endswith("/" + env_cfg + ".yml"))

    def test_wuji_folder_native_aliases_retain_each_registered_scene(self):
        for station in SCENES:
            with self.subTest(station=station):
                original = scene_spec(station)
                alias = "rsr30_" + station + "_wuji_hand2_2_folder_native"
                actual = scene_spec(alias)
                self.assertEqual(actual["canonical_env_cfg"], station)
                for key in ["scene", "room", "room_pos", "object_shift", "table_top_m"]:
                    self.assertEqual(actual[key], original[key])
                self.assertFalse(actual["station_native_admitted"])

    def test_substitute_and_non_dex1_environments_rejected(self):
        for name in ("g1d_unscrew_office", "g1d_tabletop_office", "g1d_mobile", "g1d_aurora_lite_ws"):
            with self.subTest(env_cfg=name):
                with self.assertRaises(ValueError):
                    scene_spec(name)

    def test_counter_station_variant_is_explicit_and_uncredited(self):
        spec = scene_spec("g1d_counter_fixed_clearance")
        self.assertEqual(spec["scene"], "real_scene2_counter")
        self.assertEqual(spec["canonical_env_cfg"], "g1d_counter")
        self.assertTrue(spec["station_variant"])
        self.assertFalse(spec["station_native_admitted"])

    def test_twenty_independent_uncredited_gates(self):
        matrix = validation_matrix()
        pairs = {(r["task"], r["env_cfg"]) for r in matrix["combinations"]}
        self.assertEqual(len(pairs), 20)
        self.assertEqual(len(SCENES), 5)
        self.assertFalse(matrix["bulk_allowed"])
        for row in matrix["combinations"]:
            self.assertFalse(row["native_success"])
            self.assertFalse(row["independent_audit"])
            self.assertFalse(row["replay_verified"])
            self.assertFalse(row["dataset_qualified"])


class GranularProfileTests(unittest.TestCase):
    def test_every_cup_case_uses_600hz_and_original_station(self):
        root = Path(__file__).resolve().parents[2]
        for row in validation_matrix()["combinations"]:
            if row["task"] != "g1d_pour_beans_cup_to_cup":
                continue
            with self.subTest(scene=row["scene"]):
                cfg = yaml.safe_load((root / "env_cfg" / (row["run_env_cfg"] + ".yml")).read_text())
                self.assertEqual(cfg["config_name"], row["layout_env_cfg"])
                self.assertEqual(cfg["config"]["robot"], row["layout_env_cfg"])
                self.assertEqual(cfg["config"]["camera"], "g1d_camera")
                sim = yaml.safe_load((root / "env_cfg/sim" / (cfg["config"]["sim"] + ".yml")).read_text())
                self.assertAlmostEqual(sim["dt"], 1 / 600)
                self.assertEqual(row["physics_hz"], 600)
                self.assertEqual(cfg["observation"]["collect_freq"], 30)


def test_cup_air_waypoint_translates_with_the_original_fixed_station():
    from scripts.g1d.five_scene_tasks import cup_air_goal_y

    assert abs(cup_air_goal_y(-0.73) - (-0.36)) < 1e-12
    assert abs(cup_air_goal_y(-0.88) - (-0.51)) < 1e-12
    assert abs(cup_air_goal_y(-0.79) - (-0.42)) < 1e-12
    assert abs(cup_air_goal_y(-0.88) - cup_air_goal_y(-0.73) - (-0.15)) < 1e-12


def test_cup_air_waypoint_rejects_invalid_station_pose():
    import pytest

    from scripts.g1d.five_scene_tasks import cup_air_goal_y

    with pytest.raises(ValueError, match="station"):
        cup_air_goal_y(float("nan"))
