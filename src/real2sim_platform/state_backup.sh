#!/usr/bin/env bash
# One snapshot of the simulation backend's state (5090-2: the platform database, real2sim/, eval_result/) into the
# NAS of dsw-1, which pulls it over its direct SSH link; run hourly by run.sh (split.sh install-data) when
# <data home>/backup.env exists, as `state_backup.sh <data home>/backup.env`:
#
#   R2S_BACKUP_HOST=root@<5090-2>   R2S_BACKUP_PORT=<ssh port>   (optional) R2S_BACKUP_DEST=/mnt/workspace/...
#
# Each snapshot is <dest>/<time>/{platform.sqlite3.gz,files/{real2sim,eval_result}/}; files unchanged since the
# previous snapshot are hard links to it, so an hourly snapshot costs only what changed. The newest KEEP are kept.
# Restore (5090-2, platform stopped): gunzip the database over state/platform.sqlite3, rsync files/* into state/.
set -euo pipefail
source "${1:?usage: state_backup.sh BACKUP_ENV}"
exec 9>/tmp/r2s-state-backup.lock
flock -n 9 || { echo "$(date '+%F %T') another snapshot is still running"; exit 0; }
dest=${R2S_BACKUP_DEST:-/mnt/workspace/r2s-backups/5090-2}
keep=${R2S_BACKUP_KEEP:-168}
state=/data/r2s-platform/state
# one connection for both steps: the 5090-2 entry resets new connections that come in quick succession
ssh_cmd="ssh -p $R2S_BACKUP_PORT -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30"
ssh_cmd+=" -o ControlMaster=auto -o ControlPath=/tmp/r2s-backup-%C -o ControlPersist=120"
mkdir -p "$dest"
prev=$(find "$dest" -mindepth 1 -maxdepth 1 -name '2*' -type d | sort | tail -1)
now=$(date +%Y%m%d-%H%M%S)
tmp=$dest/.partial  # left by a run that failed (the link to 5090-2 drops at times): the next one carries on
mkdir -p "$tmp/files"
# a consistent copy of the live database (SQLite's online backup), streamed compressed
$ssh_cmd "$R2S_BACKUP_HOST" "set -e; t=\$(mktemp); trap 'rm -f \$t' EXIT
  python3 -c 'import sqlite3, sys; d = sqlite3.connect(sys.argv[2]); sqlite3.connect(sys.argv[1]).backup(d); d.close()' \
    $state/platform.sqlite3 \$t
  gzip -c \$t" > "$tmp/platform.sqlite3.gz"
rsync -a --partial --no-o --no-g --delete ${prev:+--link-dest="$prev/files"} -e "$ssh_cmd" \
  --rsync-path="nice -n 19 ionice -c3 rsync" "$R2S_BACKUP_HOST:$state/real2sim" "$R2S_BACKUP_HOST:$state/eval_result" \
  "$tmp/files/"
mv "$tmp" "$dest/$now"
find "$dest" -mindepth 1 -maxdepth 1 -name '2*' -type d | sort | head -n "-$keep" | xargs -r rm -rf
echo "$(date '+%F %T') snapshot $dest/$now, database $(du -h "$dest/$now/platform.sqlite3.gz" | cut -f1)"
