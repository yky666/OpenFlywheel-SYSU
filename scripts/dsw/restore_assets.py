"""Copy a release of the long-term asset library (BanzhiFlywheelWeb/ASSET_STORE.md) from the DSW NAS into a local
mirror, the way `asset_client.py sync` lays it out: files copied from blobs, links set as recorded (absolute ones
point into /data/robodojo-assets, as on 5090-2), and Assets/.r2s_release.json written last.

    python3 scripts/dsw/restore_assets.py                       # newest release -> /data/robodojo-assets
    python3 scripts/dsw/restore_assets.py --only Assets --release 3

Files already in the mirror with the recorded size and SHA256 are kept; nothing outside the release is touched.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time


def newest(store):
    return max(int(p.name.split(".")[0]) for p in (store / "releases").glob("*.json.gz"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--store", type=Path, default=Path("/mnt/workspace/r2s-assets"))
    parser.add_argument("--dest", type=Path, default=Path("/data/robodojo-assets"))
    parser.add_argument("--release", type=int)
    parser.add_argument("--only", choices=("Assets", "sources"), help="restore one top-level folder")
    parser.add_argument("--jobs", type=int, default=32)
    args = parser.parse_args()

    n = args.release or newest(args.store)
    doc = json.loads(gzip.decompress((args.store / "releases" / f"{n}.json.gz").read_bytes()))
    keep = (lambda p: p.split("/")[0] == args.only) if args.only else (lambda p: True)
    files = {p: v for p, v in doc["files"].items() if keep(p)}
    links = {p: t for p, t in doc["links"].items() if keep(p)}

    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def present(path):
        full = args.dest / path
        return (
            full.is_file()
            and not full.is_symlink()
            and full.stat().st_size == files[path][1]
            and digest(full) == files[path][0]
        )

    todo = [p for p in files if not present(p)]
    total = sum(files[p][1] for p in todo)
    print(f"release {n}: {len(files)} files, {len(links)} links; copying {len(todo)} ({total / 1e9:.1f} GB)")

    def copy(path):
        sha, _ = files[path]
        full = args.dest / path
        full.parent.mkdir(parents=True, exist_ok=True)
        part = full.with_name(f".r2s_part_{full.name}")
        shutil.copyfile(args.store / "blobs" / sha[:2] / sha, part)
        if digest(part) != sha or part.stat().st_size != files[path][1]:
            part.unlink()
            raise ValueError(f"Asset blob content mismatch: {path}")
        os.chmod(part, 0o644)
        os.replace(part, full)
        return files[path][1]

    t0, done = time.time(), 0
    with ThreadPoolExecutor(args.jobs) as ex:
        for i, size in enumerate(ex.map(copy, todo), 1):
            done += size
            if i % 2000 == 0 or i == len(todo):
                rate = done / max(time.time() - t0, 1e-6) / 1e6
                print(f"  {i}/{len(todo)} files, {done / 1e9:.1f} GB, {rate:.0f} MB/s", flush=True)
    for path, target in links.items():
        full = args.dest / path
        if os.path.islink(full) and os.readlink(full) == target:
            continue
        if os.path.lexists(full):
            sys.exit(f"{full} exists and is not the recorded link; move it away first")
        full.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, full)
    if args.only in (None, "Assets"):
        marker = {
            "release": n,
            "at": doc["at"],
            "synced_at": time.time(),
            "files": {p: sha for p, (sha, _) in files.items()},
            "links": links,
        }
        (args.dest / "Assets" / ".r2s_release.json").write_text(json.dumps(marker), encoding="utf-8")
    print(f"done in {time.time() - t0:.0f}s: {args.dest} at release {n}", flush=True)


if __name__ == "__main__":
    main()
