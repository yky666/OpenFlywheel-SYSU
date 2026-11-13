"""Keep the fixed Worker address routed to this server's current quick tunnel."""

import json
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request


base = Path('/home/yangkaiyuan/BanzhiFlywheel-data').resolve()
config = json.loads((base / 'platform/fixed-ingress/runtime.json').read_text())
log = base / 'platform/state/public-tunnel.log'
marker = base / 'platform/state/fixed-ingress-upstream.json'


def publish():
    with log.open('rb') as source:
        source.seek(max(0, log.stat().st_size - 128 * 1024))
        text = source.read().decode(errors='replace')
    matches = re.findall(r'https://[a-z0-9-]+\.trycloudflare\.com', text)
    if not matches:
        # A long-running connector can emit enough diagnostics to displace its startup URL.
        with log.open(errors='replace') as source:
            for line in source:
                found = re.findall(r'https://[a-z0-9-]+\.trycloudflare\.com', line)
                if found:
                    matches = found
    if not matches:
        raise RuntimeError('Tunnel has not announced an address')
    origin = matches[-1]
    previous = json.loads(marker.read_text()) if marker.exists() else {}
    if previous.get('upstream') == origin:
        return
    with urllib.request.urlopen(origin, timeout=20) as response:
        if b'BanzhiFlywheel' not in response.read(2 * 1024 * 1024):
            raise RuntimeError('Tunnel platform identity check failed')
    request = urllib.request.Request(
        'https://api.cloudflare.com/client/v4/accounts/' + config['account'] + '/storage/kv/namespaces/' + config['namespace'] + '/values/upstream',
        origin.encode(),
        {'Authorization': 'Bearer ' + config['api_token'], 'Content-Type': 'text/plain'}, method='PUT',
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        assert response.status == 200 and json.load(response)['success']
    result = {'worker_origin': config['worker_origin'], 'upstream': origin, 'updated_at': time.time()}
    temporary = marker.with_suffix('.tmp')
    temporary.write_text(json.dumps(result, indent=2))
    temporary.replace(marker)
    print(json.dumps(result), flush=True)


if '--once' in sys.argv:
    publish()
else:
    while True:
        try:
            publish()
        except Exception as error:
            # Record error types without response bodies, headers or credentials.
            print('Upstream update pending: ' + type(error).__name__, flush=True)
        time.sleep(10)
