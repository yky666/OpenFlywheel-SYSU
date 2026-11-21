import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('member_sim_runtime', Path(__file__).parent / 'ops/shared-ssh/member_ssh.py')
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class MemberSimulationTests(unittest.TestCase):
    @unittest.skipUnless(
        (runtime.BASE / 'envs/RoboDojo/bin/python').exists()
        and (runtime.INSTALL / 'bwrap').exists()
        and runtime.WORKSPACE.is_dir(),
        'Requires the installed trusted member sandbox; exercised on 21197',
    )
    def test_real_namespace_imports_version_and_writable_kit_state(self):
        # Environment path is installed by the trusted runtime, not guessed from a package hierarchy.
        sim = runtime.BASE / 'envs/RoboDojo/lib/python3.11/site-packages/isaacsim'
        program = "import isaaclab,curobo,json,os,tomllib;from pathlib import Path;sim=Path(" + repr(str(sim)) + ");"
        program += "assert tomllib.loads((sim/'exts/isaacsim.asset.importer.urdf/config/extension.toml').read_text())['package']['version']=='2.4.31';"
        program += "p=sim/'kit/data/probe.txt';p.write_text('ok');assert p.read_text()=='ok';"
        program += "assert Path('/etc/os-release').exists();assert os.environ['OMNI_KIT_ACCEPT_EULA']=='YES';"
        program += "assert not Path('/home/yangkaiyuan/.ssh/authorized_keys').exists();assert not Path('/home/yangkaiyuan/.config/banzhi-github/credentials').exists();"
        program += "assert os.statvfs('/tmp').f_bavail*os.statvfs('/tmp').f_frsize>=1024**3;print('member-sim-ready')"
        command = runtime.sandbox('probe', 'python -c ' + shlex.quote(program))
        result = subprocess.run(command, pass_fds=command.descriptors,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('member-sim-ready', result.stdout)
        # A namespace overlay must not replace the shared pip package globally.
        manifest = sim / 'exts/isaacsim.asset.importer.urdf/config/extension.toml'
        self.assertIn('2.4.30', manifest.read_text())

    def test_dependency_alias_cannot_escape_public_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'third_party').mkdir()
            (root / 'third_party/IsaacLab').symlink_to('/etc')
            with patch.object(runtime, 'WORKSPACE', root):
                with self.assertRaisesRegex(ValueError, 'within the shared workspace'):
                    runtime.sandbox('probe', 'true')


if __name__ == '__main__':
    unittest.main()
