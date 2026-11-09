#!/usr/bin/env bash
# Deploy / update the 5090 Slurm pilot from an admin machine that has the ~/.ssh/config aliases 5090-10..15.
#   bash scripts/cluster/deploy/deploy.sh            everything (idempotent; keeps keys, DB password and secrets)
#   bash scripts/cluster/deploy/deploy.sh tools      only robodojo-job, prolog/epilog, the gateway and login-node tools
#   bash scripts/cluster/deploy/deploy.sh config     only slurm.conf / gres.conf / cgroup.conf, QOS, then reconfigure
# The debs come from build_slurm.sh, run once on BUILD_HOST.
set -euo pipefail
cd "$(dirname "$0")"
CTL=5090-10
CTL_IP=192.168.0.24
NODES=(5090-10 5090-11 5090-12 5090-13 5090-14 5090-15)
DEBUG=5090-10  # login node: users ssh here; its cards form the debug partition, the rest the gpu (training) partition
BUILD_HOST=${BUILD_HOST:-5090-13}
VER=26.05.5
SLURM_API=v0.0.45
SLURM_UID=64030
OBSUTIL_URL=https://obs-community.obs.cn-north-1.myhuaweicloud.com/obsutil/current/obsutil_linux_amd64.tar.gz
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
on() { local h=$1; shift; ssh -o BatchMode=yes "$h" "$@"; }
each() { local pids=() h; for h in "${NODES[@]}"; do (on "$h" "$@" 2>&1 | sed "s/^/[$h] /") & pids+=($!); done; for p in "${pids[@]}"; do wait "$p"; done; }

HOSTS_BLOCK= NODE_LIST= TRAIN_LIST= ALIAS=
for h in "${NODES[@]}"; do
  read -r name ip < <(on "$h" 'echo $(hostname) $(ip -4 -o addr show ens3 | awk "{print \$4}" | cut -d/ -f1)')
  [ "$h" = $CTL ] && CTL_HOST=$name
  if [ "$h" = $DEBUG ]; then DEBUG_NAME=$name; else TRAIN_LIST+="${TRAIN_LIST:+,}$name"; fi
  HOSTS_BLOCK+="$ip $name $h"$'\n'
  NODE_LIST+="${NODE_LIST:+,}$name"
  ALIAS+="$name=$h,"
done

install_configs() {
  # before slurmdbd exists (first deploy) this fails; the accounting step below adds the QOS again
  on $CTL 'sacctmgr -i add qos debug >/dev/null 2>&1; sacctmgr -i modify qos debug set MaxTRESPerUser=gres/gpu=4 Flags=DenyOnLimit >/dev/null 2>&1' || true
  sed -e "s/@CTL_HOST@/$CTL_HOST/" -e "s/@CTL_IP@/$CTL_IP/g" -e "s/@NODES@/$NODE_LIST/" \
    -e "s/@TRAIN_NODES@/$TRAIN_LIST/" -e "s/@DEBUG_NODE@/$DEBUG_NAME/" \
    -e "s#@PROCTRACK@#proctrack/cgroup#" -e "s#@TASK@#task/cgroup,task/affinity#" conf/slurm.conf >"$TMP/slurm.conf"
  for h in "${NODES[@]}"; do scp -q "$TMP/slurm.conf" conf/gres.conf conf/cgroup.conf "$h:/etc/slurm/"; done
}

install_tools() {
  for h in "${NODES[@]}"; do
    scp -q ../node/robodojo-job "$h:/usr/local/bin/robodojo-job"
    scp -q conf/prolog.sh conf/epilog.sh "$h:/etc/slurm/"
    on "$h" 'chmod 755 /usr/local/bin/robodojo-job /etc/slurm/prolog.sh /etc/slurm/epilog.sh'
  done
  on $CTL 'mkdir -p /opt/robodojo-cluster'
  scp -q ../gateway/slurm_gateway.py "$CTL:/opt/robodojo-cluster/"
  scp -q conf/robodojo-slurm-gateway.service "$CTL:/etc/systemd/system/"
  on $CTL 'systemctl daemon-reload; systemctl restart robodojo-slurm-gateway 2>/dev/null || true'
  scp -q ../node/rdev "$DEBUG:/usr/local/bin/rdev"
  scp -q ../slurm.py "$DEBUG:/usr/local/bin/rjob"
  on $DEBUG "chmod 755 /usr/local/bin/rdev /usr/local/bin/rjob"
  # the agent skill users link from ~/.claude/skills etc.; written on the NFS server side (/shared is root-squashed)
  on $CTL 'install -d -m 755 /scratch/shared/skills/robodojo-slurm && cat >/scratch/shared/skills/robodojo-slurm/SKILL.md && chmod 644 /scratch/shared/skills/robodojo-slurm/SKILL.md' <../SKILL.md
}

case ${1:-all} in
  tools) install_tools; exit ;;
  config) install_configs; on $CTL 'scontrol reconfigure && sinfo -o "%P %D %N %T"'; exit ;;
esac

echo "== base setup (/scratch, /shared, munge)"
on $CTL "bash -s $CTL_IP controller" <node_setup.sh | tail -2
for h in "${NODES[@]:1}"; do on "$h" "bash -s $CTL_IP" <node_setup.sh | tail -1; done

echo "== hosts, slurm user, packages"
each "sed -i '/# robodojo-slurm begin/,/# robodojo-slurm end/d' /etc/hosts && printf '# robodojo-slurm begin\n%s\n# robodojo-slurm end\n' '$HOSTS_BLOCK' >>/etc/hosts
  getent group slurm >/dev/null || groupadd -g $SLURM_UID slurm
  getent passwd slurm >/dev/null || useradd -u $SLURM_UID -g slurm -d /var/lib/slurm -s /usr/sbin/nologin -r slurm
  mkdir -p /etc/slurm /var/spool/slurmd /var/log/slurm /etc/robodojo-cluster && chown slurm:slurm /var/log/slurm"
on "$BUILD_HOST" "cd /root/slurm-build/debs && tar cf - slurm-smd_${VER}-1_amd64.deb slurm-smd-client_${VER}-1_amd64.deb slurm-smd-slurmd_${VER}-1_amd64.deb slurm-smd-slurmctld_${VER}-1_amd64.deb slurm-smd-slurmdbd_${VER}-1_amd64.deb slurm-smd-slurmrestd_${VER}-1_amd64.deb" >"$TMP/debs.tar"
for h in "${NODES[@]}"; do on "$h" 'mkdir -p /root/slurm-debs && tar xf - -C /root/slurm-debs' <"$TMP/debs.tar"; done
each "export DEBIAN_FRONTEND=noninteractive; cd /root/slurm-debs && dpkg -s slurm-smd 2>/dev/null | grep -q 'Version: $VER' || apt-get install -y -q ./slurm-smd_${VER}-1_amd64.deb ./slurm-smd-client_${VER}-1_amd64.deb ./slurm-smd-slurmd_${VER}-1_amd64.deb >/dev/null && echo slurmd ok"
on $CTL "export DEBIAN_FRONTEND=noninteractive; cd /root/slurm-debs && apt-get install -y -q ./slurm-smd-slurmctld_${VER}-1_amd64.deb ./slurm-smd-slurmdbd_${VER}-1_amd64.deb ./slurm-smd-slurmrestd_${VER}-1_amd64.deb mariadb-server >/dev/null && echo controller pkgs ok"

echo "== obsutil"
each "[ -x /usr/local/bin/obsutil ] || { cd /tmp && curl -fsSL $OBSUTIL_URL | tar xz && cp obsutil_linux_amd64_*/obsutil /usr/local/bin/ && chmod 755 /usr/local/bin/obsutil; }; /usr/local/bin/obsutil version | head -1"

echo "== munge key"
on $CTL '[ -s /etc/munge/munge.key.robodojo ] || { dd if=/dev/urandom bs=1 count=1024 2>/dev/null >/etc/munge/munge.key.robodojo; }; cp /etc/munge/munge.key.robodojo /etc/munge/munge.key; chown munge:munge /etc/munge/munge.key; chmod 400 /etc/munge/munge.key'
on $CTL 'base64 -w0 /etc/munge/munge.key' >"$TMP/munge.b64"
for h in "${NODES[@]}"; do
  on "$h" 'base64 -d >/etc/munge/munge.key && chown munge:munge /etc/munge/munge.key && chmod 400 /etc/munge/munge.key && systemctl restart munge && systemctl enable munge >/dev/null 2>&1' <"$TMP/munge.b64"
done

echo "== configs"
[ "$(on $CTL 'stat -fc %T /sys/fs/cgroup')" = tmpfs ] || { echo "nodes moved off cgroup v1: update conf/cgroup.conf" >&2; exit 1; }
install_configs
install_tools
DB_PASS=$(on $CTL '[ -s /etc/slurm/.dbpass ] || openssl rand -hex 16 >/etc/slurm/.dbpass; chmod 600 /etc/slurm/.dbpass; cat /etc/slurm/.dbpass')
sed "s/@DB_PASS@/$DB_PASS/" conf/slurmdbd.conf | on $CTL 'cat >/etc/slurm/slurmdbd.conf && chown slurm:slurm /etc/slurm/slurmdbd.conf && chmod 600 /etc/slurm/slurmdbd.conf'
on $CTL "set -e
  [ -s /etc/slurm/jwt_hs256.key ] || dd if=/dev/urandom bs=32 count=1 2>/dev/null >/etc/slurm/jwt_hs256.key
  chown slurm:slurm /etc/slurm/jwt_hs256.key && chmod 600 /etc/slurm/jwt_hs256.key
  mkdir -p /var/spool/slurmctld && chown slurm:slurm /var/spool/slurmctld
  systemctl enable --now mariadb >/dev/null 2>&1
  mysql -e \"CREATE DATABASE IF NOT EXISTS slurm_acct_db; CREATE USER IF NOT EXISTS 'slurm'@'localhost' IDENTIFIED BY '$DB_PASS'; ALTER USER 'slurm'@'localhost' IDENTIFIED BY '$DB_PASS'; GRANT ALL ON slurm_acct_db.* TO 'slurm'@'localhost'; FLUSH PRIVILEGES;\"
  printf '[mysqld]\ninnodb_buffer_pool_size=4096M\ninnodb_lock_wait_timeout=900\n' >/etc/mysql/mariadb.conf.d/90-slurm.cnf
  systemctl restart mariadb
  getent passwd slurmrestd >/dev/null || useradd -r -M -s /usr/sbin/nologin slurmrestd
  printf 'SLURMRESTD_LISTEN=127.0.0.1:6820\nSLURMRESTD_OPTIONS=-a rest_auth/jwt -s openapi/slurmctld,openapi/slurmdbd\n' >/etc/default/slurmrestd
  [ -s /etc/robodojo-cluster/gateway.env ] || printf 'ADMIN_SECRET=%s\n' \$(openssl rand -hex 24) >/etc/robodojo-cluster/gateway.env
  sed -i '/^\(SLURM_API\|LISTEN\|NODE_ALIAS\|SHARED_ROOT\)=/d' /etc/robodojo-cluster/gateway.env
  printf 'SLURM_API=$SLURM_API\nLISTEN=$CTL_IP:6821\nSHARED_ROOT=/scratch/shared\nNODE_ALIAS=$ALIAS\n' >>/etc/robodojo-cluster/gateway.env
  chown root:slurm /etc/robodojo-cluster/gateway.env && chmod 640 /etc/robodojo-cluster/gateway.env
  [ -s /etc/robodojo-cluster/cluster.env ] || echo OBS_BUCKET=yw-2030-extern >/etc/robodojo-cluster/cluster.env
  systemctl enable --now slurmdbd >/dev/null 2>&1; systemctl restart slurmdbd; sleep 3
  systemctl enable --now slurmctld >/dev/null 2>&1; systemctl restart slurmctld; sleep 2
  systemctl enable --now slurmrestd >/dev/null 2>&1; systemctl restart slurmrestd
  systemctl enable --now robodojo-slurm-gateway >/dev/null 2>&1; systemctl restart robodojo-slurm-gateway"
on $CTL 'cat /etc/robodojo-cluster/cluster.env' >"$TMP/cluster.env"
for h in "${NODES[@]:1}"; do on "$h" 'cat >/etc/robodojo-cluster/cluster.env' <"$TMP/cluster.env"; done
each 'systemctl enable slurmd >/dev/null 2>&1; systemctl restart slurmd && sleep 1 && systemctl is-active slurmd'

echo "== accounting"
on $CTL 'sacctmgr -i add cluster robodojo >/dev/null 2>&1; sacctmgr -i add account robodojo Description=RoboDojo Organization=banzhi >/dev/null 2>&1
  sacctmgr -i add qos normal >/dev/null 2>&1; sacctmgr -i modify qos normal set MaxTRESPerUser=gres/gpu=16 MaxJobsPerUser=50 >/dev/null
  sacctmgr -i modify account robodojo set qos=normal defaultqos=normal >/dev/null
  sacctmgr -i add qos debug >/dev/null 2>&1; sacctmgr -i modify qos debug set MaxTRESPerUser=gres/gpu=4 Flags=DenyOnLimit >/dev/null
  scontrol reconfigure
  sacctmgr -n -P show assoc format=cluster,account,user,qos | head'
on $CTL 'sinfo -N -o "%N %T %G %E"'
