"""Public entry of BanzhiFlywheel, on the public server (Aliyun): the page, sign-in, accounts and API keys, and a
reverse proxy to the two backends, each on 127.0.0.1 through its own reverse tunnel (SPLIT.md):
    sim   server.py --gateway-secret, on 5090-2: scenes, objects, tasks, episodes, evaluations, files, GPUs
    data  data_service.py, on dsw-1: the datasets product (datasets.py), read where the OSS mount is
Each proxied request carries the asking account signed with that backend's own secret (core.sign_identity); the
browser's cookie and API key never leave this machine. A backend that is down takes only its product down: the page
and the other product keep working, and GET /api/backends tells the page which one is up.

Stdlib only, Python >= 3.10, and only this directory is deployed.

Usage:
    python3 gateway.py --db /opt/r2s-gateway/state/accounts.sqlite3 --host 0.0.0.0 --port 10081 \
        --sim 127.0.0.1:18765 --sim-secret /opt/r2s-gateway/sim.secret \
        --data 127.0.0.1:18766 --data-secret /opt/r2s-gateway/data.secret
    python3 gateway.py --db ... --import-accounts platform.sqlite3   # once: accounts and sessions of the old platform
    python3 gateway.py --db ... --add-user NAME --admin               # or --remove-user / --list-users
"""

import argparse
import getpass
import gzip
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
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

LOCAL = {"/", "/api/backends"}  # besides core.AccountRoutes' endpoints
LABELS = {"sim": "仿真平台", "data": "数据平台"}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding"}
HOP |= {"upgrade", "host", "cookie", "authorization", "server", "date"}
BACKEND_TIMEOUT = 120  # seconds without a byte from a backend; uploads and videos stream, so this is per read
MEMBERS_SECONDS = 300  # the account names are pushed to the simulation backend this often, and on every change
SYSTEM = {"username": "gateway", "name": "网关", "system": True}
_page = {}  # etag -> gzip bytes of index.html


def backend_of(path, query):
    if path.startswith("/api/datasets/") or (path == "/api/items" and parse_qs(query).get("kind") == ["dataset"]):
        return "data"
    return "sim"


def call(backend, method, target, user, body=None, timeout=5):
    """One small signed request to a backend: (status, body bytes)."""
    host, port, secret = backend
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        headers = core.sign_identity(secret, method, target, user)
        if body is not None:
            headers["Content-Type"] = "application/json"
        conn.request(method, target, body, headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


class Gateway(core.AccountRoutes, BaseHTTPRequestHandler):
    store, failures, backends = None, {}, {}  # backends: name -> (host, port, secret)
    members_changed = threading.Event()
    protocol_version = "HTTP/1.1"
    timeout = 60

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
        if not self.authenticate() and path not in ("/", "/api/login"):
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
        if self.account_route():
            return
        if (self.command, url.path) == ("GET", "/"):
            return self.send_page()
        if (self.command, url.path) == ("GET", "/api/backends"):
            return self.send_json(self.health())
        if url.path in LOCAL:
            return self.send_error(405)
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

    def send_page(self):
        path = HERE / "index.html"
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
        while left:
            try:
                chunk = self.rfile.read(min(left, 1 << 20))
            except OSError:
                chunk = b""
            if not chunk:  # the browser's upload ended early: nothing more to say to either side
                conn.close()
                self.close_connection = True
                return
            try:
                conn.send(chunk)
            except OSError:  # a backend that refuses early stops reading; its answer below still says why
                self.close_connection = True  # the rest of the upload is still unread on this connection
                break
            left -= len(chunk)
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
    threading.Thread(target=push_members, args=(store, Gateway.backends), daemon=True).start()
    print(f"gateway on http://{args.host}:{args.port} -> {sorted(Gateway.backends)}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Gateway).serve_forever()


if __name__ == "__main__":
    main()
