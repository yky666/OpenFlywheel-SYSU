"""Deploy the school platform's fixed workers.dev ingress using scoped credentials."""

import argparse
import json
from pathlib import Path
import urllib.error
import urllib.request
import uuid


HERE = Path(__file__).resolve().parent
ACCOUNT = 'c7c0808bef967ababbbd5e389617b444'
SCRIPT = 'banzhi-school-21197'
arguments = argparse.ArgumentParser()
arguments.add_argument('--token-file', required=True, type=Path)
TOKEN = arguments.parse_args().token_file.read_text().strip()
state_file = HERE / 'deployment.json'


def api(method, path, fields=None, body=None, content_type='application/json'):
    if fields is not None:
        body = json.dumps(fields).encode()
    request = urllib.request.Request(
        'https://api.cloudflare.com/client/v4' + path, body,
        {'Authorization': 'Bearer ' + TOKEN, 'Content-Type': content_type}, method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        details = error.read().decode(errors='replace')
        details = details.replace(TOKEN, '[redacted]')
        raise RuntimeError(f'Cloudflare API {method} {path} returned {error.code}: {details[:1500]}') from None
    if not result.get('success'):
        raise RuntimeError(f'Cloudflare API rejected {method} {path}')
    return result['result']


assert api('GET', '/user/tokens/verify')['status'] == 'active'
prefix = f'/accounts/{ACCOUNT}'
subdomain = api('GET', prefix + '/workers/subdomain').get('subdomain')
if not subdomain:
    subdomain = api('PUT', prefix + '/workers/subdomain', {'subdomain': 'banzhi-yangkaiyuan'})['subdomain']
state = json.loads(state_file.read_text()) if state_file.exists() else {}
existing = api('GET', prefix + '/workers/scripts')
if any(script['id'] == SCRIPT for script in existing) and state.get('script') != SCRIPT:
    raise RuntimeError('The selected Worker name already exists and has no matching local deployment record')
namespaces = api('GET', prefix + '/storage/kv/namespaces?per_page=1000')
title = 'BanzhiFlywheel-Ingress-21197'
namespace = next((item for item in namespaces if item['title'] == title), None)
if namespace is None:
    namespace = api('POST', prefix + '/storage/kv/namespaces', {'title': title})
state.update(account=ACCOUNT, script=SCRIPT, namespace=namespace['id'], origin=f'https://{SCRIPT}.{subdomain}.workers.dev')
state_file.write_text(json.dumps(state, indent=2))
metadata = {
    'main_module': 'worker.mjs', 'compatibility_date': '2026-11-13',
    'bindings': [
        {'type': 'kv_namespace', 'name': 'ROUTING', 'namespace_id': namespace['id']},
    ],
}
boundary = 'banzhi-' + uuid.uuid4().hex
parts = []
for name, filename, content_type, data in [
    ('metadata', None, 'application/json', json.dumps(metadata).encode()),
    ('worker.mjs', 'worker.mjs', 'application/javascript+module', (HERE / 'worker.mjs').read_bytes()),
]:
    disposition = f'form-data; name="{name}"'
    if filename:
        disposition += f'; filename="{filename}"'
    parts.append(f'--{boundary}\r\nContent-Disposition: {disposition}\r\nContent-Type: {content_type}\r\n\r\n'.encode() + data + b'\r\n')
body = b''.join(parts) + f'--{boundary}--\r\n'.encode()
api('PUT', prefix + '/workers/scripts/' + SCRIPT, body=body, content_type='multipart/form-data; boundary=' + boundary)
api('POST', prefix + '/workers/scripts/' + SCRIPT + '/subdomain', {'enabled': True, 'previews_enabled': False})
print(json.dumps({'deployed': True, 'origin': state['origin'], 'script': SCRIPT}))
