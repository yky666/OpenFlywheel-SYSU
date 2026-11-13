import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from member_ssh_access import MemberSSH


class Handler:
    def __init__(self, user, method='GET', target='/api/member-ssh', data=None):
        self.user, self.command, self.path, self.data = user, method, target, data
        self.store = Mock()
        self.store.users.return_value = [{'username': 'member', 'approved': True, 'guest': False}]

    def body(self):
        return self.data

    def send_json(self, data, status=200, **kwargs):
        self.result = status, data


class MemberSSHTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.helper = Path(self.directory.name) / 'member_ssh.py'
        self.helper.touch()
        self.service = MemberSSH(self.helper)
        self.service.execute = Mock(return_value={'member': {'enabled': True, 'fingerprint': 'sample'}})
        self.owner = {'username': 'owner', 'admin': True}

    def tearDown(self):
        self.directory.cleanup()

    def test_non_admin_and_api_keys_cannot_read_or_mutate(self):
        for user in [None, {'admin': False}, {**self.owner, 'via': 'key'}]:
            for method in ['GET', 'PUT', 'DELETE']:
                handler = Handler(user, method)
                self.assertTrue(self.service.route(handler))
                self.assertEqual(handler.result[0], 403)
        self.service.execute.assert_not_called()

    def test_list_computes_effective_account_access(self):
        handler = Handler(self.owner)
        self.service.route(handler)
        self.assertTrue(handler.result[1]['members']['member']['effective'])
        handler.store.users.return_value[0]['approved'] = False
        self.service.route(handler)
        self.assertFalse(handler.result[1]['members']['member']['effective'])

    def test_rejects_unsafe_names_self_private_and_multiline_keys(self):
        for name, key in [('owner', 'ssh-ed25519 AAAA'), ('../bad', 'ssh-ed25519 AAAA'),
                          ('member', '-----BEGIN OPENSSH PRIVATE KEY-----'),
                          ('member', 'ssh-ed25519 AAAA\nssh-ed25519 BBBB')]:
            handler = Handler(self.owner, 'PUT', '/api/member-ssh?username=' + name, {'public_key': key})
            self.service.route(handler)
            self.assertEqual(handler.result[0], 400)
        self.service.execute.assert_not_called()

    def test_key_staged_privately_and_always_removed(self):
        staged = []
        def execute(action, name, path):
            staged.append(Path(path))
            self.assertEqual(Path(path).read_text(), 'ssh-ed25519 AAAA member')
            self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
            raise ValueError('invalid public key')
        self.service.execute.side_effect = execute
        handler = Handler(self.owner, 'PUT', '/api/member-ssh?username=member', {'public_key': 'ssh-ed25519 AAAA member'})
        self.service.route(handler)
        self.assertEqual(handler.result[0], 400)
        self.assertFalse(staged[0].exists())

    def test_gpu_permission_requires_boolean_and_uses_fixed_arguments(self):
        handler = Handler(self.owner, 'PUT', '/api/member-ssh?username=member', {'gpu_access': 'yes'})
        self.service.route(handler)
        self.assertEqual(handler.result[0], 400)
        self.service.execute.assert_not_called()
        handler = Handler(self.owner, 'PUT', '/api/member-ssh?username=member', {'gpu_access': True})
        self.service.route(handler)
        self.service.execute.assert_called_once_with('gpu', 'member', 'idle')
        self.assertEqual(handler.result[0], 200)

    def test_revoke_uses_fixed_argument_list(self):
        handler = Handler(self.owner, 'DELETE', '/api/member-ssh?username=member')
        self.service.route(handler)
        self.service.execute.assert_called_once_with('revoke', 'member')
        self.assertEqual(handler.result[0], 200)

    def test_missing_helper_reports_unavailable_and_other_paths_untouched(self):
        self.helper.unlink()
        handler = Handler(self.owner)
        self.service.route(handler)
        self.assertEqual(handler.result[0], 503)
        self.assertFalse(self.service.route(Handler(self.owner, target='/api/users')))


if __name__ == '__main__':
    unittest.main()
