"""Pull only a job's assets into an isolated mirror; never marks it as a full release.

    python asset_client.py pull --ssh HOST --source-root /path/to/shared-assets \
        --root /path/to/run-assets --cache /path/to/cache --paths-from needs.txt
    python asset_client.py pull --url https://platform --key-file KEY \
        --root /path/to/run-assets --cache /path/to/cache --paths-from needs.txt

The HTTP mode uses the existing platform release/blob API. SSH mode is read-only
on the provider and supports existing library aliases without copying symlinks.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from urllib.parse import urlparse
import urllib.request


def safe_path(value):
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or path.parts[:1] not in [("Assets",), ("sources",)]:
        raise ValueError(f"Asset path must stay under Assets/ or sources/: {value!r}")
    return path.as_posix()


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def select(manifest, requests):
    files, links = manifest["files"], manifest.get("links", {})
    selected = {}

    def resolve(path):
        seen = set()
        while True:
            prefix = next((p for p in links if path == p or path.startswith(p + "/")), None)
            if prefix is None:
                return path
            if prefix in seen:
                raise ValueError(f"Cyclic asset alias: {prefix}")
            seen.add(prefix)
            target = safe_path(posixpath.normpath(posixpath.join(posixpath.dirname(prefix), links[prefix])))
            path = target + path[len(prefix) :]

    for line in requests:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        optional = line.startswith("?")
        choices = line.lstrip("?").split("|")
        for choice in choices:
            choice = safe_path(choice)
            target = resolve(choice)
            matching = {p: v for p, v in files.items() if p == target or p.startswith(target + "/")}
            if matching:
                selected.update({choice + p[len(target) :]: tuple(v) for p, v in matching.items()})
                break
        else:
            if not optional:
                raise FileNotFoundError(f"Required asset not in published library: {line}")
    for path, (digest, size) in selected.items():
        safe_path(path)
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or size < 0:
            raise ValueError(f"Invalid asset digest/size: {path}")
    return selected


REMOTE_SCAN = r"""
import hashlib,json,pathlib,sys
request=json.load(sys.stdin);root=pathlib.Path(request['root']).resolve();files={}
def safe(rel):
 p=pathlib.PurePosixPath(rel)
 if p.is_absolute() or '..' in p.parts or p.parts[:1] not in [('Assets',),('sources',)]:raise ValueError(rel)
 return root/rel
def scan(path,relative,parents=()):
 resolved=path.resolve()
 resolved.relative_to(root)
 if resolved in parents:raise ValueError('Cyclic alias: '+relative)
 if resolved.is_dir():
  for child in sorted(resolved.iterdir()):scan(child,relative+'/'+child.name,parents+(resolved,))
 elif resolved.is_file():
  h=hashlib.sha256()
  with resolved.open('rb') as f:
   for data in iter(lambda:f.read(1048576),b''):h.update(data)
  files[relative]=[h.hexdigest(),resolved.stat().st_size]
for row in request['requests']:
 row=row.strip()
 if not row or row.startswith('#'):continue
 for rel in row.lstrip('?').split('|'):
  p=safe(rel)
  if p.exists():scan(p,rel);break
 else:
  if not row.startswith('?'):raise FileNotFoundError(row)
print(json.dumps({'files':files,'links':{},'release':'ssh-read-only-snapshot'}))
"""

REMOTE_TAR = r"""
import json,pathlib,sys,tarfile
r=json.load(sys.stdin);root=pathlib.Path(r['root']).resolve()
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as t:
 for rel in r['paths']:
  p=(root/rel).resolve();p.relative_to(root)
  if not p.is_file():raise ValueError(rel)
  t.add(p,arcname=rel,recursive=False)
"""


class SSH:
    def __init__(self, host, root):
        if host.startswith("-"):
            raise ValueError("Invalid SSH host")
        self.host, self.root = host, root

    def command(self, code):
        return ["ssh", "--", self.host, "python3 -c " + shlex.quote(code)]

    def manifest(self, requests):
        output = subprocess.check_output(
            self.command(REMOTE_SCAN),
            input=json.dumps(dict(root=self.root, requests=requests)).encode(),
        )
        return json.loads(output)

    def fetch(self, selected, cache):
        process = subprocess.Popen(self.command(REMOTE_TAR), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        process.stdin.write(json.dumps(dict(root=self.root, paths=list(selected))).encode())
        process.stdin.close()
        try:
            seen = set()
            with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
                for entry in archive:
                    if entry.name not in selected or not entry.isfile() or entry.name in seen:
                        raise ValueError(f"Unexpected asset in transfer: {entry.name}")
                    digest, size = selected[entry.name]
                    with archive.extractfile(entry) as stream:
                        save_blob(stream, cache, digest, size)
                    seen.add(entry.name)
            if process.wait() or seen != set(selected):
                raise OSError("Incomplete SSH asset transfer")
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.terminate()
                process.wait()


class HTTP:
    def __init__(self, url, token):
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
            raise ValueError("Invalid platform URL")
        self.url, self.token = url.rstrip("/"), token

    def open(self, path):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        request = urllib.request.Request(self.url + path, headers={"Authorization": "Bearer " + self.token})
        return urllib.request.build_opener(NoRedirect).open(request, timeout=300)

    def request(self, path):
        with self.open(path) as stream:
            return json.load(stream)

    def manifest(self, requests):
        status = self.request("/api/assets/status")
        manifest = self.request(f"/api/assets/release?n={status['release']}")
        return dict(manifest, release=status["release"])

    def fetch(self, selected, cache):
        for digest, size in set(selected.values()):
            with self.open("/api/assets/blob/" + digest) as stream:
                save_blob(stream, cache, digest, size)


def save_blob(stream, cache, digest, size):
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as output:
        temp = Path(output.name)
    try:
        with temp.open("wb") as output:
            shutil.copyfileobj(stream, output)
        if temp.stat().st_size != size or sha256(temp) != digest:
            raise OSError(f"Asset hash/size mismatch: {digest}")
        dest = cache / digest
        if dest.exists():
            os.chmod(dest, 0o644)
        os.replace(temp, dest)
        os.chmod(dest, 0o444)
    finally:
        temp.unlink(missing_ok=True)


def pull(provider, requests, root, cache, dry_run=False):
    manifest = provider.manifest(requests)
    selected = select(manifest, requests)
    if dry_run:
        return dict(files=len(selected), bytes=sum(v[1] for v in selected.values()), dry_run=True)
    root, cache = Path(root).resolve(), Path(cache).resolve()
    root.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    missing = {p: v for p, v in selected.items() if not (cache / v[0]).is_file() or sha256(cache / v[0]) != v[0]}
    provider.fetch(missing, cache)
    stamp = str(time.time_ns())
    for relative, (digest, size) in selected.items():
        dest = root / relative
        dest.parent.resolve().relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and not dest.is_symlink() and sha256(dest) == digest:
            continue
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(cache / digest, temp)
            os.chmod(temp, 0o644)
            if temp.stat().st_size != size or sha256(temp) != digest:
                raise OSError(f"Asset changed in cache: {relative}")
            if os.path.lexists(dest):
                backup = root / ".r2s_trash" / stamp / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(dest, backup)
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
    receipt = dict(release=manifest.get("release"), partial=True, files=selected, pulled_at=time.time())
    temp = root / ".openflywheel-pull.tmp"
    temp.write_text(json.dumps(receipt, indent=2) + "\n")
    temp.replace(root / ".openflywheel-pull.json")
    return dict(files=len(selected), fetched=len(missing), partial=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["pull"])
    parser.add_argument("--ssh")
    parser.add_argument("--source-root", default="/data/robodojo-assets")
    parser.add_argument("--url", default=os.environ.get("R2S_URL"))
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--paths-from", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    requests = args.paths_from.read_text().splitlines()
    if args.ssh:
        provider = SSH(args.ssh, args.source_root)
    else:
        token = args.key_file.read_text().strip() if args.key_file else os.environ.get("R2S_API_KEY")
        if not args.url or not token:
            parser.error("use --ssh or platform --url and --key-file/R2S_API_KEY")
        provider = HTTP(args.url, token)
    print(json.dumps(pull(provider, requests, args.root, args.cache, args.dry_run)))


if __name__ == "__main__":
    main()
