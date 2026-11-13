from pathlib import Path
import json
import io
import os
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import core
from workspaces import Workspaces, WorkspaceError


class Handler:
    def __init__(self, user, method, target, body=None):
        self.user, self.command, self.path = user, method, target
        self.data = body or {}
        self.headers = {"Content-Length": "0"}
        self.result = None

    def body(self):
        return self.data

    def send_json(self, value, status=200, **kwargs):
        self.result = status, value


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        (self.base / "platform/state").mkdir(parents=True)
        self.accounts = core.Store(self.base / "platform/state/accounts.sqlite3")
        self.accounts.add_user("owner", "owner-password", admin=True)
        self.accounts.add_user("alice", "alice-password")
        self.accounts.add_user("bob", "bob-password")
        self.owner = self.accounts.check("owner", "owner-password")
        self.alice = self.accounts.check("alice", "alice-password")
        self.records = {}
        self.applied = 0
        self.timeout_after_apply = False
        self.service = Workspaces(self.base, self.accounts, self.backend)
        _, self.root = self.service.workspace(self.alice)

    def tearDown(self):
        self.service.db.close()
        self.accounts.db.close()
        self.temporary.cleanup()

    def backend(self, method, target, user, body):
        query = parse_qs(urlparse(target).query)
        if method == "GET":
            return 200, json.dumps(list(self.records.values())).encode()
        identifier = query["id"][0]
        if method == "DELETE":
            self.records.pop(identifier, None)
            self.applied += 1
            if self.timeout_after_apply:
                self.timeout_after_apply = False
                raise TimeoutError("response lost after delete")
            return 200, b"{}"
        self.records[identifier] = {"id": identifier, **self.records.get(identifier, {}), **json.loads(body), "_at": self.applied + 1}
        self.applied += 1
        if self.timeout_after_apply:
            self.timeout_after_apply = False
            raise TimeoutError("response lost after commit")
        return 200, json.dumps(self.records[identifier]).encode()

    def route(self, user, method, target, data=None):
        handler = Handler(user, method, target, data)
        self.assertTrue(self.service.route(handler))
        return handler.result

    def test_private_directory_access(self):
        with self.assertRaises(WorkspaceError):
            self.service.workspace(self.alice, "bob")
        self.service.workspace(self.owner, "alice")
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)

    def test_file_roundtrip_and_traversal_rejection(self):
        self.service.write(self.root, "main.py", "print(1)")
        self.assertEqual(self.service.read(self.root, "main.py"), b"print(1)")
        for path in ["../secret", "/etc/passwd", "folder/../../secret", "folder\\secret"]:
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.service.read(self.root, path)

    def test_symlinks_and_special_files_are_not_read(self):
        (self.root / "outside").symlink_to(self.base, target_is_directory=True)
        with self.assertRaises(OSError):
            self.service.read(self.root, "outside/platform/state/accounts.sqlite3")
        (self.root / "secret").symlink_to(self.base / "platform/state/accounts.sqlite3")
        with self.assertRaises(OSError):
            self.service.read(self.root, "secret")
        os.mkfifo(self.root / "pipe")
        with self.assertRaises(WorkspaceError):
            self.service.read(self.root, "pipe")

    def test_file_audit_contains_digest(self):
        handler = Handler(self.alice, "PUT", "/api/workspaces/file", {"path": "secret.py", "content": "private content"})
        self.service.route(handler)
        self.assertEqual(handler.result[0], 200)
        self.assertNotIn("private content", json.dumps(handler.request_json))
        self.assertIn("sha256", handler.request_json)

    def test_readonly_guest_cannot_write(self):
        status, _ = self.route({**self.alice, "guest": True}, "PUT", "/api/workspaces/file", {"path": "main.py", "content": "x"})
        self.assertEqual(status, 403)

    def test_submission_waits_for_admin(self):
        proposal = self.service.submit(self.alice, "task", "test-task", {"description": "proposal"})
        self.assertFalse(self.records)
        with self.assertRaises(WorkspaceError):
            self.service.review(self.alice, proposal["id"], True, "")
        result = self.service.review(self.owner, proposal["id"], True, "approved")
        self.assertEqual(result["status"], "approved")
        self.assertEqual(self.records["test-task"]["submitter"], "alice")
        self.assertEqual(self.applied, 1)
        with self.assertRaises(WorkspaceError):
            self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(self.applied, 1)

    def test_rejection_preserves_platform(self):
        proposal = self.service.submit(self.alice, "task", "test-task", {})
        self.service.review(self.owner, proposal["id"], False, "needs work")
        self.assertFalse(self.records)

    def test_changed_record_requires_new_review(self):
        self.records["task"] = {"id": "task", "_at": 1}
        proposal = self.service.submit(self.alice, "task", "task", {"name": "update"})
        self.records["task"]["_at"] = 2
        with self.assertRaises(WorkspaceError):
            self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(self.applied, 0)

    def test_retry_after_committed_response_loss_is_idempotent(self):
        proposal = self.service.submit(self.alice, "task", "task", {"name": "update"})
        self.timeout_after_apply = True
        with self.assertRaises(TimeoutError):
            self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(self.service.review(self.owner, proposal["id"], True, "")["status"], "approved")
        self.assertEqual(self.applied, 1)

    def test_api_key_cannot_approve(self):
        proposal = self.service.submit(self.alice, "task", "task", {})
        with self.assertRaises(WorkspaceError):
            self.service.review({**self.owner, "via": "key"}, proposal["id"], True, "")

    def test_gpu_job_waits_for_admin_and_can_be_cancelled(self):
        self.service.write(self.root, "main.py", "print(1)")
        job = self.service.create_job(self.alice, "main.py", [], 0)
        self.assertEqual(job["status"], "pending_gpu_review")
        self.assertEqual(self.route(self.alice, "POST", "/api/workspaces/job-action", {"id": job["id"], "action": "approve"})[0], 403)
        self.assertEqual(self.route(self.alice, "POST", "/api/workspaces/job-action", {"id": job["id"], "action": "cancel"})[0], 200)

    def test_job_and_submission_visibility(self):
        self.service.submit(self.alice, "task", "alice-task", {})
        bob = self.accounts.check("bob", "bob-password")
        self.service.submit(bob, "task", "bob-task", {})
        self.assertEqual(len(self.route(self.alice, "GET", "/api/workspaces/state")[1]["proposals"]), 1)
        self.assertEqual(len(self.route(self.owner, "GET", "/api/workspaces/state")[1]["proposals"]), 2)
        self.assertEqual(self.route(self.alice, "GET", "/api/workspaces/state?username=bob")[0], 403)

    def upload(self, payload=b"sample", length=None):
        with patch("workspaces.shutil.disk_usage", return_value=SimpleNamespace(free=1024**4)):
            return self.service.submit_upload(self.alice, "/api/photo?kind=scene&id=example&name=photo.png", "image/png", io.BytesIO(payload), len(payload) if length is None else length)

    def test_upload_is_immutable_and_waits_for_review(self):
        proposal = self.upload()
        payload = self.service.uploads_root / proposal["id"]
        self.assertEqual(payload.read_bytes(), b"sample")
        self.assertEqual(payload.stat().st_mode & 0o777, 0o400)
        applied = []
        def receive(method, target, user, body, content_type):
            applied.append(body.read())
            return 200, b"{}"
        self.service.backend_call = receive
        self.assertFalse(applied)
        self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(applied, [b"sample"])

    def test_incomplete_upload_cleans_reservation_and_file(self):
        with self.assertRaises(WorkspaceError):
            self.upload(b"partial", 20)
        self.assertEqual(self.service.reserved_upload_bytes, 0)
        self.assertFalse(list(self.service.uploads_root.iterdir()))
        self.assertFalse(self.service.records("proposal"))

    def test_upload_does_not_retry_unknown_post(self):
        proposal = self.upload()
        attempts = []
        def timeout(*args):
            attempts.append(True)
            raise TimeoutError("result unknown")
        self.service.backend_call = timeout
        with self.assertRaises(TimeoutError):
            self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(self.service.get("proposal", proposal["id"])["status"], "apply_unknown")
        with self.assertRaises(WorkspaceError):
            self.service.review(self.owner, proposal["id"], True, "")
        resolved = self.service.review(self.owner, proposal["id"], True, "checked", "applied")
        self.assertEqual(resolved["status"], "approved")
        self.assertEqual(len(attempts), 1)

    def test_delete_retry_after_response_loss(self):
        self.records["task"] = {"id": "task", "_at": 1}
        proposal = self.service.submit(self.alice, "task", "task", {}, "DELETE")
        self.timeout_after_apply = True
        with self.assertRaises(TimeoutError):
            self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(self.service.review(self.owner, proposal["id"], True, "")["status"], "approved")
        self.assertEqual(self.applied, 1)

    def test_json_operation_waits_for_review(self):
        payload = b'{"value":1}'
        proposal = self.service.submit_upload(self.alice, "/api/task-action", "application/json", io.BytesIO(payload), len(payload), {"value": 1})
        applied = []
        def receive(method, target, user, body, content_type):
            applied.append((method, target, body.read()))
            return 200, b"{}"
        self.service.backend_call = receive
        self.assertFalse(applied)
        self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(applied, [("POST", "/api/task-action", payload)])

    def test_delete_operation_uses_delete_backend_method(self):
        proposal = self.service.submit_upload(self.alice, "/api/photo?kind=scene&id=example&name=photo.png", "application/json", io.BytesIO(b"{}"), 2, {}, "DELETE")
        applied = []
        def receive(method, target, user, body, content_type):
            applied.append((method, body))
            return 200, b"{}"
        self.service.backend_call = receive
        self.service.review(self.owner, proposal["id"], True, "")
        self.assertEqual(applied, [("DELETE", None)])

    def test_operation_rejects_account_and_internal_routes(self):
        for target in ("/api/users", "/api/keys", "/api/_health", "http://example.com/api/photo"):
            with self.subTest(target=target), self.assertRaises(WorkspaceError):
                self.service.submit_upload(self.alice, target, "application/json", io.BytesIO(b"{}"), 2, {})


if __name__ == "__main__":
    unittest.main()
