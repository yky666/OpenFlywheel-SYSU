from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from omegaconf import OmegaConf

from env.camera_manager.camera_pose import pop_capture_frequency, split_camera_config
from scripts.g1d.xense_gripper.expert import capture_native_rgb
from scripts.g1d.xense_gripper.native_recording import native_rgb_files, native_rgb_reference


class NativeRgbAssociationTests(unittest.TestCase):
    def test_terminal_capture_updates_only_after_an_actual_video_append(self):
        env = self.fixture()
        env.sim = SimpleNamespace(sim=SimpleNamespace(current_time=2.0333))

        def capture(env_idx_list, last_frame):
            if last_frame:
                for writer in env.video_writers[0].values():
                    writer.n_frames += 1

        env.get_obs_batch = capture
        capture_native_rgb(env)
        self.assertEqual(env.aurora_last_rgb_time_s, 2.0)
        with self.assertRaises(ValueError):
            native_rgb_reference(env, 2.0333)
        capture_native_rgb(env, terminal=True)
        self.assertEqual(native_rgb_reference(env, 2.0333), dict(cam_head=7, cam_head_right=7, cam_third=7))

    def test_native_terminal_capture_is_adopted_without_duplicate_frame(self):
        env = self.fixture()
        env.aurora_last_rgb_count = 7
        env.end_flag = [True]
        env.sim = SimpleNamespace(sim=SimpleNamespace(current_time=2.0333))
        for writer in env.video_writers[0].values():
            writer.n_frames = 8

        def unexpected_capture(**kwargs):
            self.fail("Native terminal observation was already appended")

        env.get_obs_batch = unexpected_capture
        capture_native_rgb(env)
        self.assertEqual(native_rgb_reference(env, 2.0333), dict(cam_head=7, cam_head_right=7, cam_third=7))
        self.assertEqual(env.aurora_last_rgb_count, 8)

    def test_render_sampling_opt_in_keeps_other_camera_frequencies(self):
        for frequency in (None, 20, 30, 60):
            for every_render in (False, True):
                config = dict(default_frequency=frequency, capture_every_render=every_render, cam_head={})
                expected = None if every_render else frequency
                self.assertEqual(pop_capture_frequency(config), expected)
                self.assertEqual(config, dict(cam_head={}))
                cameras, _ = split_camera_config(
                    OmegaConf.create(dict(default_frequency=frequency, capture_every_render=every_render, cam_head={}))
                )
                self.assertEqual(list(cameras), ["cam_head"])

    def test_native_rgb_filenames_keep_both_head_streams_distinct(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for suffix in ("success", "fail"):
                for camera in ("cam_head", "cam_head_right", "cam_third"):
                    (directory / f"episode_0000000_{camera}_{suffix}.mp4").touch()
                files = native_rgb_files(directory, suffix == "success")
                self.assertEqual(files["cam_head"].name, f"episode_0000000_cam_head_{suffix}.mp4")
                self.assertNotEqual(files["cam_head"], files["cam_head_right"])
            (directory / "episode_0000000_cam_head_success.mp4").unlink()
            with self.assertRaises(FileNotFoundError):
                native_rgb_files(directory, True)
            with self.assertRaises(ValueError):
                native_rgb_files(directory, None)

    def fixture(self):
        return SimpleNamespace(
            aurora_last_rgb_time_s=2.0,
            video_writers={
                0: {name: SimpleNamespace(n_frames=7) for name in ("cam_head", "cam_head_right", "cam_third")}
            },
        )

    def test_exact_native_indices(self):
        self.assertEqual(native_rgb_reference(self.fixture(), 2.0), dict(cam_head=6, cam_head_right=6, cam_third=6))

    def test_stale_or_missing_camera_is_rejected(self):
        with self.assertRaises(ValueError):
            native_rgb_reference(self.fixture(), 2.0333)
        env = self.fixture()
        del env.video_writers[0]["cam_head"]
        with self.assertRaises(ValueError):
            native_rgb_reference(env, 2.0)

    def test_dropped_or_empty_frame_is_rejected(self):
        env = self.fixture()
        for count in (0, 6):
            env.video_writers[0]["cam_third"].n_frames = count
            with self.assertRaises(ValueError):
                native_rgb_reference(env, 2.0)


if __name__ == "__main__":
    unittest.main()


def test_native_room_contact_gate_includes_camera_brackets_and_preserves_ground_supports():
    from scripts.g1d.xense_gripper.native_recording import unintended_room_contacts

    names = {"left_aurora_v7_camera_housing_cover_link", "Left_Wheel_Link"}
    camera = dict(
        actor0="/World/robot/left_aurora_v7_camera_housing_cover_link",
        actor1="/World/Rooms/office/Table/top",
        impulses=[[0, 0, 0.01]],
    )
    wheel = dict(actor0="/World/robot/Left_Wheel_Link", actor1="/World/Rooms/office/floor", impulses=[[0, 0, 1]])
    payload = dict(batches=[dict(contacts=[camera, wheel])])
    rows = unintended_room_contacts(payload, names)
    assert len(rows) == 1
    assert rows[0]["robot_link"] == "left_aurora_v7_camera_housing_cover_link"
    assert abs(rows[0]["impulse_ns"] - 0.01) < 1e-12
    camera["impulses"] = [[0, 0, 0]]
    assert unintended_room_contacts(payload, names) == []


def test_native_cube_collision_triangles_preserve_exact_extent_and_winding():
    import numpy as np
    import trimesh

    from scripts.g1d.xense_gripper.native_recording import cube_collision_triangles

    points, faces = cube_collision_triangles(1.0)
    mesh = trimesh.Trimesh(vertices=points, faces=faces, process=False)
    assert mesh.is_watertight and mesh.is_winding_consistent
    np.testing.assert_allclose(mesh.bounds, [[-0.5] * 3, [0.5] * 3])
    assert abs(mesh.volume - 1.0) < 1e-12


def test_fixed_base_recording_preserves_auxiliary_targets_without_body_commands(tmp_path, monkeypatch):
    import io
    import json

    import numpy as np

    from scripts.g1d.xense_gripper.native_recording import NativeTactileRecorder

    monkeypatch.setattr("scripts.g1d.xense_gripper.native_recording.CHANNELS", ())
    recorder = NativeTactileRecorder.__new__(NativeTactileRecorder)
    recorder.key = SimpleNamespace(
        joint_names=["torso_Joint", "Yaw_Joint", "LZ_mt_Joint", "LZ_it_Joint"],
        data=SimpleNamespace(
            joint_pos=np.array([[0, 0.2, 0.0175, 0.0175]]),
            joint_pos_target=np.array([[0, 0.2, 0.0175, 0.0175]]),
            body_link_pose_w=np.empty((1, 0, 7)),
        ),
    )
    recorder.env = NativeRgbAssociationTests().fixture()
    recorder.env.robot_manager = SimpleNamespace()
    recorder.env.sim = SimpleNamespace(sim=SimpleNamespace(current_time=2.0))
    recorder.robots, recorder.views, recorder.labels = [], {}, []
    recorder.monitor = SimpleNamespace(last_payload=None)
    recorder.contact_stream = io.StringIO()
    recorder.count = recorder.contact_count = 0
    recorder.out = tmp_path
    recorder.sample({}, "fixed_base")
    frame = json.loads((tmp_path / "frames.jsonl").read_text())
    assert frame["aux_action"] == {}
    np.testing.assert_allclose(frame["target_m_or_rad"], [0, 0.2, 0.0175, 0.0175])
    recorder.sample({"waist_joint_state": [0.1, 0.3], "lift_joint_state": [0.08]}, "body_command")
    frame = json.loads((tmp_path / "frames.jsonl").read_text().splitlines()[-1])
    np.testing.assert_allclose(frame["target_m_or_rad"], [0.1, 0.3, 0.04, 0.04])
