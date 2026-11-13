"""Prepare the collaborative source and asset copy before enabling member keys."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import time


base = Path('/home/yangkaiyuan/BanzhiFlywheel-data').resolve()
workspace = base / 'shared-development/BanzhiFlywheel'
workspace.parent.mkdir(mode=0o700, exist_ok=True)
marker = workspace.parent / 'ready.json'
assert not marker.exists(), 'Collaborative workspace is already prepared'
environment = dict(os.environ, GIT_LFS_SKIP_SMUDGE='1', PYTHONDONTWRITEBYTECODE='1')


def clone(source, destination, snapshot_only=False):
    if not destination.exists():
        if snapshot_only:
            destination.mkdir(parents=True)
            subprocess.run(['git', 'init', str(destination)], check=True)
        else:
            subprocess.run(['git', 'clone', '--no-hardlinks', str(source), str(destination)], env=environment, check=True)
    tracked = subprocess.check_output(['git', '-C', str(source), 'ls-files', '-z'])
    # Materialize existing LFS files and preserve the owner's tracked migration fixes.
    subprocess.run(['rsync', '-a', '--from0', '--files-from=-', '--exclude=.agent/', '--exclude=Assets/',
                    '--exclude=.git', '--chmod=Du+rwx,Fu+rw', str(source) + '/', str(destination) + '/'],
                   input=tracked, check=True)
    lfs = source / '.git/lfs'
    if lfs.is_dir():
        subprocess.run(['rsync', '-a', str(lfs) + '/', str(destination / '.git/lfs') + '/'], check=True)
    if snapshot_only:
        subprocess.run(['git', '-C', str(destination), 'add', '-A'], env=environment, check=True)
        subprocess.run(['git', '-C', str(destination), '-c', 'user.name=BanzhiFlywheel Team',
                        '-c', 'user.email=team@school.local', 'commit', '--allow-empty', '-m',
                        'Restore available curobo source snapshot'], env=environment, check=True)


clone(base / 'repo', workspace)
for relative, source in [
    ('BanzhiFlywheelWeb', base / 'school-web'),
    ('XPolicyLab', base / 'repo/XPolicyLab'),
    ('third_party/IsaacLab', base / 'repo/third_party/IsaacLab'),
    ('third_party/curobo', base / 'repo/third_party/curobo'),
]:
    destination = workspace / relative
    # Parent checkout creates empty gitlink directories.
    if destination.is_dir() and not list(destination.iterdir()):
        destination.rmdir()
    clone(source, destination, snapshot_only=relative == 'third_party/curobo')

source_assets = base / 'shared-assets/Assets'
destination_assets = workspace / 'Assets'
if destination_assets.is_symlink():
    destination_assets.unlink()
destination_assets.mkdir(exist_ok=True)
print('Copying shared assets into the writable development copy', flush=True)
subprocess.run(['rsync', '-aH', '--chmod=Du+rwx,Fu+rw', '--info=progress2',
                str(source_assets) + '/', str(destination_assets) + '/'], check=True)
rewritten = 0
for root, directories, files in os.walk(destination_assets, followlinks=False):
    for name in directories + files:
        path = Path(root) / name
        if not path.is_symlink():
            continue
        target = os.readlink(path)
        original = source_assets / path.relative_to(destination_assets)
        resolved = original.resolve(strict=False)
        if resolved.is_relative_to(source_assets):
            destination = destination_assets / resolved.relative_to(source_assets)
            relative = os.path.relpath(destination, path.parent)
            if target != relative:
                path.unlink()
                path.symlink_to(relative)
                rewritten += 1
workspace.chmod(0o700)
link = Path.home() / 'BanzhiFlywheel-team'
if not link.exists() and not link.is_symlink():
    link.symlink_to(workspace)
assert link.resolve() == workspace
result = {'workspace': str(workspace), 'assets_symlinks_rewritten': rewritten, 'prepared_at': time.time()}
marker.write_text(json.dumps(result, indent=2))
print(json.dumps(result), flush=True)
