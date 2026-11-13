from pathlib import Path
import subprocess


base = Path('/home/yangkaiyuan/BanzhiFlywheel-data').resolve()
assert (base / 'platform/fixed-ingress/runtime.json').stat().st_mode & 0o777 == 0o600
assert (base / 'platform/state/fixed-ingress-upstream.json').is_file()
unit = Path.home() / '.config/systemd/user/banzhi-platform-fixed-ingress.service'
unit.write_text(f'''[Unit]
Description=BanzhiFlywheel fixed address upstream updater
After=network-online.target banzhi-platform-public.service
[Service]
ExecStart={base}/python/bin/python3.11 -u {base}/platform/fixed-ingress/update_upstream.py
Restart=always
RestartSec=10
UMask=0077
NoNewPrivileges=true
StandardOutput=append:{base}/platform/state/fixed-ingress.log
StandardError=inherit
[Install]
WantedBy=default.target
''')
subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
subprocess.run(['systemctl', '--user', 'enable', '--now', 'banzhi-platform-fixed-ingress'], check=True)
print('Fixed ingress updater enabled')
