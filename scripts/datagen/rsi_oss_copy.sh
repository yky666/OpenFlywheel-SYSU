#!/usr/bin/env bash
# Copy a LeRobot release into ossfs (run on a DSW host): rsi_oss_copy.sh <ssh port> <remote dir> <oss dir> [streams]
# The public gateway limits each SSH connection, so files are pulled with parallel tar streams into a local stage
# (resumed file by file), then written into ossfs by one sequential cp (ossfs fails with parallel writes and does not
# support truncate), then checked against sha256.json.
set -u
port=$1 src=$2 dst=$3 streams=${4:-8}
stage=/root/rsi-stage/$(basename "$dst")
remote() { ssh -o BatchMode=yes -o ServerAliveInterval=30 -p "$port" root@116.63.180.90 "$@"; }
todo() {  # files of listing $1 ("path size") not present with that size in any of the dirs $2...
    local listing=$1
    shift
    for d in "$@"; do (cd "$d" 2>/dev/null && find . -type f -printf "%P %s\n"); done | sort -u > /tmp/have_$$.txt
    sort "$listing" | comm -23 - /tmp/have_$$.txt | sed "s/ [0-9]*$//"
}
mkdir -p "$stage" "$dst"
for attempt in $(seq 1 30); do
    remote "cd $src && find . -type f -not -path \"./.ms_upload_cache*\" -not -path \"./.cache/*\" -printf \"%P %s\n\"" > /tmp/remote_$$.txt || { sleep 30; continue; }
    files=$(todo /tmp/remote_$$.txt "$stage" "$dst")
    [ -z "$files" ] && break
    echo "pull attempt $attempt: $(echo "$files" | wc -l) files, $streams streams"
    rm -f /tmp/part_$$_*
    i=0; for f in $files; do rm -f "$stage/$f"; echo "$f" >> /tmp/part_$$_$((i % streams)); i=$((i + 1)); done
    for part in /tmp/part_$$_*; do
        (remote "tar -C $src -cf - -T -" < "$part" | tar -C "$stage" -xf - --no-same-owner) &
    done
    wait
done
echo "pulled $(du -sh "$stage" | cut -f1); writing into $dst"
for attempt in 1 2 3; do
    files=$(todo /tmp/remote_$$.txt "$dst")
    [ -z "$files" ] && break
    for f in $files; do rm -f "$dst/$f"; mkdir -p "$(dirname "$dst/$f")"; cp "$stage/$f" "$dst/$f"; done
done
python3 - "$dst" <<"PY"
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
sums = json.loads((root / "sha256.json").read_text())
bad = []
for rel, want in sums.items():
    with open(root / rel, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != want:
            bad.append(rel)
files = [p for p in root.rglob("*") if p.is_file() and p.name != "sha256.json"]
report = dict(dst=str(root), files=len(files), listed=len(sums), sha256_mismatch=bad,
              bytes=sum(p.stat().st_size for p in files))
(root.parent / (root.name + ".oss_check.json")).write_text(json.dumps(report, indent=2))
print(json.dumps(report))
sys.exit(1 if bad or len(files) != len(sums) else 0)
PY
status=$?
[ $status -eq 0 ] && rm -rf "$stage"
exit $status
