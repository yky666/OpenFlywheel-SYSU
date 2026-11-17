"""Public entry of BanzhiFlywheel, on the public server (Aliyun): the page, sign-in, accounts and API keys, and a
reverse proxy to the two backends, each on 127.0.0.1 through its own reverse tunnel (SPLIT.md):
    sim   server.py --gateway-secret, on 5090-2: scenes, objects, tasks, episodes, evaluations, files, GPUs
    data  data_service.py, on dsw-1: the datasets product (datasets.py), read where the OSS mount is, and the
          long-term asset library (asset_store.py, /api/assets/*) on its NAS
Each proxied request carries the asking account signed with that backend's own secret (core.sign_identity); the
browser's cookie and API key never leave this machine. A backend that is down takes only its product down: the page
and the other product keep working, and GET /api/backends tells the page which one is up.

Every request that changes something (any method but GET / HEAD: sign-in, sign-out, password, accounts, keys, record
edits, uploads, asset submissions and reviews) and every request made with an API key, reads included, goes to the
audit log (core.AuditLog, --audit-db); system admins read it in the page (成员管理 · 操作记录) or as CSV from
GET /api/audit. Passwords and tokens are never written to it.

Stdlib only, Python >= 3.10, and only this directory is deployed.

Usage:
    python3 gateway.py --db /opt/r2s-gateway/state/accounts.sqlite3 --host 0.0.0.0 --port 10081 \
        --sim 127.0.0.1:18765 --sim-secret /opt/r2s-gateway/sim.secret \
        --data 127.0.0.1:18766 --data-secret /opt/r2s-gateway/data.secret
    python3 gateway.py --db ... --import-accounts platform.sqlite3   # once: accounts and sessions of the old platform
    python3 gateway.py --db ... --add-user NAME --admin               # or --remove-user / --list-users
"""

import argparse
import csv
import getpass
import gzip
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core
import roborsr
from workspaces import Workspaces, WorkspaceError
from member_ssh_access import MemberSSH

LOCAL = {"/", "/api/backends", "/api/audit"}  # besides core.AccountRoutes' endpoints
LABELS = {"sim": "仿真平台", "data": "数据平台"}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding"}
HOP |= {"upgrade", "host", "cookie", "authorization", "server", "date"}
BACKEND_TIMEOUT = 120  # seconds without a byte from a backend; uploads and videos stream, so this is per read
MEMBERS_SECONDS = 300  # the account names are pushed to the simulation backend this often, and on every change
SYSTEM = {"username": "gateway", "name": "网关", "system": True}
AUDIT_JSON_MAX = 64 << 10  # proxied JSON bodies up to this size are kept (redacted, cut) in the audit log
_page = {}  # etag -> gzip bytes of index.html


def backend_of(path, query):
    if path.startswith(("/api/datasets/", "/api/assets/", "/api/qc/")):
        return "data"
    if path == "/api/items" and parse_qs(query).get("kind") == ["dataset"]:
        return "data"
    return "sim"


def moment(text, end=False):
    """An epoch from "YYYY-MM-DD" (local time; with end, the day after) or a number, else None."""
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        return time.mktime(time.strptime(text, "%Y-%m-%d")) + (86400 if end else 0)
    except ValueError:
        return None


def call(backend, method, target, user, body=None, timeout=5, content_type="application/json"):
    """One small signed request to a backend: (status, body bytes)."""
    host, port, secret = backend
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        headers = core.sign_identity(secret, method, target, user)
        if body is not None:
            headers["Content-Type"] = content_type
            if hasattr(body, "fileno"):
                headers["Content-Length"] = str(os.fstat(body.fileno()).st_size)
        conn.request(method, target, body, headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


class Gateway(core.AccountRoutes, BaseHTTPRequestHandler):
    member_ssh = MemberSSH()
    workspaces = None
    store, failures, backends, audit = None, {}, {}, None  # backends: name -> (host, port, secret)
    members_changed = threading.Event()
    protocol_version = "HTTP/1.1"
    timeout = 60

    def send_json(self, obj, status=200, cookie=None, close=False):
        if cookie and self.headers.get("X-Forwarded-Proto") == "https":
            cookie += "; Secure"
        return super().send_json(obj, status, cookie, close)

    def handle_one_request(self):
        self.command = self.user = self.audit_note = self.request_json = self.status_sent = None
        self.started = time.time()
        try:
            super().handle_one_request()
        finally:
            if self.command and self.audit:
                self.record()

    def send_response(self, code, message=None):
        self.status_sent = code
        super().send_response(code, message)

    def record(self):
        """One audit row for this request, if it changed something or came with an API key."""
        headers = getattr(self, "headers", None) or {}
        url, user = urlparse(self.path), self.user or {}
        bearer = headers.get("Authorization", "").startswith("Bearer ")
        if self.command in ("GET", "HEAD") and not bearer:
            return
        note = dict(self.audit_note or {})
        detail = {**note}
        if self.request_json is not None:
            detail["body"] = self.request_json
        elif (kind := headers.get("Content-Type")) and int(headers.get("Content-Length") or 0):
            detail["type"] = kind
        key = user.get("key")
        if bearer and not user:  # a key that is unknown, expired or revoked
            m = core.KEY_TOKEN.fullmatch(headers.get("Authorization", "")[7:].strip())
            key = m[1] if m else "?"
        via = user.get("via") or ("key" if bearer else "login" if url.path == "/api/login" else None)
        try:
            self.audit.add(
                at=self.started,
                username=user.get("username") or note.get("username"),
                name=user.get("name"),
                via=via,
                key=key,
                ip=self.client_address[0],
                method=self.command,
                path=url.path[:500],
                query=unquote(url.query)[:1000],
                status=self.status_sent,
                ms=round((time.time() - self.started) * 1000),
                bytes=int(headers.get("Content-Length") or 0),
                detail=detail or None,
            )
        except Exception as exc:  # the request is answered already; a full disk must not stop the platform
            print(f"audit write failed: {exc}", file=sys.stderr, flush=True)

    def send_audit(self, query):
        if not self.user.get("admin"):
            return self.send_json({"error": "操作记录只有系统管理员能看"}, 403)
        q = {k: v[0] for k, v in parse_qs(query).items()}
        rows = self.audit.query(
            user=q.get("user"),
            via=q.get("via"),
            method=q.get("method"),
            text=q.get("q"),
            since=moment(q.get("since")),
            until=moment(q.get("until"), end=True),
            failed=q.get("failed") == "1",
            before=int(q["before"]) if q.get("before", "").isdigit() else None,
            limit=min(int(q["limit"]), 20000) if q.get("limit", "").isdigit() else 200,
        )
        if q.get("format") != "csv":
            return self.send_json(rows)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(core.AUDIT_COLS)
        for row in rows:
            row["at"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row["at"]))
            writer.writerow([row[c] for c in core.AUDIT_COLS])
        body = ("\ufeff" + out.getvalue()).encode()  # the BOM lets Excel read it as UTF-8
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="audit-{time.strftime("%Y%m%d-%H%M%S")}.csv"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def parse_request(self):
        if not super().parse_request():
            return False
        if tab := re.fullmatch(r"/#([\w-]*)", unquote(urlparse(self.path).path)):  # see server.Handler.parse_request
            self.send_response(302)
            self.send_header("Location", f"/#{tab[1]}")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return False
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self.send_json({"error": "Content-Length 格式错误"}, 400, close=True)
            return False
        limit = 65536 if path in {"/api/login", "/api/register", "/api/password", "/api/users", "/api/keys", "/api/member-ssh"} else 2 * 1024**3
        if length < 0 or length > limit:
            self.send_json({"error": "请求大小超过该接口的限制"}, 413, close=True)
            return False
        public_bench = self.command == "GET" and roborsr.is_public_path(path)
        if not self.authenticate() and path not in ("/", "/api/login", "/api/register") and not public_bench:
            self.send_json({"error": "请先登录"}, 401, close=True)
            return False
        if refusal := self.key_refusal():
            self.send_json({"error": refusal[1]}, refusal[0], close=True)
            return False
        return True

    def accounts_changed(self):
        self.members_changed.set()

    def handle_any(self):
        url = urlparse(self.path)
        if self.member_ssh.route(self):
            return
        if self.account_route():
            return
        if roborsr.route(self):
            return
        if self.workspaces and self.workspaces.route(self):
            return
        if (self.command, url.path) == ("GET", "/"):
            return self.send_page()
        if (self.command, url.path) == ("GET", "/api/backends"):
            return self.send_json(self.health())
        if (self.command, url.path) == ("GET", "/api/audit") and self.audit:
            return self.send_audit(url.query)
        if url.path in LOCAL:
            return self.send_error(405)
        if self.workspaces and self.command not in ("GET", "HEAD") and not self.user.get("admin") and url.path != "/api/scan":
            query = parse_qs(url.query)
            if url.path in {"/api/photo", "/api/mesh", "/api/task-video"} and self.command == "POST":
                try:
                    proposal = self.workspaces.submit_upload(self.user, self.path, self.headers.get("Content-Type", "application/octet-stream"), self.rfile, int(self.headers.get("Content-Length", 0)))
                    self.request_json = {"upload": proposal["patch"]}
                    return self.send_json({"pending_review": True, "submission": proposal}, 202)
                except WorkspaceError as error:
                    return self.send_json({"error": str(error)}, error.status, close=True)
            if url.path == "/api/items" and self.command in ("PUT", "DELETE"):
                try:
                    if int(self.headers.get("Content-Length", 0)) > 131072:
                        raise WorkspaceError("登记字段超过 128 KiB", 413)
                    fields = self.body() if self.command == "PUT" else {}
                    if fields is None:
                        raise WorkspaceError("登记字段需要 JSON 对象")
                    proposal = self.workspaces.submit(self.user, query.get("kind", [""])[0], query.get("id", [""])[0], fields, self.command)
                    return self.send_json({"pending_review": True, "submission": proposal}, 202)
                except WorkspaceError as error:
                    return self.send_json({"error": str(error)}, error.status, close=True)
            if self.command in {"POST", "DELETE"}:
                try:
                    if int(self.headers.get("Content-Length", 0)) > 1024 * 1024:
                        raise WorkspaceError("JSON 操作请求超过 1 MiB", 413)
                    fields = self.body() if self.command == "POST" else {}
                    if fields is None:
                        raise WorkspaceError("操作请求需要 JSON 对象")
                    payload = json.dumps(fields).encode()
                    proposal = self.workspaces.submit_upload(self.user, self.path, "application/json", io.BytesIO(payload), len(payload), fields, self.command)
                    return self.send_json({"pending_review": True, "submission": proposal}, 202)
                except WorkspaceError as error:
                    return self.send_json({"error": str(error)}, error.status, close=True)
            return self.send_json({"error": "正式平台变更需管理员审核，请在工作区提交登记内容"}, 403, close=True)
        self.proxy(backend_of(url.path, url.query))

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = handle_any

    def health(self):
        out = {}
        for name, backend in self.backends.items():
            start = time.time()
            try:
                status, _ = call(backend, "GET", "/api/_health", self.user, timeout=3)
                out[name] = {"ok": status == 200, "ms": round((time.time() - start) * 1000), "status": status}
            except (OSError, http.client.HTTPException) as exc:
                out[name] = {"ok": False, "error": type(exc).__name__}
        return out

    def send_page(self, filename="index.html"):
        path = HERE / filename
        st = path.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        if self.not_modified(etag, "no-cache"):
            return
        body = path.read_bytes()
        gz = self.accepts_gzip()
        if gz:
            if etag not in _page:
                _page.clear()
                _page[etag] = gzip.compress(body, 6)
            body = _page[etag]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Vary", "Accept-Encoding")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def proxy(self, name):
        """Stream the request to the backend and its answer back, both in 1 MB chunks (uploads, video ranges)."""
        backend = self.backends.get(name)
        length = int(self.headers.get("Content-Length") or 0)
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"error": "请求要带 Content-Length"}, 411, close=True)
        if not backend:
            return self.send_json({"error": f"{LABELS[name]}后端没有配置"}, 502, close=bool(length))
        host, port, secret = backend
        conn = http.client.HTTPConnection(host, port, timeout=BACKEND_TIMEOUT)
        try:
            conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", f"{host}:{port}")
            for key, value in self.headers.items():
                if key.lower() not in HOP and not key.lower().startswith("x-r2s-"):
                    conn.putheader(key, value)
            for key, value in core.sign_identity(secret, self.command, self.path, self.user).items():
                conn.putheader(key, value)
            conn.endheaders()
        except OSError:
            conn.close()
            return self.send_json({"error": f"{LABELS[name]}后端暂时连不上"}, 502, close=bool(length))
        left = length
        keep = [] if length <= AUDIT_JSON_MAX else None  # scripts often send JSON without saying so
        while left:
            try:
                chunk = self.rfile.read(min(left, 1 << 20))
            except OSError:
                chunk = b""
            if not chunk:  # the browser's upload ended early: nothing more to say to either side
                conn.close()
                self.close_connection = True
                return
            if keep is not None:
                keep.append(chunk)
            try:
                conn.send(chunk)
            except OSError:  # a backend that refuses early stops reading; its answer below still says why
                self.close_connection = True  # the rest of the upload is still unread on this connection
                break
            left -= len(chunk)
        if keep:
            try:
                self.request_json = json.loads(b"".join(keep))
            except ValueError:
                pass
        try:
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException):
            conn.close()
            return self.send_json({"error": f"{LABELS[name]}后端没有回应"}, 502, close=True)
        try:
            self.send_response(resp.status)
            sized = resp.getheader("Content-Length") is not None
            for key, value in resp.getheaders():
                if key.lower() not in HOP:
                    self.send_header(key, value)
            body = b""
            if not sized and resp.status not in (204, 304) and self.command != "HEAD":
                body = resp.read()  # a backend answer without a length: buffered, so this connection stays usable
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
            while chunk := resp.read(1 << 20):
                self.wfile.write(chunk)
        except (OSError, http.client.HTTPException):
            # the browser left (e.g. seeking in a video), or the backend went away mid-answer: either way the length
            # announced can no longer be met on this connection
            self.close_connection = True
        finally:
            conn.close()


def push_members(store, backends):
    """Keep the simulation backend's account names current (it writes them into registration files)."""
    if "sim" not in backends:
        return
    while True:
        members = [{"username": u["username"], "name": u["name"]} for u in store.users()]
        body = json.dumps({"members": members}, ensure_ascii=False).encode()
        try:
            call(backends["sim"], "PUT", "/api/_members", SYSTEM, body)
        except (OSError, http.client.HTTPException):
            pass  # the backend is down: the next push, at the latest MEMBERS_SECONDS later
        Gateway.members_changed.wait(MEMBERS_SECONDS)
        Gateway.members_changed.clear()


def prune_audit(audit):
    while True:
        try:
            if removed := audit.prune():
                print(f"audit: pruned {removed} row(s) older than {audit.keep_days} days", flush=True)
        except Exception as exc:
            print(f"audit prune failed: {exc}", file=sys.stderr, flush=True)
        time.sleep(86400)


def import_accounts(store, old_db):
    """Accounts and live sessions of a platform database (server.py --db): users keep their passwords and stay signed
    in, as the public address stays the same."""
    old = sqlite3.connect(old_db)
    users = old.execute(f"SELECT {store.USER_COLS}, pw FROM users").fetchall()
    sessions = old.execute("SELECT token, username, expires FROM sessions WHERE expires > ?", (time.time(),)).fetchall()
    with store.lock, store.db:
        store.db.executemany(
            "INSERT OR REPLACE INTO users (username, name, admin, guest, sim_admin, ds_admin, pw) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            users,
        )
        store.db.executemany("INSERT OR REPLACE INTO sessions VALUES (?, ?, ?)", sessions)
    return len(users), len(sessions)


def address(text):
    host, _, port = text.rpartition(":")
    return host or "127.0.0.1", int(port)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to serve the public")
    parser.add_argument("--port", type=int, default=10081)
    parser.add_argument("--db", type=Path, required=True, help="accounts, sessions and API keys")
    parser.add_argument("--workspace-base", type=Path, help="enable isolated member workspaces and reviewed platform writes")
    parser.add_argument("--audit-db", type=Path, help="the audit log (default: audit.sqlite3 next to --db)")
    parser.add_argument("--audit-keep-days", type=int, default=365, help="audit rows older than this are pruned")
    for name in LABELS:
        parser.add_argument(f"--{name}", type=address, metavar="HOST:PORT", help=f"the {name} backend")
        parser.add_argument(
            f"--{name}-secret", type=Path, metavar="FILE", help=f"secret shared with the {name} backend"
        )
    parser.add_argument("--import-accounts", type=Path, metavar="PLATFORM_DB", help="copy its accounts, then exit")
    parser.add_argument("--add-user", metavar="USERNAME", help="create the account or reset its password, then exit")
    parser.add_argument("--name", help="with --add-user: display name")
    parser.add_argument("--admin", action="store_true", help="with --add-user: system admin")
    parser.add_argument("--remove-user", metavar="USERNAME", help="delete the account, then exit")
    parser.add_argument("--list-users", action="store_true", help="list the accounts, then exit")
    args = parser.parse_args()
    store = core.Store(args.db)
    if args.import_accounts:
        users, sessions = import_accounts(store, args.import_accounts)
        return print(f"imported {users} account(s), {sessions} session(s)")
    if args.list_users:
        return print(
            "\n".join(f"{u['username']}\t{u['name']}" + ("\tadmin" if u["admin"] else "") for u in store.users())
        )
    if args.remove_user:
        return print("removed" if store.remove_user(args.remove_user) else f"no account {args.remove_user}")
    if args.add_user:
        if not core.USERNAME.fullmatch(args.add_user):
            parser.error("username: 1-32 letters, digits, '_', '.', '-'")
        password = getpass.getpass("密码：") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
        if len(password) < 8:
            parser.error("密码至少 8 位")
        if not store.add_user(args.add_user, password, args.name, args.admin):
            store.edit_user(args.add_user, args.name, password, args.admin or None)
        return print(f"account {args.add_user} ready")
    for name in LABELS:
        where, secret = getattr(args, name), getattr(args, f"{name}_secret")
        if where and not secret:
            parser.error(f"--{name} needs --{name}-secret")
        if where:
            Gateway.backends[name] = (*where, secret.read_bytes().strip())
    Gateway.store = store
    workspace_base = args.workspace_base or os.environ.get("BANZHI_WORKSPACE_BASE")
    if workspace_base:
        def workspace_call(method, target, user, body, content_type="application/json"):
            parsed = urlparse(target)
            backend = Gateway.backends[backend_of(parsed.path, parsed.query)]
            return call(backend, method, target, user, body, timeout=120, content_type=content_type)
        Gateway.workspaces = Workspaces(workspace_base, store, workspace_call)
    Gateway.audit = core.AuditLog(args.audit_db or args.db.with_name("audit.sqlite3"), args.audit_keep_days)
    threading.Thread(target=push_members, args=(store, Gateway.backends), daemon=True).start()
    threading.Thread(target=prune_audit, args=(Gateway.audit,), daemon=True).start()
    print(f"gateway on http://{args.host}:{args.port} -> {sorted(Gateway.backends)}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Gateway).serve_forever()


if __name__ == "__main__":
    main()
