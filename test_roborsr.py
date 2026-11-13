"""Public bench routes constrain file access to published experiment outputs."""

import unittest

import roborsr


class Handler:
    command = "GET"
    user = None

    def __init__(self, path):
        self.path = path
        self.response = None

    def send_page(self, name):
        self.response = ("page", name)

    def send_json(self, value, status=200):
        self.response = (status, value)

    def proxy(self, backend):
        self.response = ("proxy", backend, self.path)


class BenchRoutes(unittest.TestCase):
    def test_status_and_page(self):
        handler = Handler("/roborsr")
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response, ("page", "roborsr.html"))
        handler = Handler("/api/roborsr/status")
        self.assertTrue(roborsr.route(handler))
        self.assertIn("roborsr_bench", handler.response[2])
        self.assertIsNone(handler.user)
        self.assertEqual(handler.path, "/api/roborsr/status")

    def test_video_case_whitelist_and_traversal(self):
        case_id = "g1d_wuji_hand2_1__g1d_school__g1d_bimanual_unscrew"
        handler = Handler("/roborsr/media?case=" + case_id + "&camera=cam_head_right")
        self.assertTrue(roborsr.route(handler))
        self.assertEqual(handler.response[0], "proxy")
        for path in [
            "/roborsr/media?case=../../accounts.sqlite3&camera=cam_head",
            "/roborsr/media?case=" + case_id + "&camera=../../accounts.sqlite3",
        ]:
            with self.subTest(path=path):
                handler = Handler(path)
                self.assertTrue(roborsr.route(handler))
                self.assertEqual(handler.response[0], 400)

    def test_other_apis_and_writes_continue_existing_route(self):
        self.assertFalse(roborsr.route(Handler("/api/me")))
        handler = Handler("/api/roborsr/status")
        handler.command = "POST"
        self.assertFalse(roborsr.route(handler))


if __name__ == "__main__":
    unittest.main()
