#!/bin/bash
# Runs as root on each allocated node after the job: drop its cache leases and its work dir
# (kept for 3 days when the job marked it .keep, e.g. an output upload failed).
/usr/local/bin/robodojo-job release --job "$SLURM_JOB_ID" >>/var/log/slurm/cache_gc.log 2>&1 || true
d=/scratch/jobs/$SLURM_JOB_ID
[ -d "$d" ] && [ ! -e "$d/.keep" ] && rm -rf --one-file-system "$d"
# private obsutil config copies left by killed tasks (robodojo-job removes its own on a normal exit)
find /tmp -maxdepth 1 -name 'rjob-obs-*' -mmin +1440 -exec rm -rf {} + 2>/dev/null
exit 0
