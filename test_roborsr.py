"""Public bench routes constrain file access to published experiment outputs."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import roborsr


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


if __name__ == "__main__":
    unittest.main()
