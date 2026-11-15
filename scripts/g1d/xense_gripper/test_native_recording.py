from types import SimpleNamespace
import unittest

from omegaconf import OmegaConf

from env.camera_manager.camera_pose import pop_capture_frequency, split_camera_config
from scripts.g1d.xense_gripper.expert import capture_native_rgb
from scripts.g1d.xense_gripper.native_recording import native_rgb_reference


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
