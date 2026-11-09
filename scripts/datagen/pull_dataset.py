"""Bring an audited dataset folder (audit.py output, with sha256.json) from a 5090 to a DSW host, then onto OSS as
one tar, the form g1d_train_dlc.py reads (ossfs writes many small files slowly).

The public 5090 -> DSW link drops connections and swings between ~60 KB/s and ~27 MB/s per stream, so `pull` runs
--streams resumable rsync transfers, one file each, and repeats rounds until every file matches sha256.json:
    python3 scripts/datagen/pull_dataset.py pull --src 5090_34143:/data/robodojo-runs/<run>/lerobot/<name> \
        --dst /root/<name> --ssh-config /mnt/workspace/wanghao/ssh_config
    python3 scripts/datagen/pull_dataset.py tar --dataset /root/<name> --out /mnt/data/chongzheng/openwam_g1/data
`tar` writes <out>/<name>.tar in one stream (sha256 computed while writing), reads it back, and refuses an
existing tar. Record the size and both sha256 in registry.json.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def rsync(ssh, src, dst, timeout):
    """One file; an interrupted copy stays in place and the next call appends to it (a wrong start is caught by
    --append-verify's whole-file check and sent again)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-s", "--partial", "--append-verify", f"--timeout={timeout}", "-e", ssh, src, str(dst)]
    return subprocess.run(cmd, capture_output=True).returncode == 0


def cmd_pull(a):
    ssh = ssh_command(a)
    dst = Path(a.dst)
    sums_path = dst / "sha256.json"
    for _ in range(a.rounds):
        if sums_path.is_file() or rsync(ssh, f"{a.src}/sha256.json", sums_path, a.timeout):
            break
    sums = json.loads(sums_path.read_text())
    todo = sorted(sums)
    for n in range(1, a.rounds + 1):
        with ThreadPoolExecutor(a.streams) as pool:
            list(pool.map(lambda rel: rsync(ssh, f"{a.src}/{rel}", dst / rel, a.timeout), todo))
        bad = [rel for rel in todo if not (dst / rel).is_file() or sha256(dst / rel) != sums[rel]]
        print(f"[pull] round {n}: {len(todo) - len(bad)}/{len(todo)} files verified", flush=True)
        if not bad:
            print(f"[pull] {len(sums)} files match sha256.json: {dst}", flush=True)
            return
        todo = bad
    sys.exit(f"[pull] {len(todo)} files still differ after {a.rounds} rounds, e.g. {todo[:3]}")


def ssh_command(a):
    return f"ssh -F {a.ssh_config} -o BatchMode=yes -o ConnectTimeout=30" if a.ssh_config else "ssh -o BatchMode=yes"


def cmd_tar(a):
    dataset = Path(a.dataset).resolve()
    out = Path(a.out) / f"{dataset.name}.tar"
    if out.exists():
        sys.exit(f"{out} exists")
    if json.loads((dataset / "final_validation.json").read_text())["status"] != "validated":
        sys.exit("run scripts/datagen/audit.py first")
    digest = hashlib.sha256()
    with subprocess.Popen(["tar", "-cf", "-", "-C", str(dataset.parent), dataset.name], stdout=subprocess.PIPE) as p:
        with open(out, "wb") as f:
            while chunk := p.stdout.read(1 << 24):
                digest.update(chunk)
                f.write(chunk)
    if p.returncode:
        sys.exit(f"tar failed ({p.returncode}); remove the partial {out}")
    written, readback = digest.hexdigest(), sha256(out)
    report = dict(tar=str(out), bytes=out.stat().st_size, sha256_written=written, sha256_readback=readback)
    print(json.dumps(report), flush=True)
    if written != readback:
        sys.exit("read-back sha256 differs")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull")
    p.add_argument("--src", required=True, help="<ssh host>:<dataset dir> on the 5090")
    p.add_argument("--dst", required=True, help="local dataset dir (its parent needs the dataset's size free)")
    p.add_argument("--ssh-config", help="ssh -F file with the 5090 hosts (dsw-1: /mnt/workspace/wanghao/ssh_config)")
    p.add_argument("--streams", type=int, default=8)
    p.add_argument("--rounds", type=int, default=30)
    p.add_argument("--timeout", type=int, default=120, help="rsync --timeout: drop a stalled stream and retry")
    p = sub.add_parser("tar")
    p.add_argument("--dataset", required=True)
    p.add_argument("--out", required=True, help="dir on the OSS mount")
    a = ap.parse_args()
    {"pull": cmd_pull, "tar": cmd_tar}[a.cmd](a)


if __name__ == "__main__":
    main()
