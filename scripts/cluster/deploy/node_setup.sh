#!/usr/bin/env bash
# Idempotent base setup of one cluster node. Usage: bash node_setup.sh <controller-ip> [controller]
#   /scratch  the node's blank data disk (vdb), job work dirs and the OBS cache
#   /shared   NFS from the controller's /scratch/shared: job logs, code packages, cluster tools
set -euo pipefail
CTL_IP=$1
ROLE=${2:-compute}
DISK=/dev/vdb
export DEBIAN_FRONTEND=noninteractive
apt() { apt-get -o DPkg::Lock::Timeout=900 "$@"; }  # the cloud's host-security agent runs apt upgrades on its own

if ! mountpoint -q /scratch; then
  label=$(blkid -o value -s LABEL "$DISK" 2>/dev/null || true)
  if [ -z "$(blkid -o value -s TYPE "$DISK" 2>/dev/null || true)" ]; then
    [ "$(lsblk -n -o NAME "$DISK" | wc -l)" = 1 ] || { echo "$DISK has partitions, refusing" >&2; exit 1; }
    mkfs.ext4 -q -L scratch "$DISK"
  elif [ "$label" != scratch ]; then
    echo "$DISK holds a filesystem not made by this script (label '$label'), refusing" >&2; exit 1
  fi
  mkdir -p /scratch
  grep -q 'LABEL=scratch' /etc/fstab || echo 'LABEL=scratch /scratch ext4 defaults,noatime,nofail 0 2' >>/etc/fstab
  mount /scratch
fi
mkdir -p /scratch/cache /scratch/jobs
chmod 1777 /scratch/cache /scratch/jobs

apt install -y -q munge nfs-common iperf3 jq >/dev/null
# what users' own environments need: venv/ensurepip, headers and cmake for source wheels, EGL/OSMesa for MuJoCo
apt install -y -q python3-venv python3-dev python3-pip cmake libegl1 libgles2 libosmesa6 vulkan-tools >/dev/null

if [ "$ROLE" = controller ]; then
  apt install -y -q nfs-kernel-server >/dev/null
  mkdir -p /scratch/shared/{logs,code,bin}
  chmod 1777 /scratch/shared/logs /scratch/shared/code
  grep -q '^/scratch/shared ' /etc/exports ||
    echo '/scratch/shared 192.168.0.0/24(rw,sync,no_subtree_check,root_squash)' >>/etc/exports
  exportfs -ra
  systemctl enable --now nfs-server >/dev/null
fi
mkdir -p /shared
grep -q ' /shared nfs' /etc/fstab ||
  echo "$CTL_IP:/scratch/shared /shared nfs defaults,_netdev,nofail,vers=4.2 0 0" >>/etc/fstab
mountpoint -q /shared || mount /shared
df -h /scratch /shared | tail -n +2
