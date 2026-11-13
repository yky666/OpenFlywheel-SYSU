import tempfile
import unittest
from pathlib import Path

import core


class AccountHandler(core.AccountRoutes):
    def __init__(self, store, user, method, target, data):
        self.store = store
        self.user = user
        self.command = method
        self.path = target
        self.data = data
        self.result = None

    def body(self):
        return self.data

    def send_json(self, value, status=200, **kwargs):
        self.result = status, value


class AccountAccessTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = core.Store(Path(self.directory.name) / "accounts.sqlite3")
        self.store.add_user("owner", "Owner-password-123", admin=True)
        self.store.add_user("member", "Member-password-123")
        self.owner = self.store.check("owner", "Owner-password-123")

    def tearDown(self):
        self.store.db.close()
        self.directory.cleanup()

    def test_suspension_blocks_sessions_and_keys(self):
        session = self.store.open_session("member")
        token, _ = self.store.create_key("member", "test", "write")
        self.assertIsNotNone(self.store.session_user(session))
        self.assertIsNotNone(self.store.key_user(token))
        self.store.edit_user("member", approved=False)
        self.assertIsNone(self.store.session_user(session))
        self.assertIsNone(self.store.key_user(token))
        self.assertEqual(self.store.check("member", "Member-password-123"), {"pending": True})
        self.store.edit_user("member", approved=True)
        self.assertIsNotNone(self.store.key_user(token))

    def test_pending_account_cannot_use_key(self):
        self.store.add_user("pending", "Pending-password-123", approved=False)
        token, _ = self.store.create_key("pending", "test", "read")
        self.assertIsNone(self.store.key_user(token))

    def test_owner_cannot_disable_delete_or_demote_self(self):
        for method, data in [("PUT", {"approved": False}), ("PUT", {"admin": False}), ("DELETE", {})]:
            with self.subTest(method=method, data=data):
                handler = AccountHandler(self.store, self.owner, method, "/api/users?username=owner", data)
                handler.accounts(method)
                self.assertEqual(handler.result[0], 400)
                self.assertTrue(self.store.check("owner", "Owner-password-123")["admin"])

    def test_member_cannot_manage_accounts(self):
        member = self.store.check("member", "Member-password-123")
        for method in ["GET", "POST", "PUT", "DELETE"]:
            with self.subTest(method=method):
                handler = AccountHandler(self.store, member, method, "/api/users?username=owner", {})
                handler.accounts(method)
                self.assertEqual(handler.result[0], 403)

    def test_account_deletion_revokes_credentials(self):
        session = self.store.open_session("member")
        token, _ = self.store.create_key("member", "test", "write")
        self.assertTrue(self.store.remove_user("member"))
        self.assertIsNone(self.store.session_user(session))
        self.assertIsNone(self.store.key_user(token))
        self.assertIsNone(self.store.check("member", "Member-password-123"))

    def test_admin_can_create_and_change_lower_role(self):
        handler = AccountHandler(self.store, self.owner, "POST", "/api/users", {
            "username": "visitor", "password": "Visitor-password-123", "sim": "guest", "datasets": "viewer",
        })
        handler.accounts("POST")
        self.assertEqual(handler.result[0], 200)
        visitor = self.store.check("visitor", "Visitor-password-123")
        self.assertTrue(visitor["guest"])
        self.assertFalse(visitor["admin"])
        handler = AccountHandler(self.store, self.owner, "PUT", "/api/users?username=visitor", {"sim": "member"})
        handler.accounts("PUT")
        self.assertEqual(handler.result[0], 200)
        self.assertFalse(self.store.check("visitor", "Visitor-password-123")["guest"])

    def test_admin_creation_uses_requested_default_password(self):
        handler = AccountHandler(self.store, self.owner, "POST", "/api/users", {
            "username": "new_member", "sim": "member", "datasets": "viewer",
        })
        handler.accounts("POST")
        self.assertEqual(handler.result[0], 200)
        user = self.store.check("new_member", "12345678")
        self.assertIsNotNone(user)
        self.assertFalse(user["admin"])

    def test_explicit_empty_password_is_rejected(self):
        handler = AccountHandler(self.store, self.owner, "POST", "/api/users", {
            "username": "empty_password", "password": "",
        })
        handler.accounts("POST")
        self.assertEqual(handler.result[0], 400)


if __name__ == "__main__":
    unittest.main()
