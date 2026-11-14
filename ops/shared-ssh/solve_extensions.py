"""Resolve Kit extensions without starting them or creating a GPU context."""
import json
import os
import re
from pathlib import Path

os.environ['OMNI_KIT_ACCEPT_EULA'] = 'YES'
import isaacsim
import carb.settings
import omni.kit.app

from isaacsim import AppFramework
framework = AppFramework(argv=['--no-window', '--/app/renderer/enabled=false',
    '--/plugins/carb.tasking.plugin/threadCount=4', '--/plugins/omni.tbb.globalcontrol/maxThreadCount=4',
    '--/app/extensions/registryEnabled=false', '--/app/settings/persistent=false',
    '--portable-root', '/tmp/kit-extension-check'])
app = framework.app
settings = carb.settings.get_settings()
settings.set('/app/extensions/registryEnabled', False)
manager = app.get_extension_manager()
sim = Path(isaacsim.__file__).parent
folders = [sim / 'kit/extscore', sim / 'kit/exts', sim / 'exts', sim / 'extscache', sim / 'extsPhysics',
           sim / 'extsDeprecated', sim / 'apps', Path('/workspace/third_party/IsaacLab/apps'),
           Path('/workspace/third_party/IsaacLab/source')]
extra = os.environ.get('BANZHI_EXTENSION_PATH')
if extra:
    folders.append(Path(extra))
for folder in folders:
    if folder.is_dir():
        manager.add_path(str(folder))
for _ in range(3):
    app.update()
experience = Path('/workspace/third_party/IsaacLab/apps/isaaclab.python.kit').read_text()
dependencies = []
section = ''
for line in experience.splitlines():
    if line.startswith('['):
        section = line.strip()
    if section == '[dependencies]' and (match := re.match(r'"([^"]+)"\s*=\s*\{(.*)\}', line)):
        name, options = match.groups()
        if version := re.search(r'version\s*=\s*"([^"]+)"', options):
            name += '-' + version[1]
        dependencies.append(name)
success, solution, error = manager.solve_extensions(dependencies)
names = [item.get('id', item.get('name', str(item))) if isinstance(item, dict) else str(item) for item in solution]
print(json.dumps({'success': success, 'extensions': len(solution), 'error': error,
                  'urdf': [name for name in names if name.startswith('isaacsim.asset.importer.urdf-')],
                  'gpu_context_started': False}), flush=True)
# Kit shutdown can replace Python's failing exit code. No extensions were
# enabled by this resolver; let process teardown release the native framework.
os._exit(0 if success else 1)
