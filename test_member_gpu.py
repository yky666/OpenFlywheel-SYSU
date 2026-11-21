import importlib.util
from pathlib import Path
import unittest
import io
import json
import tempfile
from contextlib import nullcontext
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('member_ssh_runtime', Path(__file__).parent / 'ops/shared-ssh/member_ssh.py')
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class MemberGPUTests(unittest.TestCase):
    def setUp(self):
        # Argument construction is a unit test; use real descriptors in a tiny
        # public-root fixture rather than depending on a production installation.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for name in ['IsaacLab', 'curobo']:
            (root / 'third_party' / name).mkdir(parents=True)
        workspace = patch.object(runtime, 'WORKSPACE', root)
        workspace.start()
        self.addCleanup(workspace.stop)

    def test_inventory_does_not_filter_busy_cards_or_reserve_them(self):
        with patch.object(runtime.subprocess, 'check_output', return_value='0, GPU-aaa\n1, GPU-bbb\n') as query:
            rows = runtime.gpu_inventory()
        self.assertEqual([row['index'] for row in rows], [0, 1])
        self.assertEqual(query.call_count, 1)
        self.assertNotIn('choose_gpu', vars(runtime))

    def test_namespace_exposes_all_permitted_cards(self):
        devices = [{'index': i, 'uuid': 'GPU-' + str(i)} for i in range(4)]
        args = runtime.sandbox('member', 'python script.py', {'devices': devices})
        for index in range(4):
            self.assertIn('/dev/nvidia' + str(index), args)
        self.assertEqual(args[args.index('CUDA_VISIBLE_DEVICES') + 1], 'GPU-0,GPU-1,GPU-2,GPU-3')
        self.assertIn('--unshare-all', args)
        self.assertIn('--remount-ro', args)
        self.assertIn('/workspace', args)

    def test_disabled_gpu_namespace_still_hides_devices(self):
        args = runtime.sandbox('member', '')
        self.assertNotIn('--dev-bind', args)
        self.assertEqual(args[args.index('CUDA_VISIBLE_DEVICES') + 1], '')

    def test_existing_members_without_flag_default_to_enabled(self):
        config = {'members': {'member': {'enabled': True, 'fingerprint': 'sample'}}}
        output = io.StringIO()
        with patch.object(runtime, 'locked', return_value=nullcontext()), patch.object(runtime, 'configuration', return_value=config), patch.object(runtime.sys, 'argv', ['entry', 'list']), patch.object(runtime.sys, 'stdout', output):
            self.assertEqual(runtime.main(), 0)
        self.assertTrue(json.loads(output.getvalue())['member']['gpu_access'])


if __name__ == '__main__':
    unittest.main()
