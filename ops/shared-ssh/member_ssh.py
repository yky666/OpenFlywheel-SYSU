#!/usr/bin/python3
"""Owner-managed forced SSH sessions confined to the team's development tree."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid


os.umask(0o077)
OWNER_HOME = Path('/home/yangkaiyuan')
BASE = (OWNER_HOME / 'BanzhiFlywheel-data').resolve()
WORKSPACE = BASE / 'shared-development/BanzhiFlywheel'
PRIVATE = OWNER_HOME / '.config/banzhi-member-ssh'
STATE = OWNER_HOME / '.local/state/banzhi-member-ssh'
INSTALL = OWNER_HOME / '.local/lib/banzhi-member-ssh'
CONFIG = PRIVATE / 'members.json'
BEGIN = '# BEGIN BANZHI MANAGED MEMBER KEYS'
END = '# END BANZHI MANAGED MEMBER KEYS'
MEMBER = re.compile(r'[a-zA-Z][a-zA-Z0-9_-]{1,31}\Z')


@contextmanager
def locked():
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (PRIVATE / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def atomic(path, data):
    descriptor, temporary = tempfile.mkstemp(prefix='.update-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def configuration():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {'members': {}, 'frozen': False}


def save(config):
    atomic(CONFIG, json.dumps(config, indent=2))


def audit(event, **fields):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / 'audit.jsonl').open('a') as output:
        output.write(json.dumps({'event': event, 'at': time.time(), **fields}) + '\n')


def account_enabled(member):
    uri = 'file:' + str(BASE / 'platform/state/accounts.sqlite3') + '?mode=ro'
    with sqlite3.connect(uri, uri=True, timeout=3) as database:
        row = database.execute('SELECT approved,guest FROM users WHERE username=?', (member,)).fetchone()
    return bool(row and row[0] and not row[1])


def allowed(config, member):
    return not config.get('frozen') and config['members'].get(member, {}).get('enabled') and account_enabled(member)


def sessions():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    result = []
    for path in STATE.glob('session-*.json'):
        item = json.loads(path.read_text())
        process = Path('/proc') / str(item['pid'])
        try:
            command = (process / 'cmdline').read_bytes()
        except FileNotFoundError:
            path.unlink(missing_ok=True)
            continue
        if process.stat().st_uid != os.getuid() or str(INSTALL / 'member_ssh.py').encode() not in command:
            path.unlink(missing_ok=True)
            continue
        result.append(item)
    return result


def stop(unit):
    if not re.fullmatch(r'banzhi-ssh-[0-9a-f]{32}', unit):
        raise ValueError('Invalid session unit')
    subprocess.run(['systemctl', '--user', 'stop', unit], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)


def rewrite_keys(config):
    path = OWNER_HOME / '.ssh/authorized_keys'
    existing = path.read_text()
    if BEGIN in existing:
        start, remainder = existing.split(BEGIN, 1)
        _, finish = remainder.split(END, 1)
        unmanaged = start.rstrip('\n') + '\n' + finish.lstrip('\n')
    else:
        unmanaged = existing
    rows = []
    for member, record in sorted(config['members'].items()):
        if record['enabled']:
            key = record['key']
            if key.split()[1] in unmanaged:
                raise ValueError('This member key is already present outside the managed restrictions')
            forced = f'/usr/bin/python3 -I {INSTALL}/member_ssh.py serve {member}'
            rows.append(f'restrict,pty,command="{forced}" {key}\n')
    atomic(path, unmanaged.rstrip('\n') + '\n' + BEGIN + '\n' + ''.join(rows) + END + '\n')


def gpu_inventory():
    output = subprocess.check_output(['nvidia-smi', '--query-gpu=index,uuid',
                                      '--format=csv,noheader'], text=True, timeout=10)
    rows = []
    for line in output.splitlines():
        index, identity = [part.strip() for part in line.split(',')]
        if not index.isdigit() or not re.fullmatch(r'GPU-[0-9a-fA-F-]+', identity):
            raise ValueError('Invalid GPU identity')
        if Path('/dev', 'nvidia' + index).exists():
            rows.append({'index': int(index), 'uuid': identity})
    return rows


class SandboxCommand(list):
    """Keep dependency directories pinned until bubblewrap has mounted them."""
    def __init__(self, values, descriptors):
        super().__init__(values)
        self.descriptors = descriptors

    def close(self):
        for descriptor in self.descriptors:
            try:
                os.close(descriptor)
            except OSError:
                pass
        self.descriptors = []

    def __del__(self):
        self.close()


def public_dependency(name):
    descriptor = os.open(WORKSPACE, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in ['third_party', name]:
            next_descriptor = os.open(component, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor
    except OSError:
        os.close(descriptor)
        raise ValueError('Development dependency must remain within the shared workspace') from None


def sandbox(member, command, gpu=None):
    descriptors = []
    python = BASE / 'envs/RoboDojo/bin/python'
    result = [str(INSTALL / 'bwrap'), '--unshare-all', '--unshare-user', '--disable-userns',
              '--assert-userns-disabled', '--die-with-parent', '--new-session', '--cap-drop', 'ALL', '--clearenv',
              '--setenv', 'PATH', str(python.parent) + ':/usr/bin:/bin', '--setenv', 'HOME', '/workspace',
              '--setenv', 'USER', member, '--setenv', 'LOGNAME', member,
              '--setenv', 'TERM', os.environ.get('TERM', 'xterm-256color'),
              '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'TMPDIR', '/tmp',
              '--setenv', 'OMNI_KIT_ACCEPT_EULA', 'YES',
              '--setenv', 'PYTHONPATH', '/workspace:/workspace/XPolicyLab',
              '--setenv', 'PXR_WORK_THREAD_LIMIT', '4',
              '--setenv', 'PYTHONDONTWRITEBYTECODE', '1', '--setenv', 'CUDA_VISIBLE_DEVICES', ','.join(item['uuid'] for item in gpu['devices']) if gpu else '',
              '--setenv', 'OPENBLAS_NUM_THREADS', '2', '--setenv', 'OMP_NUM_THREADS', '2',
              '--setenv', 'MKL_NUM_THREADS', '2', '--setenv', 'GIT_AUTHOR_NAME', member,
              '--setenv', 'GIT_COMMITTER_NAME', member, '--setenv', 'GIT_AUTHOR_EMAIL', member + '@school.local',
              '--setenv', 'GIT_COMMITTER_EMAIL', member + '@school.local']
    for path in ['/usr', '/bin', '/lib']:
        result += ['--ro-bind', path, path]
    for path in ['/lib64', '/etc/ld.so.cache', '/etc/passwd', '/etc/group', '/etc/nsswitch.conf', '/etc/localtime', '/etc/os-release']:
        result += ['--ro-bind-try', path, path]
    for path in [BASE / 'python', BASE / 'envs/RoboDojo']:
        result += ['--ro-bind', str(path), str(path)]
    # Editable installs retain their original absolute paths. Map those aliases to
    # public development copies rather than exposing the administrator checkout.
    for name in ['IsaacLab', 'curobo']:
        try:
            descriptor = public_dependency(name)
        except ValueError:
            for opened in descriptors:
                os.close(opened)
            raise
        descriptors.append(descriptor)
        result += ['--ro-bind-fd', str(descriptor), str(BASE / 'repo/third_party' / name)]
    sim = BASE / 'envs/RoboDojo/lib/python3.11/site-packages/isaacsim'
    urdf = BASE / 'dependencies/isaac-exts/isaacsim.asset.importer.urdf-2.4.31'
    # Use the recovered, API-compatible extension only in this namespace. The
    # shared pip environment keeps its original bundled 2.4.30 unchanged.
    result += ['--ro-bind', str(urdf), str(sim / 'exts/isaacsim.asset.importer.urdf')]
    for name in ['data', 'logs', 'cache']:
        result += ['--size', '536870912', '--tmpfs', str(sim / 'kit' / name)]
    result += ['--proc', '/proc', '--dev', '/dev', '--size', '536870912', '--tmpfs', '/dev/shm',
               '--size', '1073741824', '--tmpfs', '/tmp',
               '--bind', str(WORKSPACE), '/workspace']
    if gpu:
        for name in ['nvidiactl', 'nvidia-uvm', 'nvidia-uvm-tools', 'nvidia-modeset'] + ['nvidia' + str(item['index']) for item in gpu['devices']]:
            path = '/dev/' + name
            if Path(path).exists():
                result += ['--dev-bind', path, path]
        result += ['--ro-bind-try', '/sys', '/sys',
                   '--ro-bind-try', '/proc/driver/nvidia', '/proc/driver/nvidia',
                   '--ro-bind-try', '/etc/vulkan', '/etc/vulkan',
                   '--ro-bind-try', '/usr/share/vulkan', '/usr/share/vulkan']
    result += ['--remount-ro', '/', '--chdir', '/workspace', '/bin/bash', '--noprofile', '--norc']
    if command:
        result += ['-c', command]
    return SandboxCommand(result, descriptors)


def serve(member):
    if not MEMBER.fullmatch(member):
        raise ValueError('Invalid member')
    original = os.environ.get('SSH_ORIGINAL_COMMAND', '')
    if len(original) > 16384:
        raise ValueError('SSH command is too long')
    if not WORKSPACE.is_dir():
        raise ValueError('Shared workspace is unavailable')
    identifier = uuid.uuid4().hex
    unit = 'banzhi-ssh-' + identifier
    session_file = STATE / ('session-' + identifier + '.json')
    gpu_requested = original == 'banzhi-gpu' or original.startswith('banzhi-gpu ')
    if gpu_requested:
        original = original[len('banzhi-gpu'):].lstrip()
    with locked():
        config = configuration()
        if not allowed(config, member):
            raise ValueError('Member access is disabled or awaiting platform approval')
        active = sessions()
        if len(active) >= 8 or sum(item['member'] == member for item in active) >= 4:
            raise ValueError('SSH session limit reached')
        gpu_allowed = config['members'][member].get('gpu_access', True)
        if gpu_requested and not gpu_allowed:
            raise ValueError('GPU access is disabled by the administrator')
        devices = gpu_inventory() if gpu_allowed else []
        gpu = {'devices': devices} if devices else None
        item = {'member': member, 'pid': os.getpid(), 'unit': unit, 'started': time.time(), 'gpu': gpu}
        atomic(session_file, json.dumps(item))
    if gpu:
        if sys.stdin.isatty() or gpu_requested:
            print('GPU access enabled: host cards ' + ', '.join(str(item['index']) for item in gpu['devices']), file=sys.stderr)
    execution = ['systemd-run', '--user', '--quiet', '--wait', '--collect', '--unit=' + unit,
                 '--pty' if sys.stdin.isatty() else '--pipe',
                 '-p', 'MemoryMax=32G' if gpu else 'MemoryMax=4G',
                 '-p', 'CPUQuota=400%' if gpu else 'CPUQuota=200%', '-p', 'TasksMax=1024' if gpu else 'TasksMax=128',
                 '-p', 'RuntimeMaxSec=28800', '-p', 'UMask=0077',
                 '--', '/usr/bin/python3', '-I', str(INSTALL / 'member_ssh.py'),
                 'sandbox-exec', member, json.dumps(gpu), original]
    process = None
    interrupted = False

    def disconnect(signum, frame):
        nonlocal interrupted
        interrupted = True

    for signum in [signal.SIGTERM, signal.SIGHUP, signal.SIGINT]:
        signal.signal(signum, disconnect)
    audit('session_started', **item, command_sha256=hashlib.sha256(original.encode()).hexdigest())
    try:
        process = subprocess.Popen(execution)
        while process.poll() is None:
            try:
                config = configuration()
                valid = allowed(config, member) and (not gpu or config['members'][member].get('gpu_access', True))
            except (OSError, sqlite3.Error, ValueError):
                valid = False
            if interrupted or not valid or shutil.disk_usage(WORKSPACE).free < 20 * 1024**3:
                stop(unit)
            time.sleep(0.5)
        return process.returncode
    finally:
        stop(unit)
        session_file.unlink(missing_ok=True)
        audit('session_finished', member=member, unit=unit, returncode=process.returncode if process else None)


def snapshot():
    with locked():
        config = configuration()
        if config.get('frozen'):
            raise ValueError('A review snapshot is already being prepared')
        config['frozen'] = True
        save(config)
        active = sessions()
    try:
        deadline = time.monotonic() + 30
        while active:
            for session in active:
                stop(session['unit'])
            if time.monotonic() > deadline:
                raise ValueError('SSH sessions are still closing, retry the review snapshot')
            time.sleep(0.5)
            with locked():
                active = sessions()
        folder = BASE / 'team-reviews' / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8])
        folder.parent.mkdir(mode=0o700, exist_ok=True)
        shutil.copytree(WORKSPACE, folder, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '.agent', 'Assets', '__pycache__', '*.pyc'))
        files = {}
        external_references = {}
        for root, directories, names in os.walk(folder, followlinks=False):
            for name in directories + names:
                path = Path(root) / name
                if path.is_symlink():
                    if not path.resolve(strict=False).is_relative_to(folder):
                        external_references[str(path.relative_to(folder))] = os.readlink(path)
                        path.unlink()
                elif path.is_file():
                    digest = hashlib.sha256()
                    with path.open('rb') as source:
                        while chunk := source.read(1024 * 1024):
                            digest.update(chunk)
                    files[str(path.relative_to(folder))] = digest.hexdigest()
        metadata = {'source': str(WORKSPACE), 'files': files, 'external_references_omitted': external_references,
                    'created': time.time()}
        manifest = folder.parent / (folder.name + '.json')
        atomic(manifest, json.dumps(metadata, indent=2))
        for root, directories, names in os.walk(folder):
            for name in names:
                path = Path(root) / name
                if not path.is_symlink():
                    path.chmod(0o555 if path.stat().st_mode & 0o111 else 0o444)
            Path(root).chmod(0o555)
        audit('review_snapshot', folder=str(folder), files=len(files))
        print(json.dumps({'review_snapshot': str(folder), 'manifest': str(manifest), 'files': len(files),
                          'external_references_omitted': len(external_references)}))
    finally:
        with locked():
            config = configuration()
            config['frozen'] = False
            save(config)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ['serve', 'revoke']:
        commands.add_parser(action).add_argument('member')
    add = commands.add_parser('add')
    add.add_argument('member')
    add.add_argument('public_key', type=Path)
    add.add_argument('--gpu', choices=['all', 'idle', 'off'])
    gpu_command = commands.add_parser('gpu')
    gpu_command.add_argument('member')
    gpu_command.add_argument('mode', choices=['all', 'idle', 'off'])
    child = commands.add_parser('sandbox-exec')
    child.add_argument('member')
    child.add_argument('gpu_json')
    child.add_argument('command')
    for action in ['list', 'sessions', 'snapshot']:
        commands.add_parser(action)
    arguments = parser.parse_args()
    if arguments.action == 'sandbox-exec':
        command = sandbox(arguments.member, arguments.command, json.loads(arguments.gpu_json))
        for descriptor in command.descriptors:
            os.set_inheritable(descriptor, True)
        os.execv(command[0], command)
    if arguments.action == 'serve':
        return serve(arguments.member)
    if arguments.action == 'snapshot':
        snapshot()
        return 0
    if arguments.action == 'sessions':
        with locked():
            print(json.dumps(sessions(), indent=2))
        return 0
    with locked():
        config = configuration()
        if arguments.action == 'list':
            print(json.dumps({name: {'enabled': record['enabled'], 'fingerprint': record['fingerprint'],
                                    'gpu_access': bool(record.get('gpu_access', True))}
                              for name, record in config['members'].items()}, indent=2))
            return 0
        member = arguments.member
        key_changed = False
        if not MEMBER.fullmatch(member):
            raise ValueError('Invalid member name')
        if arguments.action == 'gpu':
            if member not in config['members']:
                raise ValueError('Register the member SSH key first')
            if arguments.mode != 'off' and not account_enabled(member):
                raise ValueError('Approve a non-guest platform account first')
            config['members'][member]['gpu_access'] = arguments.mode != 'off'
            save(config)
            if arguments.mode == 'off':
                for item in sessions():
                    if item['member'] == member and item.get('gpu'):
                        stop(item['unit'])
            audit('member_gpu', member=member, enabled=arguments.mode != 'off')
            print(json.dumps({'member': member, 'gpu_access': arguments.mode != 'off'}))
            return 0
        if arguments.action == 'add':
            key = arguments.public_key.read_text().strip()
            if '\n' in key or not re.fullmatch(r'(ssh-ed25519|ssh-rsa) [A-Za-z0-9+/=]+(?: [^\r\n]*)?', key):
                raise ValueError('Expected one complete SSH public key')
            checked = subprocess.check_output(['ssh-keygen', '-lf', '-'], input=key, text=True).strip()
            if not account_enabled(member):
                raise ValueError('Create and approve this platform member first')
            for name, record in config['members'].items():
                if name != member and record['key'].split()[1] == key.split()[1]:
                    raise ValueError('This public key is already assigned to another member')
            previous = config['members'].get(member)
            key_changed = bool(previous and previous['key'].split()[1] != key.split()[1])
            gpu_access = previous.get('gpu_access', True) if previous else True
            if arguments.gpu is not None:
                gpu_access = arguments.gpu != 'off'
            config['members'][member] = {'key': key, 'fingerprint': checked, 'enabled': True, 'gpu_access': gpu_access}
        else:
            if member not in config['members']:
                raise ValueError('Member key is not registered')
            config['members'][member]['enabled'] = False
        rewrite_keys(config)
        save(config)
        active = [item for item in sessions() if item['member'] == member]
    if arguments.action == 'revoke' or key_changed:
        for item in active:
            stop(item['unit'])
    audit('member_' + arguments.action, member=member)
    print(json.dumps({'member': member, 'enabled': arguments.action == 'add'}))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        print('BanzhiFlywheel SSH: ' + str(error), file=sys.stderr)
        sys.exit(1)
