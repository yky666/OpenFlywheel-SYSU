#!/usr/bin/env bash
# Deploy / update the 5090 Slurm pilot from an admin machine that has the ~/.ssh/config aliases 5090-7..14.
#   bash scripts/cluster/deploy/deploy.sh            everything (idempotent; keeps keys, DB password and secrets)
#   bash scripts/cluster/deploy/deploy.sh tools      only robodojo-job, prolog/epilog, the gateway and login-node tools
#   bash scripts/cluster/deploy/deploy.sh config     only slurm.conf / gres.conf / cgroup.conf, QOS, then reconfigure
#   bash scripts/cluster/deploy/deploy.sh images     Apptainer on every node, the Docker Hub mirror on 5090-10, tools
#   bash scripts/cluster/deploy/deploy.sh ssh        sshd: keys only (root by key); users log in to the login node only
# The debs come from build_slurm.sh, run once on BUILD_HOST.
set -euo pipefail
cd "$(dirname "$0")"
CTL=5090-10
CTL_IP=192.168.0.24
NODES=(5090-10 5090-11 5090-12 5090-13 5090-14 5090-7 5090-8 5090-9)
DEBUG=5090-10  # login node: users ssh here; it keeps cores for them, rdev prefers its cards, batch jobs fill it last
BUILD_HOST=${BUILD_HOST:-5090-13}
VER=26.05.5
SLURM_API=v0.0.45
SLURM_UID=64030
OBSUTIL_URL=https://obs-community.obs.cn-north-1.myhuaweicloud.com/obsutil/current/obsutil_linux_amd64.tar.gz
APPTAINER_VER=1.5.5-1~jammy
APPTAINER_URL=https://ppa.launchpadcontent.net/apptainer/ppa/ubuntu/pool/main/a/apptainer/apptainer_${APPTAINER_VER}_amd64.deb
CUDA_TOOLKIT=cuda-12.8   # /shared/opt/<this>, copied out of the devel image below
CUDA_TOOLKIT_IMAGE=pytorch/pytorch:2.8.0-cuda12.8-cudnn9-devel
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# One multiplexed connection per host, opened with retries: sshd on the public ports drops logins under internet
# brute force, and the calls below stream data on stdin, so they cannot simply be retried.
SSH_OPTS=(-o BatchMode=yes -o ControlMaster=auto -o "ControlPath=/tmp/rdj-deploy-%C" -o ControlPersist=3600)
for h in "${NODES[@]}"; do
  for i in 1 2 3 4 5 6; do ssh "${SSH_OPTS[@]}" -o ConnectTimeout=10 "$h" true && break; sleep $((i * 2)); done
done
on() { local h=$1; shift; ssh "${SSH_OPTS[@]}" "$h" "$@"; }
scp() { command scp "${SSH_OPTS[@]}" "$@"; }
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

install_hosts() {
  # The image maps its hostname to 127.0.1.1 (cloud-init manage_etc_hosts re-adds it at boot), so a node resolved
  # itself to loopback and multi-node rendezvous (torchrun c10d) handed the other nodes "localhost".
  each "printf 'manage_etc_hosts: false\n' >/etc/cloud/cloud.cfg.d/99-robodojo-hosts.cfg
    sed -i -e '/^127\.0\.1\.1[[:space:]]/d' -e '/# robodojo-slurm begin/,/# robodojo-slurm end/d' /etc/hosts
    printf '# robodojo-slurm begin\n%s\n# robodojo-slurm end\n' '$HOSTS_BLOCK' >>/etc/hosts; getent hosts \$(hostname)"
}

install_configs() {
  # before slurmdbd exists (first deploy) this fails; the accounting step below adds the QOS again.
  # normal: 32 GPUs per user. debug/rdev stays at 4. deploy.sh config only runs this function, so both
  # GPU caps are written here; MaxJobsPerUser=50 is set in the accounting step.
  on $CTL 'sacctmgr -i add qos normal >/dev/null 2>&1; sacctmgr -i modify qos normal set MaxTRESPerUser=gres/gpu=32 >/dev/null 2>&1
    sacctmgr -i add qos debug >/dev/null 2>&1; sacctmgr -i modify qos debug set MaxTRESPerUser=gres/gpu=4 Flags=DenyOnLimit Priority=100 >/dev/null 2>&1' || true
  sed -e "s/@CTL_HOST@/$CTL_HOST/" -e "s/@CTL_IP@/$CTL_IP/g" -e "s/@NODES@/$NODE_LIST/" \
    -e "s/@TRAIN_NODES@/$TRAIN_LIST/" -e "s/@DEBUG_NODE@/$DEBUG_NAME/" \
    -e "s#@PROCTRACK@#proctrack/cgroup#" -e "s#@TASK@#task/cgroup,task/affinity#" conf/slurm.conf >"$TMP/slurm.conf"
  for h in "${NODES[@]}"; do
    scp -q "$TMP/slurm.conf" conf/gres.conf conf/cgroup.conf conf/job_submit.lua "$h:/etc/slurm/"
    on "$h" 'mkdir -p /etc/systemd/system/slurmd.service.d && cat >/etc/systemd/system/slurmd.service.d/10-robodojo-gpu.conf && systemctl daemon-reload' <conf/slurmd-gpu.conf
    on "$h" "echo 'KERNEL==\"renderD*\", SUBSYSTEM==\"drm\", MODE=\"0666\"' >/etc/udev/rules.d/70-render.rules && udevadm control --reload && udevadm trigger --subsystem-match=drm"
  done
}

harden_ssh() {
  for h in "${NODES[@]}"; do
    scp -q conf/sshd-robodojo.conf "$h:/etc/ssh/sshd_config.d/00-robodojo.conf"
    [ "$h" = $DEBUG ] || scp -q conf/sshd-train.conf "$h:/etc/ssh/sshd_config.d/01-robodojo-train.conf"
  done
  each 'sshd -t && systemctl reload ssh && sshd -T | grep -E "^(passwordauthentication|permitrootlogin) " | tr "\n" " "'
}

install_images() {
  # Apptainer (unprivileged, user namespaces) from the PPA's pool: the nodes reach launchpad but not GitHub
  each "export DEBIAN_FRONTEND=noninteractive; dpkg -s apptainer 2>/dev/null | grep -q 'Version: $APPTAINER_VER' || {
      cd /tmp && curl -fsSLO $APPTAINER_URL && apt-get install -y -q ./${APPTAINER_URL##*/} >/dev/null; }
    install -d -m 1777 /scratch/images /scratch/tmp; apptainer --version
    # apptainer --nv binds the NVIDIA Vulkan ICD and layer files only from /usr/share/vulkan; the driver put them in /etc.
    # Bind them into every container at /etc: a second copy under /usr/share makes the loader list each GPU twice,
    # on the host too, and Isaac Sim's multi-GPU renderer then crashes or never renders a frame
    for f in icd.d/nvidia_icd.json implicit_layer.d/nvidia_layers.json; do
      if [ -L /usr/share/vulkan/\$f ]; then rm /usr/share/vulkan/\$f; fi
      if [ -e /etc/vulkan/\$f ] && ! grep -qx \"bind path = /etc/vulkan/\$f\" /etc/apptainer/apptainer.conf; then
        sed -i \"/^bind path = \\/etc\\/hosts\$/a bind path = /etc/vulkan/\$f\" /etc/apptainer/apptainer.conf; fi; done"
  # the Docker Hub mirror and the shared SIF cache (sticky: users add images, only the owner replaces one)
  on $CTL "export DEBIAN_FRONTEND=noninteractive; dpkg -s docker-registry >/dev/null 2>&1 || apt-get install -y -q docker-registry >/dev/null
    install -d -o docker-registry -m 750 /scratch/registry; install -d -m 1777 /scratch/shared/images
    install -d -g 19999 -m 3775 /scratch/shared/images/cache; cat >/etc/docker/registry/config.yml
    systemctl enable docker-registry >/dev/null 2>&1; systemctl restart docker-registry" <conf/registry.yml
}

install_tools() {
  for h in "${NODES[@]}"; do
    scp -q ../node/robodojo-job ../node/rimg ../node/robodojo-storage ../node/robodojo-sim "$h:/usr/local/bin/"
    scp -q conf/prolog.sh conf/epilog.sh "$h:/etc/slurm/"
    scp -q conf/robodojo-storage.service conf/robodojo-storage.timer "$h:/etc/systemd/system/"
    on "$h" 'chmod 755 /usr/local/bin/robodojo-job /usr/local/bin/rimg /usr/local/bin/robodojo-storage /usr/local/bin/robodojo-sim /etc/slurm/prolog.sh /etc/slurm/epilog.sh
      systemctl daemon-reload && systemctl enable --now robodojo-storage.timer >/dev/null 2>&1'
  done
  scp -q conf/job_submit.lua "$CTL:/etc/slurm/"  # slurmctld rereads it when it changes
  on $CTL 'systemctl start robodojo-storage; rm -f /etc/slurm/storage_blocked'  # the list before block|warn
  on $CTL 'mkdir -p /opt/robodojo-cluster'
  scp -q ../gateway/slurm_gateway.py ../gateway/images.json "$CTL:/opt/robodojo-cluster/"
  scp -q conf/robodojo-slurm-gateway.service "$CTL:/etc/systemd/system/"
  on $CTL 'systemctl daemon-reload; systemctl restart robodojo-slurm-gateway 2>/dev/null || true'
  scp -q ../node/rdev "$DEBUG:/usr/local/bin/rdev"
  scp -q ../slurm.py "$DEBUG:/usr/local/bin/rjob"
  on $DEBUG "chmod 755 /usr/local/bin/rdev /usr/local/bin/rjob"
  # the agent skill users link from ~/.claude/skills etc.; written on the NFS server side (/shared is root-squashed)
  on $CTL 'install -d -m 755 /scratch/shared/skills/robodojo-slurm && cat >/scratch/shared/skills/robodojo-slurm/SKILL.md && chmod 644 /scratch/shared/skills/robodojo-slurm/SKILL.md' <../SKILL.md
  on $CTL 'install -d -m 755 /scratch/shared/skills/robodojo-datagen-ops && cat >/scratch/shared/skills/robodojo-datagen-ops/SKILL.md && chmod 644 /scratch/shared/skills/robodojo-datagen-ops/SKILL.md' <../DATAGEN_SKILL.md
  on $CTL 'install -d -m 755 /scratch/shared/opt/robodojo && cat >/scratch/shared/opt/robodojo/isaac_render_check.py && chmod 644 /scratch/shared/opt/robodojo/isaac_render_check.py' <conf/isaac/isaac_render_check.py
  # nvcc for building CUDA extensions (cuRobo, flash-attn, ...) in venvs: the nodes have the driver but no toolkit
  on $CTL "[ -x /scratch/shared/opt/$CUDA_TOOLKIT/bin/nvcc ] || { s=\$(rimg pull $CUDA_TOOLKIT_IMAGE | tail -1) &&
    install -d -m 755 /scratch/shared/opt && apptainer exec -B /scratch/shared/opt \$s cp -a /usr/local/$CUDA_TOOLKIT /scratch/shared/opt/; }"
}

case ${1:-all} in
  tools) install_tools; exit ;;
  images) install_images; install_tools; exit ;;
  ssh) harden_ssh; exit ;;
  config) install_hosts; install_configs; on $CTL 'scontrol reconfigure && sinfo -o "%P %D %N %T"'; exit ;;
esac

echo "== base setup (/scratch, /shared, munge)"
on $CTL "bash -s $CTL_IP controller" <node_setup.sh | tail -2
for h in "${NODES[@]:1}"; do on "$h" "bash -s $CTL_IP" <node_setup.sh | tail -1; done

echo "== hosts, slurm user, packages"
install_hosts
each "getent group slurm >/dev/null || groupadd -g $SLURM_UID slurm
  getent passwd slurm >/dev/null || useradd -u $SLURM_UID -g slurm -d /var/lib/slurm -s /usr/sbin/nologin -r slurm
  mkdir -p /etc/slurm /var/spool/slurmd /var/log/slurm /etc/robodojo-cluster && chown slurm:slurm /var/log/slurm"
on "$BUILD_HOST" "cd /root/slurm-build/debs && tar cf - slurm-smd_${VER}-1_amd64.deb slurm-smd-client_${VER}-1_amd64.deb slurm-smd-slurmd_${VER}-1_amd64.deb slurm-smd-slurmctld_${VER}-1_amd64.deb slurm-smd-slurmdbd_${VER}-1_amd64.deb slurm-smd-slurmrestd_${VER}-1_amd64.deb" >"$TMP/debs.tar"
for h in "${NODES[@]}"; do on "$h" 'mkdir -p /root/slurm-debs && tar xf - -C /root/slurm-debs' <"$TMP/debs.tar"; done
each "export DEBIAN_FRONTEND=noninteractive; cd /root/slurm-debs && dpkg -s slurm-smd 2>/dev/null | grep -q 'Version: $VER' || apt-get install -y -q ./slurm-smd_${VER}-1_amd64.deb ./slurm-smd-client_${VER}-1_amd64.deb ./slurm-smd-slurmd_${VER}-1_amd64.deb >/dev/null && echo slurmd ok"
on $CTL "export DEBIAN_FRONTEND=noninteractive; cd /root/slurm-debs && apt-get install -y -q ./slurm-smd-slurmctld_${VER}-1_amd64.deb ./slurm-smd-slurmdbd_${VER}-1_amd64.deb ./slurm-smd-slurmrestd_${VER}-1_amd64.deb mariadb-server >/dev/null && echo controller pkgs ok"

echo "== obsutil"
each "[ -x /usr/local/bin/obsutil ] || { cd /tmp && curl -fsSL $OBSUTIL_URL | tar xz && cp obsutil_linux_amd64_*/obsutil /usr/local/bin/ && chmod 755 /usr/local/bin/obsutil; }; /usr/local/bin/obsutil version | head -1"

echo "== munge key"
on $CTL '[ -s /etc/munge/munge.key.robodojo ] || { (umask 077; dd if=/dev/urandom bs=1 count=1024 2>/dev/null >/etc/munge/munge.key.robodojo); }; chmod 600 /etc/munge/munge.key.robodojo; cp /etc/munge/munge.key.robodojo /etc/munge/munge.key; chown munge:munge /etc/munge/munge.key; chmod 400 /etc/munge/munge.key'
on $CTL 'base64 -w0 /etc/munge/munge.key' >"$TMP/munge.b64"
for h in "${NODES[@]}"; do
  on "$h" 'base64 -d >/etc/munge/munge.key && chown munge:munge /etc/munge/munge.key && chmod 400 /etc/munge/munge.key && systemctl restart munge && systemctl enable munge >/dev/null 2>&1' <"$TMP/munge.b64"
done

echo "== configs"
[ "$(on $CTL 'stat -fc %T /sys/fs/cgroup')" = tmpfs ] || { echo "nodes moved off cgroup v1: update conf/cgroup.conf" >&2; exit 1; }
install_configs
harden_ssh
install_images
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
  sacctmgr -i add qos normal >/dev/null 2>&1; sacctmgr -i modify qos normal set MaxTRESPerUser=gres/gpu=32 MaxJobsPerUser=50 >/dev/null
  sacctmgr -i modify account robodojo set qos=normal defaultqos=normal >/dev/null
  sacctmgr -i add qos debug >/dev/null 2>&1; sacctmgr -i modify qos debug set MaxTRESPerUser=gres/gpu=4 Flags=DenyOnLimit Priority=100 >/dev/null
  scontrol reconfigure
  sacctmgr -n -P show assoc format=cluster,account,user,qos | head'
on $CTL 'sinfo -N -o "%N %T %G %E"'
