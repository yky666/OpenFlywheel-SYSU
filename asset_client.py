"""Client of the long-term asset library (asset_store.py on dsw-1) through the public gateway; see ASSET_STORE.md.

    submit   pack paths of a local library copy into a tar and upload it as a submission (a write API key);
             it shows on the platform once a simulation-platform admin approves it
    sync     bring a copy (5090-2's shared library) to the newest release: missing or changed files are downloaded
             and checked against their sha256, links set; what they replace, and with --prune the files the release
             does not have, are moved to <root>/.r2s_trash/<time>/, never deleted. Writes
             <root>/Assets/.r2s_release.json, which the simulation backend reads to show only published objects.
             Changed files are found by size and modification time; --verify rehashes every file. With --if-new
             (the timer), a mirror at the newest release only gets back files deleted here; edits are left alone
    status   the library's newest release, and the mirror's

The gateway address and the key come from R2S_URL and R2S_API_KEY (or --url, --key-file). Stdlib only.

Usage:
    python3 asset_client.py submit --root /path/to/run/assets_root Assets/Object/Real2Sim/Rigid/cup/00003 \
        --note "plastic cup, measured 2026-11-02"
    python3 asset_client.py sync --root /data/robodojo-assets [--verify|--dry-run|--prune|--if-new]  # r2s sync-assets
    python3 asset_client.py status --root /data/robodojo-assets
"""

import argparse
import fcntl
import gzip
import hashlib
import http.client
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import time
from urllib.parse import quote, urlparse

TOPS = ("Assets", "sources")  # same as asset_store.TOPS
MARKER = "Assets/.r2s_release.json"  # the release a mirror holds, relative to its root
HASHES = ".r2s_hashes.json"  # path -> [size, mtime_ns, sha256], so a sync does not rehash 100 GB each time


class Api:
    def __init__(self, url, token):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            sys.exit(f"bad gateway address: {url!r} (set R2S_URL, e.g. http://host:10081)")
        self.https, self.host, self.port = u.scheme == "https", u.hostname, u.port
        self.headers = {"Authorization": f"Bearer {token}"}

    def connect(self, timeout=300):
        cls = http.client.HTTPSConnection if self.https else http.client.HTTPConnection
        return cls(self.host, self.port, timeout=timeout)

    def request(self, method, path, body=None, headers=None):
        conn = self.connect()
        try:
            conn.request(method, path, body, {**self.headers, "Accept-Encoding": "gzip", **(headers or {})})
            resp = conn.getresponse()
            data = resp.read()
        finally:
            conn.close()
        if resp.getheader("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
        try:
            doc = json.loads(data)
        except ValueError:
            doc = {"error": data[:200].decode(errors="replace")}
        if resp.status != 200:
            sys.exit(f"{method} {path}: {resp.status} {doc.get('error') if isinstance(doc, dict) else doc}")
        return doc

    def download(self, sha, dest):
        """The blob into `dest` (a temporary name next to its place), checked against its sha256."""
        conn = self.connect()
        try:
            conn.request("GET", f"/api/assets/blob/{sha}", headers=self.headers)
            resp = conn.getresponse()
            if resp.status != 200:
                raise OSError(f"blob {sha}: {resp.status}")
            digest = hashlib.sha256()
            with open(dest, "wb") as out:
                while chunk := resp.read(1 << 20):
                    digest.update(chunk)
                    out.write(chunk)
        finally:
            conn.close()
        if digest.hexdigest() != sha:
            os.unlink(dest)
            raise OSError(f"blob {sha}: content does not match its sha256")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def submit(api, root, paths, note):
    root = Path(root).resolve()
    rels = []
    for p in paths:
        full = (root / p) if not Path(p).is_absolute() else Path(p)
        rel = Path(os.path.abspath(full)).relative_to(root).as_posix()
        if rel.split("/")[0] not in TOPS or not os.path.lexists(full):
            sys.exit(f"{p}: not under {root}/{{{','.join(TOPS)}}}, or missing")
        rels.append(rel)
    with tempfile.NamedTemporaryFile(suffix=".tar") as tmp:
        with tarfile.open(fileobj=tmp, mode="w") as tar:
            for rel in rels:
                tar.add(root / rel, arcname=rel, filter=lambda m: None if "/.r2s" in f"/{m.name}" else m)
        size = tmp.tell()
        tmp.seek(0)
        print(f"uploading {size / 1e6:.1f} MB ({len(rels)} path(s))", file=sys.stderr, flush=True)
        conn = api.connect(timeout=600)
        try:
            headers = {**api.headers, "Content-Type": "application/x-tar", "Content-Length": str(size)}
            conn.request("POST", f"/api/assets/submissions?note={quote(note)}", tmp, headers)
            resp = conn.getresponse()
            doc = json.loads(resp.read() or b"{}")
        finally:
            conn.close()
    if resp.status != 200:
        sys.exit(f"refused ({resp.status}): {doc.get('error')}")
    counts = doc["counts"]
    print(
        f"submission {doc['id']}: {counts['added']} added, {counts['replaced']} replaced, "
        f"{counts['unchanged']} unchanged; waiting for review on the platform (资产入库)"
    )
    for w in doc["warnings"]:
        print(f"  warning: {w}")
    return doc


def walk(root):
    """Every file and link under the mirror's tops (not following links), relative to root."""
    for top in TOPS:
        for dirpath, dirnames, filenames in os.walk(root / top):
            rel_dir = Path(dirpath).relative_to(root).as_posix()
            for name in [*filenames, *[d for d in dirnames if os.path.islink(os.path.join(dirpath, d))]]:
                if not name.startswith(".r2s"):
                    yield f"{rel_dir}/{name}"
            dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]


def sync(api, root, verify=False, dry_run=False, prune=False, if_new=False):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    lock = open(root / ".r2s_sync.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("another sync is running on this mirror")
    status = api.request("GET", "/api/assets/status")
    cache = load_json(root / HASHES) or {}
    have = load_json(root / MARKER) or {}
    if if_new and have.get("release") == status["release"]:
        # the same release: only what was deleted here is put back, so edits in progress are left alone
        files, links, extra = {p: (sha, None) for p, sha in have["files"].items()}, have.get("links", {}), []
        fetch = [p for p in files if not os.path.lexists(root / p)]
        relink = [p for p in links if not os.path.lexists(root / p)]
        if not (fetch or relink):
            print(f"mirror already at release {status['release']}")
            return 0
        print(f"release {status['release']}: {len(fetch)} deleted file(s) and {len(relink)} link(s) to put back")
    else:
        manifest = api.request("GET", f"/api/assets/release?n={status['release']}")
        files, links = manifest["files"], manifest["links"]
        fetch, relink, extra, checked = [], [], [], 0
        for path, (sha, size) in files.items():
            full = root / path
            try:
                st = os.lstat(full)
            except FileNotFoundError:
                fetch.append(path)
                continue
            if not os.path.isfile(full) or os.path.islink(full) or st.st_size != size:
                fetch.append(path)
                continue
            known = cache.get(path)
            if known and known[:2] == [st.st_size, st.st_mtime_ns] and not verify:
                ok = known[2] == sha
            else:
                got = sha256(full)
                checked += 1
                cache[path] = [st.st_size, st.st_mtime_ns, got]
                ok = got == sha
            if not ok:
                fetch.append(path)
        for path, target in links.items():
            full = root / path
            if not (os.path.islink(full) and os.readlink(full) == target):
                relink.append(path)
        wanted = files.keys() | links.keys()
        extra = [p for p in walk(root) if p not in wanted] if prune or dry_run else []
        print(
            f"release {status['release']}: {len(files)} files, {len(links)} links; hashed {checked}; "
            f"{len(fetch)} to download, {len(relink)} links to set"
            + (f", {len(extra)} not in the release" if prune or dry_run else "")
        )
    if dry_run:
        for label, paths in (("download", fetch), ("link", relink), ("not in the release", extra)):
            for p in paths[:50]:
                print(f"  {label}: {p}")
        return 0
    if not prune:
        extra = []
    now = time.time_ns()
    trash = root / ".r2s_trash" / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now // 10**9))}-{now % 10**9:09d}"

    def set_aside(path):
        full = root / path
        if os.path.lexists(full):
            dest = trash / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(full, dest)

    for path in extra:
        set_aside(path)
    failed = 0
    for i, path in enumerate(fetch, 1):
        sha, size = files[path]
        full = root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        part = full.with_name(f".r2s_part_{full.name}")
        try:
            api.download(sha, part)
        except OSError as exc:
            print(f"  failed: {path}: {exc}", file=sys.stderr)
            failed += 1
            continue
        set_aside(path)  # someone's change to a published file is kept in the trash, not overwritten
        os.chmod(part, 0o644)
        os.replace(part, full)
        st = os.stat(full)
        cache[path] = [st.st_size, st.st_mtime_ns, sha]
        if i % 100 == 0:
            print(f"  downloaded {i}/{len(fetch)}", flush=True)
    for path in relink:
        full = root / path
        set_aside(path)
        full.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(links[path], full)
    write_json(root / HASHES, {p: v for p, v in cache.items() if p in files})
    if failed:
        print(f"{failed} download(s) failed: the mirror is not marked as release {status['release']}")
        return 1
    marker = {
        "release": status["release"],
        "at": status["at"],
        "synced_at": time.time(),
        "files": {p: sha for p, (sha, _) in files.items()},
        "links": links,
    }
    write_json(root / MARKER, marker)
    if trash.exists():
        print(f"set aside what was replaced or not in the release in {trash}")
    print(f"mirror at release {status['release']}")
    return 0


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("submit", "sync", "status"))
    parser.add_argument("paths", nargs="*", help="submit: paths under --root, e.g. Assets/Object/Real2Sim/Rigid/cup/1")
    parser.add_argument("--root", type=Path, required=True, help="the folder holding Assets/ (and sources/)")
    parser.add_argument("--note", default="", help="submit: what this is and how it was checked")
    parser.add_argument("--verify", action="store_true", help="sync: rehash every file, not only changed ones")
    parser.add_argument("--dry-run", action="store_true", help="sync: only report what would change")
    parser.add_argument("--prune", action="store_true", help="sync: also set aside files the release does not have")
    parser.add_argument("--if-new", action="store_true", help="sync: at the newest, only restore deleted files")
    parser.add_argument("--url", default=os.environ.get("R2S_URL"), help="the gateway, default $R2S_URL")
    parser.add_argument("--key-file", type=Path, help="file with the API key, default $R2S_API_KEY")
    args = parser.parse_args()
    token = args.key_file.read_text().strip() if args.key_file else os.environ.get("R2S_API_KEY", "")
    if not (args.url and token):
        parser.error("needs the gateway address (R2S_URL / --url) and an API key (R2S_API_KEY / --key-file)")
    api = Api(args.url, token)
    if args.command == "submit":
        if not args.paths or not args.note.strip():
            parser.error("submit needs paths and --note")
        submit(api, args.root, args.paths, args.note.strip())
    elif args.command == "sync":
        sys.exit(sync(api, args.root, args.verify, args.dry_run, args.prune, args.if_new))
    else:
        status = api.request("GET", "/api/assets/status")
        have = load_json(args.root / MARKER) or {}
        print(
            json.dumps(
                {"library": status, "mirror": {k: have.get(k) for k in ("release", "at", "synced_at")}},
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
