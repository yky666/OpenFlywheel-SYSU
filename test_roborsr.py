"""Public bench routes constrain file access to published experiment outputs."""

import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import roborsr


class BoundMultimodal(unittest.TestCase):
    def test_attempt_bound_video_and_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            case='g1d_aurora_lite_ws__g1d__g1d_put_phone_into_the_box'
            target=root/'multimodal'/case/'attempt_a'
            target.mkdir(parents=True)
            (target/'tactile_multimodal.mp4').write_bytes(b'bound-video')
            record=dict(case=case,attempt='attempt_a',source_bound=True,frames=50)
            (root/'multimodal/index.json').write_text(json.dumps([record]))
            (root/'progress.json').write_text(json.dumps(dict(cases=[])))
            with patch.object(roborsr,'AURORA_ROOT',root):
                handler=Handler('/roborsr/media?attempt=aurora&case='+case+'&camera=tactile_multimodal&v=attempt_a')
                handler.headers={'Range':'bytes=0-4'}
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response[0],206)
                self.assertEqual(handler.wfile.getvalue(),b'bound')
                for version,code in [('attempt_b',404),('../../secrets',400)]:
                    bad=Handler('/roborsr/media?attempt=aurora&case='+case+'&camera=tactile_multimodal&v='+version)
                    roborsr.route(bad)
                    self.assertEqual(bad.response[0],code)
                snapshot=Handler('/api/roborsr/aurora')
                roborsr.route(snapshot)
                self.assertEqual(snapshot.response[1]['tactile_multimodal'],[record])


class CandidateIsolation(unittest.TestCase):
    def test_candidate_media_does_not_read_baseline_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_wuji_hand2_2__g1d__g1d_pour_beans_cup_to_cup"
            episode = root / "candidate/episodes" / case
            episode.mkdir(parents=True)
            (episode / "cam_head.mp4").write_bytes(b"candidate-media")
            with (
                patch.object(roborsr, "CANDIDATE_ROOT", root / "candidate"),
                patch.object(roborsr, "OUTPUT_ROOT", root / "baseline"),
            ):
                handler = Handler(
                    "/roborsr/media?attempt=grasp-v2&case=" + case + "&camera=cam_head"
                )
                handler.headers = {"Range": "bytes=0-3"}
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response[0], 206)
                self.assertEqual(handler.wfile.getvalue(), b"cand")
                baseline = Handler("/roborsr/media?case=" + case + "&camera=cam_head")
                self.assertTrue(roborsr.route(baseline))
                self.assertEqual(baseline.response[0], 404)

    def test_candidate_snapshot_and_unknown_attempt_are_constrained(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "progress.json").write_text(json.dumps({"revision": "guarded"}))
            with patch.object(roborsr, "CANDIDATE_ROOT", root):
                handler = Handler("/api/roborsr/grasp-v2")
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response, (200, {"revision": "guarded"}))
                bad = Handler(
                    "/roborsr/media?attempt=../../private&case=x&camera=cam_head"
                )
                self.assertTrue(roborsr.route(bad))
                self.assertEqual(bad.response[0], 400)


class RevisionHistory(unittest.TestCase):
    def test_complete_bound_wuji_history_updates_matrix_and_default_replay(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            embodiment = "g1d_wuji_hand2_2"
            task = "g1d_pour_beans_cup_to_cup"
            case = f"{embodiment}__g1d__{task}"
            stamp = "20261124T010203Z"
            path = f"history/{case}/{stamp}"
            directory = root / path
            directory.mkdir(parents=True)
            result = json.dumps(dict(task=task, embodiment=embodiment, frames=3030, native_task_success=True)).encode()
            (directory / "result.json").write_bytes(result)
            (directory / "cam_head.mp4").write_bytes(b"qualified-replay")
            previous = dict(
                canonical_case_id=case, published_path=path, frames=3030,
                native_task_success=True, standard_qa_passed=True,
                qa_stages=dict(independent_contact_geometry=True, native_action_replay=True, standard_dataset_export=True),
                standard_qa_proof=dict(
                    proof_sha256="a" * 64, source_hdf_sha256="b" * 64, dataset_name="dataset",
                    replay_variant="exact_replay", source_result_sha256=hashlib.sha256(result).hexdigest(),
                ),
            )
            snapshot = dict(cases=[dict(id=case, native_task_success=False, standard_qa_passed=False, previous_attempts=[previous])])
            def status():
                (root / "progress.json").write_text(json.dumps(snapshot))
                handler = Handler("/api/roborsr/grasp-v4")
                roborsr.route(handler)
                return handler.response[1]["cases"][0]

            with patch.object(roborsr, "CANDIDATE_V4_ROOT", root):
                self.assertFalse(status()["standard_qa_passed"])
                (directory / "cam_head_right.mp4").write_bytes(b"second-camera")
                self.assertFalse(status()["standard_qa_passed"])
                previous["qa_stages"]["particle_transfer"] = True
                valid = status()
                self.assertEqual(valid["qualified_history"], stamp)
                self.assertTrue(valid["native_task_success"])
                self.assertTrue(valid["standard_qa_passed"])
                handler = Handler(f"/roborsr/media?attempt=grasp-v4&case={case}&camera=cam_head")
                roborsr.route(handler)
                self.assertEqual(handler.wfile.getvalue(), b"qualified-replay")
                (directory / "result.json").write_bytes(result + b" ")
                self.assertFalse(status()["standard_qa_passed"])

    def test_aurora_history_video_range(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_aurora_lite_ws__g1d__g1d_folder_return"
            stamp = "20261120T010203Z"
            directory = root / "history" / case / stamp
            directory.mkdir(parents=True)
            (directory / "cam_head.mp4").write_bytes(b"native-failure")
            with patch.object(roborsr, "AURORA_ROOT", root):
                handler = Handler("/roborsr/media?attempt=aurora&case=" + case + "&camera=cam_head&history=" + stamp)
                handler.headers["Range"] = "bytes=0-5"
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response[0], 206)
                self.assertEqual(handler.wfile.getvalue(), b"native")

    def test_history_video_range_and_traversal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_wuji_hand2_2__g1d_school__g1d_pour_beans_cup_to_cup"
            stamp = "20261114T134211Z"
            directory = root / "history" / case / stamp
            directory.mkdir(parents=True)
            (directory / "cam_head.mp4").write_bytes(b"previous-failure")
            with patch.object(roborsr, "CANDIDATE_V4_ROOT", root):
                url = "/roborsr/media?attempt=grasp-v4&case=" + case + "&camera=cam_head&history="
                handler = Handler(url + stamp)
                handler.headers["Range"] = "bytes=0-3"
                roborsr.route(handler)
                self.assertEqual(handler.response[0], 206)
                self.assertEqual(handler.wfile.getvalue(), b"prev")
                for invalid in ["../accounts.sqlite3", "%2e%2e%2fprivate", "unknown"]:
                    handler = Handler(url + invalid)
                    roborsr.route(handler)
                    self.assertEqual(handler.response[0], 400)


class LegacyArchive(unittest.TestCase):
    def test_versioned_ui_survives_published_legacy_script_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            published, versioned = root / "published", root / "versioned"
            published.mkdir()
            versioned.mkdir()
            (published / "app.js").write_bytes(b"old-four-task-script")
            (versioned / "app.js").write_bytes(b"versioned-five-task-script")
            (versioned / "index.html").write_bytes(b"versioned-five-task-page")
            (published / "data").mkdir()
            (published / "data/towel.json").write_bytes(b"published-scene-videos")
            with patch.object(roborsr, "LEGACY_ROOT", published), patch.object(roborsr, "LEGACY_UI_ROOT", versioned):
                for filename, expected in [("app.js", b"versioned-five-task-script"), ("index.html", b"versioned-five-task-page"), ("data/towel.json", b"published-scene-videos")]:
                    response = Handler("/roborsr/dex1/" + filename)
                    self.assertTrue(roborsr.route(response))
                    self.assertEqual(response.response[0], 200)
                    self.assertEqual(response.wfile.getvalue(), expected)
                (published / "app.js").write_bytes(b"another-older-publisher")
                response = Handler("/roborsr/dex1/app.js")
                roborsr.route(response)
                self.assertEqual(response.wfile.getvalue(), b"versioned-five-task-script")

    def test_archived_page_data_video_and_traversal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "data").mkdir()
            (root / "media").mkdir()
            (root / "index.html").write_bytes(b"<h1>Dex1 archive</h1>")
            (root / "data/qa-results.json").write_text('{"cases": []}')
            (root / "data/towel.json").write_text('{"cases": [1,2,3,4,5]}')
            (root / "media/folder.mp4").write_bytes(b"frozen-dex1-video")
            with patch.object(roborsr, "LEGACY_ROOT", root), patch.object(roborsr, "LEGACY_UI_ROOT", root / "versioned-ui"):
                page = Handler("/roborsr/dex1/?scene=office")
                self.assertTrue(roborsr.route(page))
                self.assertEqual(page.response[0], 200)
                self.assertIn(b"Dex1 archive", page.wfile.getvalue())
                towel = Handler("/roborsr/dex1/data/towel.json")
                self.assertTrue(roborsr.route(towel))
                self.assertEqual(towel.response[0], 200)
                self.assertEqual(json.loads(towel.wfile.getvalue())["cases"], [1,2,3,4,5])
                media = Handler("/roborsr/dex1/media/folder.mp4")
                media.headers["Range"] = "bytes=0-5"
                roborsr.route(media)
                self.assertEqual(media.response[0], 206)
                self.assertEqual(media.wfile.getvalue(), b"frozen")
                for path in ["../accounts.sqlite3", "%2e%2e/accounts.sqlite3", "console.html", "data/secret.json"]:
                    bad = Handler("/roborsr/dex1/" + path)
                    roborsr.route(bad)
                    self.assertEqual(bad.response[0], 400)

    def test_redirect_preserves_scene_and_other_apis_stay_private(self):
        handler = Handler("/roborsr/dex1?scene=office")
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response_headers["Location"], "/roborsr/dex1/?scene=office")
        self.assertTrue(roborsr.is_public_path("/roborsr/dex1/media/folder.mp4"))
        self.assertFalse(roborsr.is_public_path("/api/assets"))
        handler.command = "POST"
        self.assertFalse(roborsr.route(handler))

    def test_v3_isolated_status_and_media_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_wuji_hand2_1__g1d__g1d_pour_beans_cup_to_cup"
            episode = root / "episodes" / case
            episode.mkdir(parents=True)
            (episode / "cam_head.mp4").write_bytes(b"version-three")
            (root / "progress.json").write_text('{"revision": "v3"}')
            with patch.object(roborsr, "CANDIDATE_V3_ROOT", root):
                status = Handler("/api/roborsr/grasp-v3")
                roborsr.route(status)
                self.assertEqual(status.response, (200, {"revision": "v3"}))
                media = Handler("/roborsr/media?attempt=grasp-v3&case=" + case + "&camera=cam_head")
                roborsr.route(media)
                self.assertEqual(media.wfile.getvalue(), b"version-three")


class V4SceneBinding(unittest.TestCase):
    def test_v4_status_and_video_keep_their_own_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_wuji_hand2_2__g1d_school__g1d_pour_beans_cup_to_cup"
            directory = root / "episodes" / case
            directory.mkdir(parents=True)
            (directory / "cam_head.mp4").write_bytes(b"new-school-v4")
            (root / "progress.json").write_text('{"revision":"v4","scene_recovery":{"native_validated":false}}')
            with patch.object(roborsr, "CANDIDATE_V4_ROOT", root):
                handler = Handler("/api/roborsr/grasp-v4")
                roborsr.route(handler)
                self.assertEqual(handler.response[1]["revision"], "v4")
                handler = Handler("/roborsr/media?attempt=grasp-v4&case=" + case + "&camera=cam_head")
                handler.headers["Range"] = "bytes=0-2"
                roborsr.route(handler)
                self.assertEqual(handler.response[0], 206)
                self.assertEqual(handler.wfile.getvalue(), b"new")


class Handler:
    command = "GET"
    user = None

    def __init__(self, path):
        self.path = path
        self.response = None
        self.headers = {}
        self.response_headers = {}
        self.wfile = io.BytesIO()

    def send_page(self, name):
        self.response = ("page", name)

    def send_json(self, value, status=200):
        self.response = (status, value)

    def send_response(self, status):
        self.response = (status, None)

    def send_header(self, name, value):
        self.response_headers[name] = value

    def end_headers(self):
        pass


class BenchRoutes(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.override = patch("roborsr.OUTPUT_ROOT", self.root)
        self.override.start()
        self.addCleanup(self.override.stop)
        self.addCleanup(self.directory.cleanup)

    def test_status_and_page(self):
        handler = Handler("/roborsr")
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response, ("page", "roborsr.html"))
        (self.root / "progress.json").write_text(json.dumps({"cases": []}))
        handler = Handler("/api/roborsr/status")
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response, (200, {"cases": []}))
        self.assertIsNone(handler.user)
        self.assertEqual(handler.path, "/api/roborsr/status")

    def test_video_case_whitelist_and_traversal(self):
        case_id = "g1d_wuji_hand2_1__g1d_school__g1d_bimanual_unscrew"
        directory = self.root / "episodes" / case_id
        directory.mkdir(parents=True)
        (directory / "cam_head_right.mp4").write_bytes(bytes(range(200)))
        handler = Handler("/roborsr/media?case=" + case_id + "&camera=cam_head_right")
        handler.headers["Range"] = "bytes=10-19"
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response[0], 206)
        self.assertEqual(handler.wfile.getvalue(), bytes(range(10, 20)))
        self.assertEqual(handler.response_headers["Content-Range"], "bytes 10-19/200")
        for path in [
            "/roborsr/media?case=../../accounts.sqlite3&camera=cam_head",
            "/roborsr/media?case=" + case_id + "&camera=../../accounts.sqlite3",
        ]:
            with self.subTest(path=path):
                handler = Handler(path)
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response[0], 400)

    def test_missing_progress_returns_retryable_state(self):
        handler = Handler("/api/roborsr/status")
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response[0], 503)

    def test_other_apis_and_writes_continue_existing_route(self):
        self.assertFalse(roborsr.route(Handler("/api/me")))
        handler = Handler("/api/roborsr/status")
        handler.command = "POST"
        self.assertFalse(roborsr.route(handler))


class AuroraIsolation(unittest.TestCase):
    def test_other_benchmark_camera_contract_is_preserved(self):
        request = Handler('/roborsr/media?attempt=baseline&case=g1d_wuji_hand2_2__g1d_school__g1d_folder_return&camera=cam_third')
        roborsr.route(request)
        self.assertEqual(request.response[0], 400)

    def test_aurora_snapshot_and_four_pad_video_range(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_aurora_lite_ws__g1d_school__g1d_fold_towel_twice"
            episode = root / "episodes" / case
            episode.mkdir(parents=True)
            (root / "progress.json").write_text('{"embodiment":"g1d_aurora_lite_ws"}')
            (episode / "tactile_left_positive.mp4").write_bytes(b"four-pad-recording")
            (episode / "cam_third.mp4").write_bytes(b"native-third-view")
            with patch.object(roborsr, "AURORA_ROOT", root):
                status = Handler("/api/roborsr/aurora")
                self.assertTrue(roborsr.route(status))
                self.assertEqual(status.response, (200, {"embodiment": "g1d_aurora_lite_ws", "tactile_multimodal": []}))
                path = "/roborsr/media?attempt=aurora&case=" + case + "&camera=tactile_left_positive"
                media = Handler(path)
                media.headers["Range"] = "bytes=0-3"
                roborsr.route(media)
                self.assertEqual(media.wfile.getvalue(), b"four")
                self.assertEqual(media.response[0], 206)
                third = Handler(path.replace("tactile_left_positive", "cam_third"))
                third.headers["Range"] = "bytes=0-5"
                roborsr.route(third)
                self.assertEqual(third.response[0], 206)
                self.assertEqual(third.wfile.getvalue(), b"native")
                for bad_path in [path.replace("attempt=aurora", "attempt=baseline"), path + "&history=invalid", path.replace("tactile_left_positive", "../../private")]:
                    bad = Handler(bad_path)
                    roborsr.route(bad)
                    self.assertEqual(bad.response[0], 400)


class AcceleratedReplayRoute(unittest.TestCase):
    def test_native_updates_have_an_independent_read_only_overlay(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "data").mkdir()
            content = {"media": [], "cases": []}
            (root / "data/accelerated.json").write_text(json.dumps(content))
            with patch.object(roborsr, "LEGACY_ROOT", root):
                handler = Handler("/roborsr/dex1/data/accelerated.json")
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response[0], 200)
                self.assertEqual(json.loads(handler.wfile.getvalue()), content)


if __name__ == "__main__":
    unittest.main()


class AuroraTelemetry(unittest.TestCase):
    def test_selected_episode_and_path_boundary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = "g1d_aurora_lite_ws__g1d__g1d_pour_beans_cup_to_cup"
            directory = root / "telemetry" / case
            directory.mkdir(parents=True)
            payload = dict(case=case, attempt="recorded_v1", fps=30, samples=[])
            target = directory / "recorded_v1.json"
            target.write_text(json.dumps(payload))
            with patch.object(roborsr, "AURORA_ROOT", root):
                query = "/roborsr/telemetry?case=" + case + "&v="
                handler = Handler(query + "recorded_v1")
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response, (200, payload))
                for bad in ["../../private", "%2e%2e%2fprivate", ""]:
                    handler = Handler(query + bad)
                    roborsr.route(handler)
                    self.assertEqual(handler.response[0], 400)
                handler = Handler(query + "missing_v2")
                roborsr.route(handler)
                self.assertEqual(handler.response[0], 404)
                target.write_text(json.dumps(dict(payload, attempt="different")))
                handler = Handler(query + "recorded_v1")
                roborsr.route(handler)
                self.assertEqual(handler.response[0], 409)


class AuroraMeasuredConversion(unittest.TestCase):
    def test_measured_gap_force_and_recording_validation(self):
        from ops.publish_aurora_telemetry import convert
        row = dict(
            frame_id=0,
            pad_world={
                arm + "_" + side: [[1, 0, 0, x], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
                for arm in ("left", "right")
                for side, x in (("positive", 0.02), ("negative", -0.02))
            },
            native_contact_normal_force_w_n={
                arm + "_" + side: [3, 4, 0]
                for arm in ("left", "right") for side in ("positive", "negative")
            },
        )
        sample = convert([row])[0]
        self.assertEqual(sample["gap_mm"], dict(left=40, right=40))
        self.assertEqual(sample["force_n"]["left_positive"], 5)
        with self.assertRaises(ValueError):
            convert([dict(row, frame_id=3)])
        invalid = dict(row, native_contact_normal_force_w_n=dict(row["native_contact_normal_force_w_n"]))
        invalid["native_contact_normal_force_w_n"]["left_positive"] = [float("nan"), 0, 0]
        with self.assertRaises(ValueError):
            convert([invalid])


class AuroraDepthGrid(unittest.TestCase):
    def test_depth_units_and_pooling_preserve_small_contact(self):
        import numpy as np
        from ops.publish_aurora_telemetry import attach_tactile
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "packets").mkdir()
            channels = ("left_positive", "left_negative", "right_positive", "right_negative")
            depth = np.zeros((4, 175, 100), dtype=np.float32)
            depth[0, 4, 4] = -0.5
            np.savez(directory / "packets/00000.npz", frame_id=0, depth_mm=depth)
            row = dict(frame_id=0, channels={
                channel: dict(min_depth_mm=-0.5 if index == 0 else 0, contact_pixels=1 if index == 0 else 0)
                for index, channel in enumerate(channels)
            })
            (directory / "metrics.jsonl").write_text(json.dumps(row) + "\n")
            result = attach_tactile([{}], directory)[0]["pads"]
            self.assertEqual(result["left_positive"]["depth_um"], [[0, 500]])
            self.assertEqual(result["left_positive"]["max_depth_mm"], 0.5)
            self.assertEqual(result["right_negative"]["depth_um"], [])
            np.savez(directory / "packets/00000.npz", frame_id=3, depth_mm=depth)
            with self.assertRaises(ValueError):
                attach_tactile([{}], directory)
