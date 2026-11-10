"""Bring an audited dataset folder (audit.py output, with sha256.json) from a 5090 to a DSW host, then onto OSS as
one tar, the form g1d_train_dlc.py reads (ossfs writes many small files slowly).

The public 5090 -> DSW link loses packets: each TCP stream stays at ~60-200 KB/s (cwnd 10, retransmits) while the
link carries ~5-6 MB/s over 50-100 streams (2026-11-10, dsw-1 <- 5090-3). LeRobot v3 keeps a dataset in a few
files of up to 500 MB, so `pull` cuts every file into --chunk-mb pieces, fetches --streams pieces at a time over
separate ssh connections (dd at an offset), records finished pieces in <dst parent>/.<name>.pull_done so a rerun
resumes, and repeats rounds until every file matches sha256.json:
    python3 scripts/datagen/pull_dataset.py pull --src bp-5090-3:/data/robodojo-runs/<run>/lerobot/<name> \
        --dst /root/<name> --ssh-config /root/.ssh/bp_v2_ssh_config
`tar` checks every file against sha256.json, writes <out>/<name>.tar of exactly those files (not what a ModelScope
download leaves next to them) in one stream with the sha256 computed while writing, reads it back, and refuses an
existing tar. Record the size and both sha256 in registry.json.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import random
import shlex
import subprocess
import sys
import threading
import time


def sha256(path):
    h = hashlib.sha256()  # hashlib.file_digest needs Python 3.11; DSW hosts have 3.10
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 24), b""):
            h.update(block)
    return h.hexdigest()


def ssh_run(a, host, command, timeout):
    """stdout of a remote command, None when it failed or stalled."""
    cmd = [*ssh_command(a), host, command]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout if r.returncode == 0 else None


def pieces(sizes, chunk):
    """(rel, offset, length) covering every file; an empty file is one empty piece."""
    return [
        (rel, off, min(chunk, size - off)) for rel, size in sorted(sizes.items()) for off in range(0, size or 1, chunk)
    ]


def cmd_pull(a):
    host, src = a.src.split(":", 1)
    dst = Path(a.dst)
    dst.mkdir(parents=True, exist_ok=True)
    listing = sums_text = None
    for _ in range(a.rounds):
        listing = listing or ssh_run(a, host, f"cd {shlex.quote(src)} && find . -type f -printf '%s %P\\n'", 300)
        sums_text = sums_text or ssh_run(a, host, f"cat {shlex.quote(src)}/sha256.json", 300)
        if listing and sums_text:
            break
    else:
        sys.exit(f"[pull] cannot list {a.src}")
    sizes = {rel: int(size) for size, rel in (line.split(" ", 1) for line in listing.decode().splitlines())}
    sums = json.loads(sums_text)
    missing = sorted(set(sums) - set(sizes))
    if missing:
        sys.exit(f"[pull] sha256.json names files {a.src} lacks: {missing[:3]}")
    (dst / "sha256.json").write_bytes(sums_text)
    for rel in sums:
        f, size = dst / rel, sizes[rel]
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists() or f.stat().st_size != size:
            with open(f, "ab") as h:
                h.truncate(size)
    log = dst.parent / f".{dst.name}.pull_done"  # outside the dataset, which goes into the tar as it is
    done = set(log.read_text().splitlines()) if log.exists() else set()
    lock = threading.Lock()
    chunk = a.chunk_mb << 20

    def fetch(piece):
        rel, off, length = piece
        key = f"{rel} {off}"
        if key in done:
            return
        dd = f"dd if={shlex.quote(src + '/' + rel)} bs=1M iflag=skip_bytes,count_bytes skip={off} count={length}"
        dd += " status=none"
        for attempt in range(5):
            time.sleep(random.uniform(0, 2 + 4 * attempt))  # sshd MaxStartups drops bursts of new connections
            data = ssh_run(a, host, dd, a.timeout)
            if data is not None and len(data) == length:
                break
        else:
            return
        with open(dst / rel, "r+b") as h:
            h.seek(off)
            h.write(data)
        with lock:
            done.add(key)
            with open(log, "a") as h:
                h.write(key + "\n")

    todo = sorted(sums)
    total = sum(sizes[rel] for rel in sums)
    for n in range(1, a.rounds + 1):
        start = time.time()
        with ThreadPoolExecutor(a.streams) as pool:
            list(pool.map(fetch, pieces({rel: sizes[rel] for rel in todo}, chunk)))
        got = sum(length for rel, off, length in pieces({r: sizes[r] for r in sums}, chunk) if f"{rel} {off}" in done)
        print(f"[pull] round {n}: {got / 1e9:.2f}/{total / 1e9:.2f} GB in {time.time() - start:.0f} s", flush=True)
        if got < total:
            continue
        bad = [rel for rel in todo if sha256(dst / rel) != sums[rel]]
        if not bad:
            print(f"[pull] {len(sums)} files match sha256.json: {dst}", flush=True)
            return
        print(f"[pull] {len(bad)} files differ from sha256.json, fetching them again: {bad[:3]}", flush=True)
        with lock:
            done.difference_update(k for k in list(done) if k.rsplit(" ", 1)[0] in bad)
            log.write_text("".join(k + "\n" for k in sorted(done)))
        todo = bad
    sys.exit(f"[pull] not complete after {a.rounds} rounds; rerun to resume")


def ssh_command(a):
    opts = ("BatchMode=yes", "ConnectTimeout=30", "ServerAliveInterval=15", "ServerAliveCountMax=4")
    return ["ssh", *(["-F", a.ssh_config] if a.ssh_config else []), *(x for o in opts for x in ("-o", o))]


def cmd_tar(a):
    dataset = Path(a.dataset).resolve()
    out = Path(a.out) / f"{dataset.name}.tar"
    if out.exists():
        sys.exit(f"{out} exists")
    if json.loads((dataset / "final_validation.json").read_text())["status"] != "validated":
        sys.exit("run scripts/datagen/audit.py first")
    sums = json.loads((dataset / "sha256.json").read_text())
    with ThreadPoolExecutor(8) as pool:
        bad = [rel for rel, ok in zip(sums, pool.map(lambda r: sha256(dataset / r) == sums[r], sums)) if not ok]
    if bad:
        sys.exit(f"{len(bad)} files differ from sha256.json, e.g. {bad[:3]}")
    names = "".join(f"{dataset.name}/{rel}\n" for rel in ["sha256.json", *sorted(sums)])  # no download leftovers
    digest = hashlib.sha256()
    cmd = ["tar", "-cf", "-", "-C", str(dataset.parent), "--verbatim-files-from", "-T", "-"]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        threading.Thread(target=lambda: (p.stdin.write(names.encode()), p.stdin.close()), daemon=True).start()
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
    p.add_argument("--ssh-config", help="ssh -F file with the 5090 hosts (dsw-1: /root/.ssh/bp_v2_ssh_config)")
    p.add_argument("--streams", type=int, default=64)
    p.add_argument("--chunk-mb", type=int, default=16)
    p.add_argument("--rounds", type=int, default=30)
    p.add_argument("--timeout", type=int, default=900, help="seconds for one piece before it is dropped and retried")
    p = sub.add_parser("tar")
    p.add_argument("--dataset", required=True)
    p.add_argument("--out", required=True, help="dir on the OSS mount")
    a = ap.parse_args()
    {"pull": cmd_pull, "tar": cmd_tar}[a.cmd](a)


if __name__ == "__main__":
    main()
