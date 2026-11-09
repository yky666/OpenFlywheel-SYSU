#!/usr/bin/env bash
# Give the GPU hosts the OBS credentials and check them against the bucket.
#   Slurm nodes (5090-10..15):
#     - /etc/robodojo-cluster/obsutil.conf and the key material obsutil keeps beside it in .obsutilAppData/,
#       root:rjob, so only cluster users read them (robodojo-job's inputs and outputs);
#     - mounts /obs/Public and /obs/Employee for the rjob group, block cache on /scratch.
#   Other 5090 hosts: the same mounts for root only, with a small write cache only where the disk has room.
# The mounts are rclone (robodojo-obs@.service) with /etc/robodojo-cluster/rclone.conf, root only.
#   HUAWEI_OBS_AK=... HUAWEI_OBS_SK=... bash scripts/cluster/deploy/obs_setup.sh [endpoint] [host ...]
# endpoint defaults to the hosts' region, obs.cn-southwest-2.myhuaweicloud.com; hosts default to all 15.
set -euo pipefail
cd "$(dirname "$0")"
EP=${1:-obs.cn-southwest-2.myhuaweicloud.com}
shift || true
REGION=$(echo "$EP" | sed -E 's/^obs\.([^.]+)\..*/\1/')
RCLONE_VER=v1.75.2
: "${HUAWEI_OBS_AK:?set HUAWEI_OBS_AK}" "${HUAWEI_OBS_SK:?set HUAWEI_OBS_SK}"
NODES=(5090-10 5090-11 5090-12 5090-13 5090-14 5090-15)
MOUNT_ONLY=(5090-1 5090-2 5090-3 5090-4 5090-5 5090-6 rtx5090-162 rtx5090-180 rtx5090-138)
HOSTS=("$@")
[ ${#HOSTS[@]} -gt 0 ] || HOSTS=("${NODES[@]}" "${MOUNT_ONLY[@]}")

# Public/ is mounted writable only when the key cannot delete there: DELETE a key that does not exist
# (OBS answers 204 when allowed, 403 when denied; nothing changes either way).
PUBLIC_DELETE=$(EP=$EP python3 - <<'EOF'
import base64, hmac, hashlib, os, urllib.error, urllib.request, uuid
from email.utils import formatdate
key = f"Public/.robodojo-delete-probe-{uuid.uuid4().hex}"
date = formatdate(usegmt=True)
sig = base64.b64encode(hmac.new(os.environ["HUAWEI_OBS_SK"].encode(),
                                f"DELETE\n\n\n{date}\n/yw-2030-extern/{key}".encode(), hashlib.sha1).digest()).decode()
req = urllib.request.Request(f"https://yw-2030-extern.{os.environ['EP']}/{key}", method="DELETE",
                             headers={"Date": date, "Authorization": f"OBS {os.environ['HUAWEI_OBS_AK']}:{sig}"})
try:
    print(urllib.request.urlopen(req, timeout=20).status)
except urllib.error.HTTPError as e:
    body = e.read().decode(errors="replace")
    code = body.split("<Code>")[1].split("</Code>")[0] if "<Code>" in body else ""
    print(f"{e.code}-{code}")
EOF
)
case $PUBLIC_DELETE in
  403-AccessDenied) PUBLIC_RW=; echo "Public/: this key cannot delete (AccessDenied), /obs/Public is writable" ;;
  204) PUBLIC_RW=--read-only; echo "Public/: THIS KEY CAN DELETE (204), /obs/Public stays read-only until IAM denies obs:object:DeleteObject on Public/*" ;;
  *) echo "Public/ delete probe answered '$PUBLIC_DELETE' (expected 403-AccessDenied or 204)" >&2; exit 1 ;;
esac

for h in "${HOSTS[@]}"; do
  node=0
  for n in "${NODES[@]}"; do [ "$n" = "$h" ] && node=1; done
  ssh -o BatchMode=yes "$h" 'mkdir -p /etc/robodojo-cluster'
  scp -q conf/robodojo-obs@.service "$h:/etc/systemd/system/"
  printf '%s\n%s\n' "$HUAWEI_OBS_AK" "$HUAWEI_OBS_SK" | ssh -o BatchMode=yes "$h" "set -e
    read -r ak; read -r sk
    if [ $node = 1 ]; then
      getent group rjob >/dev/null || groupadd -g 19999 rjob
      c=/etc/robodojo-cluster/obsutil.conf
      install -m 640 -g rjob /dev/null \$c
      /usr/local/bin/obsutil config -i=\"\$ak\" -k=\"\$sk\" -e=$EP -config=\$c >/dev/null
      chgrp -R rjob \$c /etc/robodojo-cluster/.obsutilAppData
      chmod 640 \$c && chmod -R u=rwX,g=rX,o= /etc/robodojo-cluster/.obsutilAppData
      /usr/local/bin/obsutil ls obs://yw-2030-extern/Public/ -s -d -limit=5 -config=\$c | tail -1
      rm -f /etc/robodojo-cluster/obs-mount.env
    else
      read -r gb fs < <(df -BG --output=avail,target /data / 2>/dev/null | awk 'NR>1{sub(\"G\",\"\",\$1); print \$1, \$2}' | sort -n | tail -1)
      if [ \"\$gb\" -ge 40 ]; then
        cache=\"--vfs-cache-mode writes --cache-dir \${fs%/}/rclone-cache --vfs-cache-max-size 20G --vfs-cache-min-free-space 10G\"
      else
        cache='--vfs-cache-mode off'
      fi
      printf 'OBS_GID=0\nOBS_UMASK=077\nOBS_CACHE=%s\n' \"\$cache\" >/etc/robodojo-cluster/obs-mount.env
      echo \"\${gb}G free on \$fs: \$cache\"
    fi

    if ! /usr/local/bin/rclone version 2>/dev/null | grep -q 'rclone $RCLONE_VER\$'; then
      t=\$(mktemp -d)
      # downloads.rclone.org is slow from here: prefer the copy on 5090-10's /scratch/shared/pkg
      if [ -x /shared/pkg/rclone-$RCLONE_VER ]; then mkdir -p \$t/rclone-$RCLONE_VER-linux-amd64; cp /shared/pkg/rclone-$RCLONE_VER \$t/rclone-$RCLONE_VER-linux-amd64/rclone; else
      curl -fsSL -o \$t/r.zip https://downloads.rclone.org/$RCLONE_VER/rclone-$RCLONE_VER-linux-amd64.zip
      python3 -m zipfile -e \$t/r.zip \$t; fi
      install -m 755 \$t/rclone-$RCLONE_VER-linux-amd64/rclone /usr/local/bin/rclone
      rm -rf \$t
    fi
    r=/etc/robodojo-cluster/rclone.conf
    install -m 600 /dev/null \$r
    printf '[obs]\ntype = s3\nprovider = HuaweiOBS\nendpoint = %s\nregion = %s\nno_check_bucket = true\naccess_key_id = %s\nsecret_access_key = %s\n' \
      $EP $REGION \"\$ak\" \"\$sk\" >\$r
    printf 'OBS_RW=%s\n' '$PUBLIC_RW' >/etc/robodojo-cluster/obs-mount-Public.env
    systemctl daemon-reload
    for m in Public Employee; do
      systemctl enable -q robodojo-obs@\$m
      systemctl restart robodojo-obs@\$m
      echo \"/obs/\$m: \$(ls /obs/\$m | wc -l) entries\"
    done" | sed "s/^/[$h] /"
done
