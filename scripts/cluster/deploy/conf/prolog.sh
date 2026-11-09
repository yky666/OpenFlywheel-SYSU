#!/bin/bash
# Runs as root on each allocated node before the job. A failure drains the node.
mountpoint -q /scratch || { echo "/scratch not mounted" >&2; exit 1; }
mountpoint -q /shared || mount /shared || { echo "/shared not mounted" >&2; exit 1; }
/usr/local/bin/robodojo-job gc --min-free-gb 300 >>/var/log/slurm/cache_gc.log 2>&1 || true
exit 0
