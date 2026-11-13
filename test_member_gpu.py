import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('member_ssh_runtime', Path(__file__).parent / 'ops/shared-ssh/member_ssh.py')
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class MemberGPUTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.base = patch.object(runtime, 'BASE', Path(self.directory.name))
        self.base.start()
        self.inventory = patch.object(runtime, 'gpu_inventory', return_value=[
            {'index': 0, 'uuid': 'GPU-aaa', 'idle': False},
            {'index': 1, 'uuid': 'GPU-bbb', 'idle': True},
            {'index': 2, 'uuid': 'GPU-ccc', 'idle': True}])
        self.query = self.inventory.start()
        self.config = {'members': {'member': {'gpu_access': True}}}

    def tearDown(self):
        self.inventory.stop()
        self.base.stop()
        self.directory.cleanup()

    def test_disabled_permission_never_queries_devices(self):
        self.config['members']['member']['gpu_access'] = False
        with self.assertRaisesRegex(ValueError, 'disabled'):
            runtime.choose_gpu(self.config, 'member', [])
        self.query.assert_not_called()

    def test_only_idle_unreserved_card_is_assigned(self):
        active = [{'member': 'other', 'gpu': {'uuid': 'GPU-bbb'}}]
        self.assertEqual(runtime.choose_gpu(self.config, 'member', active)['index'], 2)

    def test_one_gpu_session_per_member(self):
        with self.assertRaisesRegex(ValueError, 'one GPU'):
            runtime.choose_gpu(self.config, 'member', [{'member': 'member', 'gpu': {'uuid': 'GPU-bbb'}}])

    def test_busy_cards_fail_closed(self):
        self.query.return_value = [{'index': 0, 'uuid': 'GPU-aaa', 'idle': False}]
        with self.assertRaisesRegex(ValueError, 'No idle GPU'):
            runtime.choose_gpu(self.config, 'member', [])

    def test_gpu_namespace_exposes_only_selected_device(self):
        args = runtime.sandbox('member', 'python script.py', {'index': 2, 'uuid': 'GPU-ccc'})
        self.assertIn('/dev/nvidia2', args)
        self.assertNotIn('/dev/nvidia0', args)
        self.assertNotIn('/dev/nvidia1', args)
        self.assertNotIn('/dev/nvidia3', args)
        self.assertEqual(args[args.index('CUDA_VISIBLE_DEVICES') + 1], 'GPU-ccc')
        self.assertIn('--unshare-all', args)
        self.assertIn('--remount-ro', args)

    def test_cpu_namespace_still_hides_gpu(self):
        args = runtime.sandbox('member', '')
        self.assertNotIn('--dev-bind', args)
        self.assertEqual(args[args.index('CUDA_VISIBLE_DEVICES') + 1], '')

    def test_inventory_requires_no_process_low_memory_and_utilization(self):
        self.inventory.stop()
        self.inventory = patch.object(runtime, 'gpu_inventory', wraps=runtime.gpu_inventory)
        self.inventory.start()
        with patch.object(runtime.subprocess, 'check_output', side_effect=[
                '0, GPU-aaa, 0, 0\n1, GPU-bbb, 1000, 0\n2, GPU-ccc, 0, 40\n3, GPU-ddd, 0, 0\n',
                '', '', '', '12345']):
            self.assertEqual([item['idle'] for item in runtime.gpu_inventory()], [True, False, False, False])


if __name__ == '__main__':
    unittest.main()
