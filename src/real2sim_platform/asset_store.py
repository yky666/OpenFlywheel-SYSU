"""The long-term asset library of BanzhiFlywheel: the one copy of Assets/ (and of the source packs its links point
into) that the simulation machines mirror. It lives on dsw-1's NAS and is served by data_service.py behind gateway.py;
see ASSET_STORE.md.

    <root>/blobs/<ab>/<sha256>         file contents, written once and never changed
    <root>/releases/<n>.json.gz        release n: every file path -> [sha256, size], every link path -> its target
    <root>/releases/log.jsonl          one line per release: who, when, from which submission, what changed
    <root>/submissions/<id>.json       an upload: its files and links, what it changes, its checks, its review
    <root>/tmp/                        uploads being received

Paths are relative to the library root, whose top-level folders are TOPS. A submission is a tar uploaded with a
write API key; it only adds or replaces files and links, and becomes the next release when a simulation-platform
admin approves it in the page. Removing paths is done here on the command line (--remove), as a release like any
other, so every state the library was ever in can be listed and restored.

Usage (on dsw-1):
    python3 asset_store.py --root /mnt/workspace/r2s-assets --import-tar - --by 张三 --note "5090-2 shared library"
    python3 asset_store.py --root ... --remove Assets/Object/Real2Sim/Rigid/cup/00009 --by 张三 --note "broken"
    python3 asset_store.py --root ... --archive /mnt/data/r2s-assets    # copy new blobs and releases to OSS
    python3 asset_store.py --root ... --status
"""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import sys
import tarfile
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

TOPS = ("Assets", "sources")  # what the library holds, as on 5090-2 under MOUNT
MOUNT = "/data/robodojo-assets"  # where the mirrors keep the library; absolute links must point inside it
OBJECT_DIR = re.compile(r"Assets/Object/[^/]+/[^/]+/[^/]+/[^/]+")  # Object/<library>/<type>/<category>/<index>
MODEL_SUFFIXES = (".usd", ".usda", ".usdc", ".usdz")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
SUBMISSION_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
SHA = re.compile(r"[0-9a-f]{64}")
MAX_SUBMISSION = 8 << 30
MAX_JSON_CHECK = 16 << 20  # .json files up to this size are parsed at upload
LIST_LIMIT = 2000  # paths shown per change list of a submission


def clean(name):
    """The library path of a tar member name, or None if it may not be in the library."""
    if not name or name.startswith("/") or "\\" in name:
        return None
    parts = PurePosixPath(name).parts  # "./" and "." components are dropped
    if not parts or parts[0] not in TOPS or any(p == ".." or p.startswith(".r2s") for p in parts):
        return None
    return "/".join(parts)


def link_target(path, target):
    """The library path a link at `path` points to (None when it points outside the library)."""
    if target.startswith("/"):
        rel = os.path.relpath(target, MOUNT)
    else:
        rel = os.path.normpath(os.path.join(os.path.dirname(path), target))
    rel = rel.replace(os.sep, "/")
    return None if rel.startswith("..") or rel.split("/")[0] not in TOPS else rel


class Store:
    def __init__(self, root):
        self.root = Path(root)
        for sub in ("blobs", "releases", "submissions", "tmp"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()  # one release at a time; one process serves the library
        self._release = (None, None)  # (n, manifest) last read
        for part in (self.root / "tmp").glob("*.part"):  # uploads cut off a day ago or more
            if time.time() - part.stat().st_mtime > 86400:
                part.unlink(missing_ok=True)

    # ---------- blobs ----------
    def blob(self, sha):
        return self.root / "blobs" / sha[:2] / sha

    def put_blob(self, stream):
        """Store the stream's bytes: [sha256, size]. A blob that exists is left as it is."""
        tmp = self.root / "tmp" / f"{secrets.token_hex(8)}.part"
        digest, size = hashlib.sha256(), 0
        with tmp.open("wb") as out:
            while chunk := stream.read(1 << 20):
                digest.update(chunk)
                size += len(chunk)
                out.write(chunk)
        sha = digest.hexdigest()
        dest = self.blob(sha)
        if dest.is_file():
            tmp.unlink()
        else:
            dest.parent.mkdir(exist_ok=True)
            os.chmod(tmp, 0o444)
            os.replace(tmp, dest)
        return [sha, size]

    # ---------- releases ----------
    def current(self):
        """The number of the newest release, 0 when there is none."""
        found = [int(p.name.split(".")[0]) for p in (self.root / "releases").glob("*.json.gz")]
        return max(found, default=0)

    def manifest(self, n=None):
        n = self.current() if n is None else n
        if not n:
            return {"release": 0, "files": {}, "links": {}}
        if self._release[0] == n:
            return self._release[1]
        doc = json.loads(gzip.decompress((self.root / "releases" / f"{n}.json.gz").read_bytes()))
        self._release = (n, doc)
        return doc

    def log(self):
        path = self.root / "releases" / "log.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def publish(self, files, links, removed, by, note, submission=None):
        """Write the next release from the current one: `files` and `links` added or replaced, paths in `removed`
        (and everything under them) dropped. Returns its log entry. Call with self.lock held."""
        base = self.manifest()
        new_files, new_links = dict(base["files"]), dict(base["links"])
        gone = []
        for prefix in removed:
            for table in (new_files, new_links):
                for path in [p for p in table if p == prefix or p.startswith(prefix + "/")]:
                    del table[path]
                    gone.append(path)
        changes = diff(base, files, links)
        new_files.update(files)
        for path, target in links.items():
            new_links[path] = target
            new_files.pop(path, None)
        for path in files:
            new_links.pop(path, None)
        n = base["release"] + 1
        entry = {
            "release": n,
            "at": time.time(),
            "by": by,
            "note": note,
            "submission": submission,
            "added": len(changes["added"]),
            "replaced": len(changes["replaced"]),
            "removed": len(gone),
            "files": len(new_files),
            "links": len(new_links),
            "bytes": sum(size for _, size in new_files.values()),
        }
        doc = {**entry, "files": new_files, "links": new_links, "removed_paths": sorted(gone)}
        tmp = self.root / "tmp" / f"release-{n}.json.gz"
        tmp.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode(), 6))
        try:  # the service and this file's command line both publish: whoever links release n first has it
            os.link(tmp, self.root / "releases" / f"{n}.json.gz")
        except FileExistsError:
            raise RuntimeError(f"release {n} was just published by another process; try again") from None
        finally:
            tmp.unlink()
        with (self.root / "releases" / "log.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._release = (n, doc)
        return entry

    # ---------- submissions ----------
    def ingest(self, stream):
        """Read a tar (plain or compressed) into blobs: ({path: [sha, size]}, {path: link target}).
        Raises ValueError for a member that may not be in the library."""
        files, links = {}, {}
        with tarfile.open(fileobj=stream, mode="r|*") as tar:
            for member in tar:
                if member.isdir():  # folders follow from the paths of what is in them
                    continue
                path = clean(member.name)
                if path is None:
                    raise ValueError(f"路径不合法（只收 {' / '.join(TOPS)} 下的相对路径）：{member.name}")
                if member.issym():
                    links[path] = member.linkname
                elif member.islnk():  # a hard link to an earlier member
                    first = clean(member.linkname)
                    if first not in files:
                        raise ValueError(f"硬链接指向包里没有的文件：{member.name}")
                    files[path] = files[first]
                elif member.isfile():
                    files[path] = self.put_blob(tar.extractfile(member))
                else:
                    raise ValueError(f"只收普通文件和软链接：{member.name}")
        if not files and not links:
            raise ValueError("包里没有文件")
        return files, links

    def check(self, files, links):
        """(errors, warnings) of applying `files` and `links` to the current release."""
        base = self.manifest()
        merged_files = {**{p: v for p, v in base["files"].items() if p not in links}, **files}
        merged_links = {**{p: v for p, v in base["links"].items() if p not in files}, **links}
        errors, warnings = [], []
        dirs = {str(PurePosixPath(p).parent) for p in [*merged_files, *merged_links]}
        dirs = {parent for d in dirs for parent in [d, *map(str, PurePosixPath(d).parents)]}
        for path in [*files, *links]:
            for parent in map(str, PurePosixPath(path).parents):
                if parent in merged_files or parent in merged_links:
                    errors.append(f"{path}：上级 {parent} 在库里是文件或软链接")
                    break
            if path in dirs:
                errors.append(f"{path}：库里这是一个目录，不能换成文件或软链接")
        for path, target in links.items():
            rel = link_target(path, target)
            if rel is None:
                errors.append(f"{path} -> {target}：软链接指到库外（绝对路径要在 {MOUNT}/ 下）")
            elif rel not in merged_files and rel not in merged_links and rel not in dirs:
                warnings.append(f"{path} -> {target}：指向的路径库里没有")
        for path, (sha, size) in files.items():
            if path.endswith(".json") and size <= MAX_JSON_CHECK:
                try:
                    json.loads(self.blob(sha).read_bytes())
                except ValueError:  # sources/ are third-party packs kept verbatim (e.g. .vscode/*.json with comments)
                    (errors if path.startswith("Assets/") else warnings).append(f"{path}：不是合法的 JSON")
        touched = {m[0] for p in [*files, *links] if (m := OBJECT_DIR.match(p)) and p[m.end() :].startswith("/")}
        for d in sorted(touched):
            if d in merged_links:
                continue
            inside = [p for p in merged_files if p.startswith(d + "/")]
            if f"{d}/metadata.json" not in merged_files:
                warnings.append(f"{d}：没有 metadata.json")
            if not any(p.endswith(MODEL_SUFFIXES) for p in inside):
                warnings.append(f"{d}：没有 USD 模型文件")
        return errors, warnings

    def submit(self, stream, user, note):
        """Receive one upload as a pending submission (raises ValueError when it is refused)."""
        files, links = self.ingest(stream)
        errors, warnings = self.check(files, links)
        if errors:
            raise ValueError("提交被拒绝：\n" + "\n".join(errors[:50]))
        base = self.manifest()
        changes = diff(base, files, links)
        if not changes["added"] and not changes["replaced"]:
            raise ValueError("包里的文件和资产库现在的版本完全一样，没有要入库的内容")
        new_bytes = sum(size for p, (_, size) in files.items() if p in changes["added"] or p in changes["replaced"])
        sid = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        doc = {
            "id": sid,
            "state": "pending",
            "by": user["username"],
            "name": user.get("name") or user["username"],
            "key": user.get("key"),
            "at": time.time(),
            "note": note,
            "base_release": base["release"],
            "files": files,
            "links": links,
            "changes": changes,
            "warnings": warnings,
            "bytes": new_bytes,
        }
        self.save_submission(doc)
        return summary(doc)

    def submission(self, sid):
        if not SUBMISSION_ID.fullmatch(sid or ""):
            return None
        path = self.root / "submissions" / f"{sid}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def save_submission(self, doc):
        path = self.root / "submissions" / f"{doc['id']}.json"
        tmp = self.root / "tmp" / f"{doc['id']}.json"
        tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def submissions(self):
        docs = [json.loads(p.read_text(encoding="utf-8")) for p in (self.root / "submissions").glob("*.json")]
        return [summary(d) for d in sorted(docs, key=lambda d: d["at"], reverse=True)]

    def review(self, sid, verdict, user, note):
        """Approve (publish as the next release) or reject a pending submission; returns it."""
        with self.lock:
            doc = self.submission(sid)
            if not doc:
                raise LookupError(f"没有提交 {sid}")
            if doc["state"] != "pending":
                raise PermissionError(f"这次提交已经{STATE_LABELS[doc['state']]}")
            stamp = {"by": user["username"], "name": user.get("name") or user["username"], "at": time.time()}
            if verdict == "approve":
                errors, warnings = self.check(doc["files"], doc["links"])  # the library may have moved on
                if errors:
                    raise ValueError("和资产库现在的版本冲突，不能入库：\n" + "\n".join(errors[:50]))
                entry = self.publish(doc["files"], doc["links"], [], stamp["name"], doc.get("note"), sid)
                doc.update(state="approved", release=entry["release"], warnings=warnings)
            else:
                doc["state"] = "rejected"
            doc["review"] = {**stamp, "note": note}
            self.save_submission(doc)
            return summary(doc)

    def status(self):
        doc, subs = self.manifest(), self.submissions()
        log = self.log()
        return {
            "release": doc["release"],
            "at": doc.get("at"),
            "by": doc.get("by"),
            "files": len(doc["files"]),
            "links": len(doc["links"]),
            "bytes": sum(size for _, size in doc["files"].values()),
            "pending": sum(s["state"] == "pending" for s in subs),
            "archive": load_json(self.root / "archive.json"),
            "releases": len(log),
        }

    # ---------- OSS backup ----------
    def archive(self, dest):
        """Copy blobs and releases missing at `dest` there, one file at a time (the OSS mount takes at most 8
        concurrent reads and writes). Returns what it copied."""
        dest = Path(dest)
        copied = 0
        for sub in ("blobs", "releases"):
            for src in sorted((self.root / sub).rglob("*")):
                if not src.is_file():
                    continue
                out = dest / src.relative_to(self.root)
                if out.is_file() and out.stat().st_size == src.stat().st_size and sub == "blobs":
                    continue
                out.parent.mkdir(parents=True, exist_ok=True)
                part = out.with_name(out.name + ".part")
                shutil.copyfile(src, part)
                os.replace(part, out)
                copied += 1
        state = {"release": self.current(), "at": time.time(), "dest": str(dest), "copied": copied}
        (self.root / "archive.json").write_text(json.dumps(state), encoding="utf-8")
        return state


STATE_LABELS = {"pending": "待审核", "approved": "通过入库", "rejected": "被驳回"}


def diff(base, files, links):
    added, replaced = [], []
    for path, (sha, _) in files.items():
        old = base["files"].get(path)
        if old is None and path not in base["links"]:
            added.append(path)
        elif old is None or old[0] != sha:
            replaced.append(path)
    for path, target in links.items():
        if path not in base["links"] and path not in base["files"]:
            added.append(path)
        elif base["links"].get(path) != target:
            replaced.append(path)
    unchanged = len(files) + len(links) - len(added) - len(replaced)
    return {"added": sorted(added), "replaced": sorted(replaced), "unchanged": unchanged}


def summary(doc):
    """A submission without its file tables: what the page lists."""
    changes = doc["changes"]
    images = [
        {"path": p, "sha": doc["files"][p][0]}
        for p in [*changes["added"], *changes["replaced"]]
        if p.lower().endswith(IMAGE_SUFFIXES) and p in doc["files"]
    ][:24]
    return {
        **{k: v for k, v in doc.items() if k not in ("files", "links", "changes")},
        "added": changes["added"][:LIST_LIMIT],
        "replaced": changes["replaced"][:LIST_LIMIT],
        "counts": {k: len(v) if isinstance(v, list) else v for k, v in changes.items()},
        "images": images,
    }


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Limited:
    """At most `left` bytes of a request body, for tarfile's streaming reads."""

    def __init__(self, stream, left):
        self.stream, self.left = stream, left

    def read(self, n=-1):
        if self.left <= 0:
            return b""
        n = self.left if n is None or n < 0 else min(n, self.left)
        data = self.stream.read(n)
        self.left -= len(data)
        return data


class AssetRoutes:
    """/api/assets/*, for the handler of data_service.py. Needs class attributes `assets` (a Store, or None when this
    service holds no library) and `archive_to` (an OSS directory, or None), and self.user from the gateway."""

    archive_lock = threading.Lock()

    def asset_route(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/assets/"):
            return False
        if not self.assets:
            self.send_json({"error": "这台服务器上没有配置资产库（data_service.py --assets-root）"}, 404)
            return True
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        parts = url.path[len("/api/assets/") :].split("/")
        method = self.command
        if method in ("GET", "HEAD"):
            self.asset_read(parts, query)
        elif method == "POST" and parts == ["submissions"]:
            self.asset_submit(query)
        elif method == "POST" and len(parts) == 3 and parts[0] == "submissions" and parts[2] in ("approve", "reject"):
            self.asset_review(parts[1], parts[2])
        else:
            self.send_json({"error": "资产库不支持这个操作"}, 405)
        return True

    def asset_read(self, parts, query):
        store = self.assets
        if parts == ["status"]:
            return self.send_json(store.status())
        if parts == ["releases"]:
            return self.send_json(list(reversed(store.log()))[:200])
        if parts == ["release"]:
            n = int(query["n"]) if query.get("n", "").isdigit() else store.current()
            path = store.root / "releases" / f"{n}.json.gz"
            if not path.is_file():
                return self.send_json({"error": f"没有版本 {n}"}, 404)
            return self.send_release(path)
        if parts == ["submissions"]:
            return self.send_json(store.submissions())
        if len(parts) == 2 and parts[0] == "submissions":
            doc = store.submission(parts[1])
            return self.send_json(summary(doc)) if doc else self.send_json({"error": "没有这次提交"}, 404)
        if len(parts) == 2 and parts[0] == "blob" and SHA.fullmatch(parts[1]):
            path = store.blob(parts[1])
            if not path.is_file():
                return self.send_json({"error": "没有这个文件"}, 404)
            return self.send_blob(path, unquote(query.get("name", "")))
        self.send_json({"error": "没有这个接口"}, 404)

    def send_release(self, path):
        body = path.read_bytes()
        gz = "gzip" in self.headers.get("Accept-Encoding", "")
        body = body if gz else gzip.decompress(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Cache-Control", "private, max-age=31536000, immutable")  # a release never changes
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_blob(self, path, name):
        types = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", types.get(Path(name).suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "private, max-age=31536000, immutable")
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as f:
            while chunk := f.read(1 << 20):
                self.wfile.write(chunk)

    def asset_submit(self, query):
        user = self.user
        length = int(self.headers.get("Content-Length") or 0)
        refusal = None
        if user.get("via") != "key":
            refusal = 403, "资产只能用读写 API key 提交（asset_client.py submit），网页上只做审核"
        elif user.get("guest"):
            refusal = 403, "访客账号不能提交资产"
        elif not 0 < length <= MAX_SUBMISSION:
            refusal = 413, f"提交要带 Content-Length，最大 {MAX_SUBMISSION >> 30} GB"
        if refusal:
            return self.send_json({"error": refusal[1]}, refusal[0], close=True)
        body = Limited(self.rfile, length)
        try:
            doc = self.assets.submit(body, user, str(query.get("note") or "").strip()[:500])
        except (ValueError, tarfile.TarError, EOFError) as exc:
            while body.read(1 << 20):  # the rest of the upload, so the gateway hears the answer
                pass
            return self.send_json({"error": str(exc)}, 400)
        self.send_json(doc)

    def asset_review(self, sid, action):
        user = self.user
        if user.get("via") == "key":
            return self.send_json({"error": "审核资产要在网页上登录操作，API key 不能审核"}, 403)
        if not user.get("sim_admin"):
            return self.send_json({"error": "只有仿真平台管理员可以审核资产入库"}, 403)
        data = self.body() or {}
        note = str(data.get("note") or "").strip()[:500]
        if action == "reject" and not note:
            return self.send_json({"error": "驳回要写明原因"}, 400)
        try:
            doc = self.assets.review(sid, action, user, note)
        except LookupError as exc:
            return self.send_json({"error": str(exc)}, 404)
        except (PermissionError, ValueError) as exc:
            return self.send_json({"error": str(exc)}, 409)
        if action == "approve" and self.archive_to:
            threading.Thread(target=self.backup, daemon=True).start()
        self.send_json(doc)

    @classmethod
    def backup(cls):
        if not cls.archive_lock.acquire(blocking=False):
            return  # one copy at a time; the next approval copies what this one missed
        try:
            cls.assets.archive(cls.archive_to)
        except OSError as exc:
            print(f"asset archive failed: {exc}", file=sys.stderr, flush=True)
        finally:
            cls.archive_lock.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--import-tar", metavar="FILE", help="publish a tar ('-' for stdin) directly, without review")
    parser.add_argument("--remove", nargs="+", metavar="PATH", help="publish a release without these paths")
    parser.add_argument("--archive", type=Path, metavar="DIR", help="copy new blobs and releases to DIR (OSS)")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--by", help="who, for --import-tar / --remove")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    store = Store(args.root)
    if (args.import_tar or args.remove) and not args.by:
        parser.error("--by NAME: who made this release")
    if args.import_tar:
        stream = sys.stdin.buffer if args.import_tar == "-" else open(args.import_tar, "rb")
        with stream:
            files, links = store.ingest(stream)
        errors, warnings = store.check(files, links)
        if errors:
            sys.exit("refused:\n" + "\n".join(errors[:50]))
        with store.lock:
            print(json.dumps(store.publish(files, links, [], args.by, args.note), ensure_ascii=False))
        print(f"{len(warnings)} warning(s)" + "".join(f"\n  {w}" for w in warnings[:50]))
    if args.remove:
        paths = [clean(p.rstrip("/")) for p in args.remove]
        if None in paths:
            parser.error("paths start with one of: " + ", ".join(TOPS))
        with store.lock:
            entry = store.publish({}, {}, paths, args.by, args.note)
        print(json.dumps(entry, ensure_ascii=False))
        if not entry["removed"]:
            print("nothing matched: this release equals the one before", file=sys.stderr)
    if args.archive:
        print(json.dumps(store.archive(args.archive)))
    if args.status or not (args.import_tar or args.remove or args.archive):
        print(json.dumps(store.status(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
