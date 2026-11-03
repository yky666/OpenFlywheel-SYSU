#!/usr/bin/env bash
# The split platform (SPLIT.md), deployed from a checkout on your machine: the gateway on the public server, the
# datasets backend on the machine with the OSS mount. The simulation backend on 5090-2 stays with ops.sh (r2s).
#
#   split.sh install-gateway     once: python3.11, /opt/r2s-gateway/{releases,state}, two secrets, the systemd unit
#   split.sh install-data        once (and after the DSW instance is rebuilt): dirs, secret from the gateway, the
#                                service and tunnel loops; needs the tunnel key authorized on the gateway host
#   split.sh gateway SHA         this directory of commit SHA -> gateway host, switch, restart; back if it does not come up
#   split.sh data SHA            the same on the datasets host
#   split.sh rollback gateway|data
#   split.sh status
#
# Hosts are ssh aliases: GATEWAY_HOST (Aliyun), DATA_HOST (dsw-1). Code is only this directory (stdlib, no repo
# imports); each release is releases/<sha>/, `current` links the running one, `previous` the one before.
set -euo pipefail
cd "$(dirname "$0")/../.."
GATEWAY_HOST=${GATEWAY_HOST:-Aliyun}
DATA_HOST=${DATA_HOST:-dsw-1}
GW_HOME=/opt/r2s-gateway
DATA_HOME=/root/r2s-data                   # code, secret, loops: the container layer, rebuilt with the instance
DATA_STATE=/mnt/workspace/r2s-data/state   # edits database, inventory, log: on the NAS, kept across rebuilds
ASSETS_ROOT=/mnt/workspace/r2s-assets      # the long-term asset library (ASSET_STORE.md): on the NAS
ASSETS_ARCHIVE=/mnt/data/r2s-assets        # its copy on OSS, brought up to date after each approval
GW_PORT=10081 SIM_PORT=18765 DATA_PORT=18766  # public entry; the two tunnels' ends on the gateway host (127.0.0.1)

die() { echo "split.sh: $*" >&2; exit 1; }
host_of() { case $1 in gateway) echo "$GATEWAY_HOST" ;; data) echo "$DATA_HOST" ;; *) die "gateway or data" ;; esac; }
home_of() { case $1 in gateway) echo "$GW_HOME" ;; data) echo "$DATA_HOME" ;; esac; }

install_gateway() {
  ssh "$GATEWAY_HOST" bash -s <<EOF
set -euo pipefail
command -v python3.11 >/dev/null || dnf -y -q install python3.11
mkdir -p $GW_HOME/releases $GW_HOME/state && chmod 700 $GW_HOME
for s in sim data; do [ -s $GW_HOME/\$s.secret ] || (umask 077; python3.11 -c 'import secrets; print(secrets.token_hex(32))' > $GW_HOME/\$s.secret); done
cat > /etc/systemd/system/r2s-gateway.service <<UNIT
[Unit]
Description=BanzhiFlywheel gateway ($GW_HOME/current, accounts in $GW_HOME/state)
After=network-online.target

[Service]
ExecStart=/usr/bin/python3.11 -u $GW_HOME/current/gateway.py --db $GW_HOME/state/accounts.sqlite3 --host 0.0.0.0 --port $GW_PORT --sim 127.0.0.1:$SIM_PORT --sim-secret $GW_HOME/sim.secret --data 127.0.0.1:$DATA_PORT --data-secret $GW_HOME/data.secret
Restart=always
RestartSec=3
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$GW_HOME/state
PrivateTmp=yes
NoNewPrivileges=yes
MemoryMax=300M
StandardOutput=append:$GW_HOME/state/gateway.log
StandardError=inherit

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable r2s-gateway
echo "gateway installed; secrets in $GW_HOME/{sim,data}.secret; deploy with: split.sh gateway SHA"
EOF
}

install_data() {
  local secret
  secret=$(ssh "$GATEWAY_HOST" cat "$GW_HOME/data.secret" | grep -xE '[0-9a-f]{64}' || true)  # login banners print too
  [ -n "$secret" ] || die "no $GW_HOME/data.secret on $GATEWAY_HOST: run install-gateway first"
  ssh "$DATA_HOST" "umask 077 && mkdir -p $DATA_HOME && cat > $DATA_HOME/gateway.secret" <<<"$secret"
  ssh "$DATA_HOST" bash -s -- "$(ssh -G "$GATEWAY_HOST" | awk '/^hostname /{print $2}')" <<EOF
set -euo pipefail
gw=\$1
mkdir -p $DATA_HOME/releases $DATA_STATE $ASSETS_ROOT && chmod 700 $DATA_HOME
[ -f ~/.ssh/r2s_data_tunnel ] || ssh-keygen -q -t ed25519 -N '' -C r2s-data-tunnel@dsw-1 -f ~/.ssh/r2s_data_tunnel
cat > $DATA_HOME/run.sh <<'RUN'
#!/usr/bin/env bash
# the datasets backend and its reverse tunnel, each restarted when it exits; started by split.sh install-data
cd "\$(dirname "\$0")"
service() {
  while true; do
    python3 -u current/data_service.py --port 8766 --secret gateway.secret --db $DATA_STATE/datasets.sqlite3 \
      --inventory $DATA_STATE/dataset_inventory.json --stats /mnt/data/datasets/_stats \
      --assets-root $ASSETS_ROOT --assets-archive $ASSETS_ARCHIVE >> $DATA_STATE/data_service.log 2>&1
    sleep 3
  done
}
tunnel() {
  while true; do
    ssh -i ~/.ssh/r2s_data_tunnel -o BatchMode=yes -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes \
      -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new \
      -N -R 127.0.0.1:$DATA_PORT:127.0.0.1:8766 root@GATEWAY >> $DATA_STATE/tunnel.log 2>&1
    sleep 5
  done
}
backup() {  # hourly snapshots of 5090-2's platform state, once backup.env says how to reach it (state_backup.sh)
  while [ -f backup.env ]; do
    if bash current/state_backup.sh "\$PWD/backup.env" >> $DATA_STATE/state-backup.log 2>&1; then sleep 3600; else sleep 300; fi
  done
}
service & tunnel & backup & wait
RUN
sed -i "s/root@GATEWAY/root@\$gw/" $DATA_HOME/run.sh
chmod +x $DATA_HOME/run.sh
for pid in \$(pgrep -f "[r]2s-data/run.sh"); do  # its whole process group: the service, tunnel and backup too
  g=\$(ps -o pgid= "\$pid" | tr -d ' ') || continue  # gone with an earlier group
  [ "\$g" = "\$(ps -o pgid= \$\$ | tr -d ' ')" ] && kill "\$pid" || kill -- -"\$g" 2>/dev/null || true
done
sleep 1
setsid nohup $DATA_HOME/run.sh >/dev/null 2>&1 < /dev/null &
echo "authorize on the gateway host (authorized_keys), then check: split.sh status"
echo "restrict,port-forwarding,permitlisten=\"127.0.0.1:$DATA_PORT\",permitopen=\"127.0.0.1:9\",command=\"/bin/false\" \$(cat ~/.ssh/r2s_data_tunnel.pub)"
EOF
}

release() {  # TARGET SHA: unpack this directory of SHA into releases/SHA on the host and point `current` at it
  local target=$1 host home sha
  host=$(host_of "$target") home=$(home_of "$target")
  sha=$(git rev-parse --verify "${2:?usage: split.sh $target SHA}^{commit}")
  git archive "$sha" src/real2sim_platform | ssh "$host" "set -e; d=$home/releases/$sha
    if [ -d \$d ]; then cat >/dev/null; else rm -rf \$d.tmp; mkdir -p \$d.tmp; tar -x -C \$d.tmp --strip-components=2; mv \$d.tmp \$d; fi
    prev=\$(readlink $home/current || true)
    ln -sfn \$d $home/.current.new && mv -T $home/.current.new $home/current
    if [ -n \"\$prev\" ] && [ \"\$prev\" != \$d ]; then echo \$prev > $home/previous; fi"
  echo "$sha"
}

restart() {  # TARGET: restart the service and wait for an unsigned request to be refused (it is up)
  local target=$1
  if [ "$target" = gateway ]; then
    ssh "$GATEWAY_HOST" "systemctl restart r2s-gateway; for i in \$(seq 30); do
      [ \"\$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$GW_PORT/api/me)\" = 401 ] && exit 0; sleep 1; done; exit 1"
  else
    ssh "$DATA_HOST" "pkill -f '[c]urrent/data_service.py' || true; for i in \$(seq 30); do sleep 1
      [ \"\$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8766/api/_health)\" = 401 ] && exit 0; done; exit 1"
  fi
}

deploy() {
  local target=$1 home host
  home=$(home_of "$target") host=$(host_of "$target")
  release "$target" "$2" >/dev/null
  if restart "$target"; then
    echo "running $(ssh "$host" readlink "$home/current")"
  else
    rollback "$target" || true
    die "$2 did not come up on $host; switched back"
  fi
}

rollback() {
  local target=$1 home host
  home=$(home_of "$target") host=$(host_of "$target")
  ssh "$host" "p=\$(cat $home/previous) && c=\$(readlink $home/current) && ln -sfn \$p $home/.current.new &&
    mv -T $home/.current.new $home/current && echo \$c > $home/previous" || die "no previous release on $host"
  restart "$target" && echo "running $(ssh "$host" readlink "$home/current")"
}

status() {
  ssh "$GATEWAY_HOST" "echo gateway: \$(readlink $GW_HOME/current 2>/dev/null || echo none); systemctl is-active r2s-gateway || true
    for p in $SIM_PORT $DATA_PORT; do printf 'tunnel 127.0.0.1:%s ' \$p; ss -ltn | grep -q \"127.0.0.1:\$p \" && echo up || echo down; done"
  ssh "$DATA_HOST" "echo data: \$(readlink $DATA_HOME/current 2>/dev/null || echo none); pgrep -fc '[c]urrent/data_service.py' >/dev/null && echo service up || echo service down"
}

cmd=${1:-}
shift || true
case $cmd in
  install-gateway) install_gateway ;;
  install-data) install_data ;;
  gateway | data) deploy "$cmd" "$@" ;;
  rollback) rollback "${1:?gateway or data}" ;;
  status) status ;;
  *) sed -n '2,/^set -e/{/^set -e/d;s/^# \{0,1\}//;p;}' "$0"; exit 2 ;;
esac
