#!/usr/bin/env bash
# Add a cluster user: the same UID on every node (jobs run as it), home /shared/home/<name> (5090-10's NFS, so the
# login node and the jobs see the same files), a Slurm association, and a JWT for agents off the cluster.
#   [PUBKEY=<file, one key per line>] bash scripts/cluster/deploy/add_user.sh <name> [account=robodojo] [token-days=30]
# PUBKEY lets the user ssh into the login node 5090-10 (ssh -p 34152 <name>@116.63.180.90), where login sessions get
# no GPU and a CPU/memory cap; GPUs come from `rdev` (debug partition) or jobs. Prints the token. UIDs start at 20001.
set -euo pipefail
NAME=$1
ACCOUNT=${2:-robodojo}
DAYS=${3:-30}
CTL=5090-10
LOGIN=5090-10
NODES=(5090-10 5090-11 5090-12 5090-13 5090-14 5090-7 5090-8 5090-9)
HOME_DIR=/shared/home/$NAME
[[ $NAME =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || { echo "bad user name $NAME" >&2; exit 1; }
on() {  # retry only failed connections (255): sshd on the public ports drops logins under internet brute force
  local h=$1 rc i; shift
  for i in 1 2 3 4 5 6; do
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$h" "$@" && return 0 || rc=$?
    [ $rc -eq 255 ] || return $rc
    sleep $((i * 2))
  done
  return $rc
}

uid=$(for h in "${NODES[@]}"; do on "$h" "id -u $NAME 2>/dev/null" || true; done | sort -u)
if [ -z "$uid" ]; then
  uid=$(for h in "${NODES[@]}"; do on "$h" "getent passwd | awk -F: '\$3>=20000 && \$3<30000 {print \$3}'"; done | sort -n | tail -1)
  uid=$(( ${uid:-20000} + 1 ))
elif [ "$(echo "$uid" | wc -l)" -gt 1 ]; then
  echo "$NAME has different UIDs on the nodes: $uid" >&2; exit 1
fi

# /shared is root-squashed NFS, so the home is made on the server's side of the export
on $CTL "set -e; h=/scratch/shared/home/$NAME; mkdir -p /scratch/shared/home
  if [ ! -d \$h ]; then cp -a /etc/skel \$h; [ -d /home/$NAME ] && cp -a /home/$NAME/. \$h/; chown -R $uid:$uid \$h; chmod 750 \$h; fi
  install -d -m 755 /scratch/shared/tmp; install -d -o $uid -g $uid -m 700 /scratch/shared/tmp/$NAME  # 7-day files
  for a in .claude .codex .cursor; do  # agents on the login node pick up the cluster skills (deploy.sh tools installs them)
    mkdir -p \$h/\$a/skills; chown $uid:$uid \$h/\$a \$h/\$a/skills
    for s in robodojo-slurm robodojo-datagen-ops; do
      [ -e \$h/\$a/skills/\$s ] || { ln -s /shared/skills/\$s \$h/\$a/skills/\$s; chown -h $uid:$uid \$h/\$a/skills/\$s; }
    done
  done"
for h in "${NODES[@]}"; do
  on "$h" "getent group rjob >/dev/null || groupadd -g 19999 rjob
    getent group $NAME >/dev/null || groupadd -g $uid $NAME
    id $NAME >/dev/null 2>&1 || useradd -M -d $HOME_DIR -u $uid -g $uid -s /bin/bash $NAME
    [ \"\$(getent passwd $NAME | cut -d: -f6)\" = $HOME_DIR ] || usermod -d $HOME_DIR $NAME
    usermod -aG rjob $NAME"
done
if [ -n "${PUBKEY:-}" ]; then
  printf -v keys %q "$(grep -v '^[[:space:]]*$' "$PUBKEY")"
  on $CTL "set -e; d=/scratch/shared/home/$NAME/.ssh; mkdir -p \$d; touch \$d/authorized_keys
    printf '%s\n' $keys | while IFS= read -r k; do grep -qxF \"\$k\" \$d/authorized_keys || echo \"\$k\" >>\$d/authorized_keys; done
    chown -R $uid:$uid \$d; chmod 700 \$d; chmod 600 \$d/authorized_keys"
fi
# login sessions on the login node: no GPU devices (they come from rdev / jobs), and a share of CPU and memory
on $LOGIN "d=/etc/systemd/system/user-$uid.slice.d; mkdir -p \$d
  printf '[Slice]\nCPUQuota=800%%\nMemoryLimit=64G\nMemoryMax=64G\nTasksMax=4096\nDevicePolicy=closed\nDeviceAllow=char-pts rw\n' >\$d/50-robodojo.conf
  systemctl daemon-reload"
on $CTL "sacctmgr -i add user $NAME account=$ACCOUNT >/dev/null 2>&1 || true; sacctmgr -n -P show assoc user=$NAME format=account,user,qos
  scontrol reconfigure" >&2  # slurmctld caches group lists; jobs need the new rjob membership
on $CTL "scontrol token username=$NAME lifespan=$((DAYS * 86400))" | sed 's/^SLURM_JWT=//'
