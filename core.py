"""Records, accounts, sessions and API keys of the platform, and the identity a gateway signs for its backends.

Stdlib only and free of repo imports: the gateway (gateway.py, on the public server) and the dataset service
(data_service.py, on the machine with the OSS mount) run from this directory alone.

Who is asking, three ways:
    session   cookie r2s_session from /api/login (the page)
    API key   "Authorization: Bearer r2s_<id>_<secret>", made by each account in the page; acts with that account's
              current rights, narrowed: a read key only reads, a write key also creates and changes, no key deletes or
              manages accounts and keys, and a key changes an existing record only if it is the account's own (see
              may_change) or the account is admin of that product
    gateway   behind gateway.py a backend trusts nothing but X-R2S-Identity, signed per request with a secret it
              shares with the gateway (sign_identity / verify_identity)
"""

import base64
import gzip
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import parse_qs, urlparse

USERNAME = re.compile(r"[\w.-]{1,32}")
PINYIN = re.compile(r"^[a-z]{2,32}$")  # self-registration: lowercase full pinyin as the login name
CHINESE_NAME = re.compile(r"^[\u4e00-\u9fff·]{2,32}$")
PBKDF2_ROUNDS = 200_000
COOKIE, SESSION_DAYS = "r2s_session", 14
LOCK_AFTER, LOCK_SECONDS, FAIL_DELAY = 5, 300, 0.5  # failed logins per username before a lockout
KEY_TOKEN = re.compile(r"r2s_([0-9a-f]{12})_([\w-]{40,})")
KEY_SCOPES = ("read", "write")
KEY_DAYS, KEY_MAX_DAYS, KEYS_PER_USER = 90, 365, 20
KEY_PATHS = {"/api/login", "/api/logout", "/api/password", "/api/users", "/api/keys", "/api/audit"}  # never a key
IDENTITY, IDENTITY_TIME, IDENTITY_SIG = "X-R2S-Identity", "X-R2S-Time", "X-R2S-Signature"
CLOCK_SKEW = 300  # seconds a signed identity stays valid


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    _, rounds, salt, digest = stored.split("$")
    got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
    return hmac.compare_digest(got.hex(), digest)


DUMMY_HASH = hash_password(secrets.token_hex())  # unknown users cost the same time as wrong passwords


def token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()  # the database only holds hashes of session tokens and keys


def owns(user, doc):
    """The record is the account's: it created it, or is named on it as submitter, owner or assignee."""
    names = {doc.get("_creator"), doc.get("submitter"), doc.get("owner"), doc.get("assignee")}
    return user["username"] in names


def may_change(user, kind, doc):
    """Whether `user` may change the existing record `doc` of this kind. The page's rules stand for everyone; a request
    made with an API key is narrowed further to the account's own records, unless the account is admin of the
    product the record belongs to."""
    if user.get("via") != "key" or not doc:
        return True
    return user["ds_admin" if kind == "dataset" else "sim_admin"] or owns(user, doc)


def key_refusal(user, method, path):
    """(status, why) when this request goes beyond what an API key may do, else None."""
    if not user or user.get("via") != "key":
        return None
    if path in KEY_PATHS:
        return 403, "API key 不能登录、改密码或管理账号和 key，请在网页上操作"
    if method == "DELETE":
        return 403, "API key 不能删除，请在网页上操作"
    if method not in ("GET", "HEAD") and user.get("scope") != "write":
        return 403, "这个 API key 只读"
    return None


def sign_identity(secret, method, target, user, now=None):
    """Headers carrying `user` to a backend for this one request (method + path with query)."""
    ident = base64.urlsafe_b64encode(json.dumps(user, ensure_ascii=False, sort_keys=True).encode()).decode()
    stamp = str(int(now if now is not None else time.time()))
    mac = hmac.new(secret, f"{stamp}\n{method}\n{target}\n{ident}".encode(), hashlib.sha256).hexdigest()
    return {IDENTITY: ident, IDENTITY_TIME: stamp, IDENTITY_SIG: mac}


def verify_identity(secret, headers, method, target, now=None):
    """The user a gateway signed for this request, or None."""
    ident, stamp, sig = (headers.get(h) or "" for h in (IDENTITY, IDENTITY_TIME, IDENTITY_SIG))
    if not (ident and stamp.isdigit() and sig):
        return None
    if abs((now if now is not None else time.time()) - int(stamp)) > CLOCK_SKEW:
        return None
    mac = hmac.new(secret, f"{stamp}\n{method}\n{target}\n{ident}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, sig):
        return None
    try:
        user = json.loads(base64.urlsafe_b64decode(ident))
    except ValueError:
        return None
    return user if isinstance(user, dict) and USERNAME.fullmatch(str(user.get("username", ""))) else None


class Store:
    """JSON documents keyed by (kind, id), and the accounts. Scans own doc["auto"]; every other key is user input."""

    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS items (kind TEXT, id TEXT, doc TEXT, PRIMARY KEY (kind, id))")
        self.db.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, name TEXT, pw TEXT)")
        cols = [col[1] for col in self.db.execute("PRAGMA table_info(users)")]
        if "admin" not in cols:
            self.db.execute("ALTER TABLE users ADD COLUMN admin INTEGER NOT NULL DEFAULT 0")
        # guest: read-only on the simulation platform; sim_admin / ds_admin: admin of one product only. `admin` is the
        # system admin: manages accounts and is admin of both products
        for col in ("guest", "sim_admin", "ds_admin"):
            if col not in cols:
                self.db.execute(f"ALTER TABLE users ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
        if "approved" not in cols:
            self.db.execute("ALTER TABLE users ADD COLUMN approved INTEGER NOT NULL DEFAULT 1")
        self.db.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, username TEXT, expires REAL)")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS api_keys (id TEXT PRIMARY KEY, username TEXT, name TEXT, scope TEXT, "
            "hash TEXT, created REAL, expires REAL, last_used REAL)"
        )
        # behind a gateway: the accounts' display names, pushed by the gateway; the users table stays as it was
        self.db.execute("CREATE TABLE IF NOT EXISTS members (username TEXT PRIMARY KEY, name TEXT)")
        self.db.commit()
        self.lock = threading.Lock()

    USER_COLS = "username, name, admin, guest, sim_admin, ds_admin, approved"

    @staticmethod
    def _user(row):
        """Effective rights of a users row: a system admin is admin everywhere and never a guest."""
        username, name, admin, guest, sim_admin, ds_admin, approved = row
        admin = bool(admin)
        return {
            "username": username,
            "name": name or username,
            "admin": admin,
            "guest": not admin and bool(guest),
            "sim_admin": admin or bool(sim_admin),
            "ds_admin": admin or bool(ds_admin),
            "approved": bool(approved),
        }

    def add_user(
        self,
        username,
        password,
        name=None,
        admin=False,
        guest=False,
        sim_admin=False,
        ds_admin=False,
        approved=True,
    ):
        """Create the account; False if the username is taken."""
        with self.lock, self.db:
            flags = (int(admin), int(guest and not (admin or sim_admin)), int(sim_admin), int(ds_admin), int(approved))
            row = (username, name or username, hash_password(password), *flags)
            sql = (
                "INSERT OR IGNORE INTO users (username, name, pw, admin, guest, sim_admin, ds_admin, approved) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            )
            return self.db.execute(sql, row).rowcount == 1

    def edit_user(
        self,
        username,
        name=None,
        password=None,
        admin=None,
        guest=None,
        sim_admin=None,
        ds_admin=None,
        approved=None,
    ):
        """Change the given fields; a new password ends the account's sessions. False if there is no such account."""
        if admin or sim_admin:
            guest = False
        flags = [None if v is None else int(v) for v in (admin, guest, sim_admin, ds_admin, approved)]
        with self.lock, self.db:
            found = self.db.execute(
                "UPDATE users SET name = COALESCE(?, name), pw = COALESCE(?, pw), admin = COALESCE(?, admin), "
                "guest = COALESCE(?, guest), sim_admin = COALESCE(?, sim_admin), ds_admin = COALESCE(?, ds_admin), "
                "approved = COALESCE(?, approved) WHERE username = ?",
                (name, hash_password(password) if password else None, *flags, username),
            ).rowcount
            if password:
                self.db.execute("DELETE FROM sessions WHERE username = ?", (username,))
        return found == 1

    def remove_user(self, username):
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE username = ?", (username,))
            self.db.execute("DELETE FROM api_keys WHERE username = ?", (username,))
            return self.db.execute("DELETE FROM users WHERE username = ?", (username,)).rowcount

    def users(self):
        with self.lock:
            rows = self.db.execute(f"SELECT {self.USER_COLS} FROM users ORDER BY username").fetchall()
        return [self._user(row) for row in rows]

    def names(self):
        """{username: display name} of every account, for registration files; a gateway's push wins."""
        with self.lock:
            rows = self.db.execute("SELECT username, name FROM users").fetchall()
            rows += self.db.execute("SELECT username, name FROM members").fetchall()
        return {username: name or username for username, name in rows}

    def set_members(self, members):
        """Replace the display names pushed by a gateway: [{username, name}, ...]."""
        rows = [(str(m["username"]), str(m.get("name") or m["username"])[:32]) for m in members]
        with self.lock, self.db:
            self.db.execute("DELETE FROM members")
            self.db.executemany("INSERT OR REPLACE INTO members VALUES (?, ?)", rows)

    def check(self, username, password):
        """Rights if the password is right and approved; {pending: True} if awaiting review; else None."""
        with self.lock:
            row = self.db.execute(f"SELECT {self.USER_COLS}, pw FROM users WHERE username = ?", (username,)).fetchone()
        right = verify_password(password, row[-1] if row else DUMMY_HASH)
        if not (row and right):
            return None
        user_row = row[:-1]
        if not user_row[-1]:
            return {"pending": True}
        return self._user(user_row)

    def open_session(self, username):
        token, now = secrets.token_urlsafe(32), time.time()
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE expires < ?", (now,))
            expires = now + SESSION_DAYS * 86400
            self.db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_key(token), username, expires))
        return token

    def _user_cols(self):
        return ", ".join(f"u.{c.strip()}" for c in self.USER_COLS.split(","))

    def session_user(self, token):
        if not token:
            return None
        with self.lock:
            row = self.db.execute(
                f"SELECT {self._user_cols()} FROM sessions s JOIN users u USING (username) "
                "WHERE s.token = ? AND s.expires > ? AND u.approved = 1",
                (token_key(token), time.time()),
            ).fetchone()
        return {**self._user(row), "via": "session"} if row else None

    def end_session(self, token):
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE token = ?", (token_key(token or ""),))

    def close_sessions(self, username, keep=None):
        """End the given account's sessions, all but `keep` (a token) if given."""
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE username = ? AND token != ?", (username, token_key(keep or "")))

    def change_password(self, username, password, keep):
        with self.lock, self.db:
            self.db.execute("UPDATE users SET pw = ? WHERE username = ?", (hash_password(password), username))
        self.close_sessions(username, keep)

    KEY_COLS = "id, username, name, scope, created, expires, last_used"

    @staticmethod
    def _key(row):
        id_, username, name, scope, created, expires, last_used = row
        return {
            "id": id_,
            "username": username,
            "name": name,
            "scope": scope,
            "created": created,
            "expires": expires,
            "last_used": last_used,
            "prefix": f"r2s_{id_}_",
        }

    def create_key(self, username, name, scope, days=KEY_DAYS):
        """A new API key of the account: (token, key record). The token is shown once; only its hash is stored."""
        id_, secret, now = secrets.token_hex(6), secrets.token_urlsafe(32), time.time()
        row = (id_, username, name, scope, token_key(secret), now, now + days * 86400, None)
        with self.lock, self.db:
            self.db.execute("INSERT INTO api_keys VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
        return f"r2s_{id_}_{secret}", self._key((id_, username, name, scope, now, row[6], None))

    def keys(self, username=None):
        """API keys of one account, or of everyone; never their hashes."""
        where, args = ("WHERE username = ?", (username,)) if username else ("", ())
        with self.lock:
            rows = self.db.execute(f"SELECT {self.KEY_COLS} FROM api_keys {where} ORDER BY created", args).fetchall()
        return [self._key(row) for row in rows]

    def revoke_key(self, id_, username=None):
        """Delete the key (only if it is `username`'s, when given); False if there is none."""
        sql, args = "DELETE FROM api_keys WHERE id = ?", [id_]
        if username:
            sql, args = sql + " AND username = ?", [id_, username]
        with self.lock, self.db:
            return self.db.execute(sql, args).rowcount == 1

    def key_user(self, token):
        """The rights of the key's account, narrowed to the key ("via": "key"), or None if unknown or expired."""
        m = KEY_TOKEN.fullmatch(token or "")
        if not m:
            return None
        now = time.time()
        with self.lock:
            row = self.db.execute(
                f"SELECT {self._user_cols()}, k.scope, k.hash, k.last_used FROM api_keys k "
                "JOIN users u USING (username) WHERE k.id = ? AND k.expires > ? AND u.approved = 1",
                (m[1], now),
            ).fetchone()
        if not row or not hmac.compare_digest(row[-2], token_key(m[2])):
            return None
        if not row[-1] or now - row[-1] > 60:  # last use, to the minute: no write per request
            with self.lock, self.db:
                self.db.execute("UPDATE api_keys SET last_used = ? WHERE id = ?", (now, m[1]))
        return {**self._user(row[:-3]), "via": "key", "key": m[1], "scope": row[-3]}

    def _get(self, kind, id_):
        row = self.db.execute("SELECT doc FROM items WHERE kind = ? AND id = ?", (kind, id_)).fetchone()
        return json.loads(row[0]) if row else None

    def _put(self, kind, doc):
        self.db.execute("INSERT OR REPLACE INTO items VALUES (?, ?, ?)", (kind, doc["id"], json.dumps(doc)))

    def get(self, kind, id_):
        with self.lock:
            return self._get(kind, id_)

    def list(self, kind):
        with self.lock:
            rows = self.db.execute("SELECT doc FROM items WHERE kind = ?", (kind,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def update(self, kind, id_, fields, by, replace=False, creator=None):
        """Merge `fields` into the doc; with replace, they become its whole user input. `creator` (a username) is kept
        as "_creator" on a doc that did not exist before."""
        with self.lock, self.db:
            old = self._get(kind, id_)
            doc = (not replace and old) or {"id": id_, "auto": {}}
            doc.update({k: v for k, v in fields.items() if k not in ("id", "auto", "_by", "_at", "_creator")})
            made_by = (old or {}).get("_creator") or (creator if old is None else None)
            if made_by:
                doc["_creator"] = made_by
            doc["_by"] = by
            doc["_at"] = time.time()
            self._put(kind, doc)
        return doc

    def set_auto(self, kind, id_, key, value):
        """Refresh one scanned field of a doc, for a file the server itself just rewrote."""
        with self.lock, self.db:
            doc = self._get(kind, id_) or {"id": id_, "auto": {}}
            doc.setdefault("auto", {})[key] = value
            self._put(kind, doc)
        return doc

    def delete(self, kind, id_):
        with self.lock, self.db:
            self.db.execute("DELETE FROM items WHERE kind = ? AND id = ?", (kind, id_))

    def sync(self, kind, found):
        """Set "auto" of the scanned docs. Docs no longer found are dropped, or flagged missing if they hold input."""
        with self.lock, self.db:
            for (doc,) in self.db.execute("SELECT doc FROM items WHERE kind = ?", (kind,)).fetchall():
                doc = json.loads(doc)
                if doc["id"] in found:
                    continue
                if set(doc) <= {"id", "auto"}:
                    self.db.execute("DELETE FROM items WHERE kind = ? AND id = ?", (kind, doc["id"]))
                else:
                    doc["auto"]["missing"] = True
                    self._put(kind, doc)
            for id_, auto in found.items():
                doc = self._get(kind, id_) or {"id": id_}
                doc["auto"] = auto
                self._put(kind, doc)


SECRET_FIELD = re.compile(r"pass|^pw$|^old$|^new$|secret|token", re.I)  # values the audit log never keeps
AUDIT_BODY = 8 << 10  # characters of a JSON request body kept per entry
AUDIT_COLS = ("id", "at", "username", "name", "via", "key", "ip", "method", "path", "query", "status", "ms", "bytes")
AUDIT_COLS += ("detail",)


def redact(value):
    if isinstance(value, dict):
        return {k: "***" if SECRET_FIELD.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


class AuditLog:
    """Who did what on the platform: one row per request worth keeping (gateway.py decides which), in its own SQLite
    file next to the accounts. Only grows; rows older than `keep_days` are pruned."""

    def __init__(self, path, keep_days=365):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, at REAL, username TEXT, name TEXT, via TEXT, "
            "key TEXT, ip TEXT, method TEXT, path TEXT, query TEXT, status INTEGER, ms INTEGER, bytes INTEGER, "
            "detail TEXT)"
        )
        self.db.execute("CREATE INDEX IF NOT EXISTS audit_at ON audit (at)")
        self.db.execute("CREATE INDEX IF NOT EXISTS audit_user ON audit (username, at)")
        self.db.commit()
        self.lock, self.keep_days = threading.Lock(), keep_days

    def add(self, **row):
        detail = row.get("detail")
        if detail is not None and not isinstance(detail, str):
            detail = json.dumps(redact(detail), ensure_ascii=False)[:AUDIT_BODY]
        values = [row.get(col) for col in AUDIT_COLS[1:-1]] + [detail]
        with self.lock, self.db:
            self.db.execute(f"INSERT INTO audit ({', '.join(AUDIT_COLS[1:])}) VALUES ({', '.join('?' * 13)})", values)

    def prune(self, now=None):
        cut = (now or time.time()) - self.keep_days * 86400
        with self.lock, self.db:
            return self.db.execute("DELETE FROM audit WHERE at < ?", (cut,)).rowcount

    def query(
        self, user=None, via=None, method=None, text=None, since=None, until=None, failed=False, before=None, limit=200
    ):
        """Newest first. `text` matches the path, query or detail; `before` is an id, for the next page."""
        where, args = [], []
        for col, value in (("username", user), ("via", via), ("method", method)):
            if value:
                where.append(f"{col} = ?")
                args.append(value)
        if text:
            where.append("(path LIKE ? OR query LIKE ? OR detail LIKE ?)")
            args += [f"%{text}%"] * 3
        if since:
            where.append("at >= ?")
            args.append(since)
        if until:
            where.append("at < ?")
            args.append(until)
        if failed:
            where.append("status >= 400")
        if before:
            where.append("id < ?")
            args.append(before)
        sql = f"SELECT {', '.join(AUDIT_COLS)} FROM audit"
        sql += (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
        with self.lock:
            rows = self.db.execute(sql, [*args, limit]).fetchall()
        return [dict(zip(AUDIT_COLS, row)) for row in rows]


class Replies:
    """JSON answers for a BaseHTTPRequestHandler: gzip for the slow public link, ETag so unchanged lists come back as
    a 304."""

    def accepts_gzip(self):
        return "gzip" in self.headers.get("Accept-Encoding", "")

    def not_modified(self, etag, cache):
        if etag not in [tag.strip() for tag in self.headers.get("If-None-Match", "").split(",")]:
            return False
        self.send_response(304)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache)
        self.end_headers()
        return True

    def send_json(self, obj, status=200, cookie=None, close=False):
        body = json.dumps(obj, ensure_ascii=False).encode()
        cacheable = self.command == "GET" and status == 200 and not cookie
        etag = f'W/"{hashlib.sha1(body).hexdigest()[:20]}"' if cacheable else None
        if etag and self.not_modified(etag, "private, no-cache"):
            return
        gz = len(body) > 1024 and self.accepts_gzip()
        if gz:
            body = gzip.compress(body, 6)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Vary", "Accept-Encoding")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Cache-Control", "private, no-cache" if etag else "no-store")
        if cookie:  # no Secure flag: the platform is served over plain HTTP
            self.send_header("Set-Cookie", f"{cookie}; Path=/; HttpOnly; SameSite=Lax")
        if close:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def body(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            return None
        self.request_json = data  # for the audit log
        return data if isinstance(data, dict) else None


class AccountRoutes(Replies):
    """Sign-in, accounts and API keys, for the handler that holds the accounts (server.py alone, or gateway.py).
    Needs class attributes `store` (a Store) and `failures` ({username: [failed login times]})."""

    def cookie(self):
        try:
            jar = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        return jar[COOKIE].value if COOKIE in jar else None

    def authenticate(self):
        """self.user from an API key (Authorization: Bearer) or else the session cookie; None if neither is valid."""
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            self.user = self.store.key_user(auth[7:].strip())
        else:
            self.user = self.store.session_user(self.cookie())
        return self.user

    def key_refusal(self):
        return key_refusal(self.user, self.command, urlparse(self.path).path)

    def account_route(self):
        """Answer the account endpoints; False if the request is for something else."""
        path, method = urlparse(self.path).path, self.command
        if (method, path) == ("POST", "/api/login"):
            self.login()
        elif (method, path) == ("POST", "/api/register"):
            self.register()
        elif (method, path) == ("POST", "/api/logout"):
            self.store.end_session(self.cookie())
            self.send_json({"ok": True}, cookie=f"{COOKIE}=; Max-Age=0")
        elif (method, path) == ("POST", "/api/password"):
            self.password()
        elif (method, path) == ("GET", "/api/me"):
            self.send_json(self.user)
        elif (method, path) == ("GET", "/api/members"):  # everyone signed in: who can be picked as an owner
            self.send_json([{"username": u["username"], "name": u["name"]} for u in self.store.users()])
        elif path == "/api/users" and method in ("GET", "POST", "PUT", "DELETE"):
            self.accounts(method)
        elif path == "/api/keys" and method in ("GET", "POST", "DELETE"):
            self.api_keys(method)
        else:
            return False
        return True

    def login(self):
        data, now = self.body() or {}, time.time()
        username, password = str(data.get("username", "")).strip(), str(data.get("password", ""))
        self.audit_note = {"username": username[:64]}
        if len(self.failures) > 10_000:
            self.failures.clear()  # ponytail: in-memory lockout, forgets on restart; enough for a team tool
        recent = [t for t in self.failures.get(username, []) if now - t < LOCK_SECONDS]
        if len(recent) >= LOCK_AFTER:
            return self.send_json({"error": f"连续输错 {LOCK_AFTER} 次，请 {LOCK_SECONDS // 60} 分钟后再试"}, 429)
        user = self.store.check(username, password) if USERNAME.fullmatch(username) else None
        if not user:
            self.failures[username] = [*recent, now]
            time.sleep(FAIL_DELAY)
            return self.send_json({"error": "用户名或密码错误"}, 401)
        if user.get("pending"):
            return self.send_json({"error": "账号正在等待管理员审核，通过后再登录"}, 403)
        self.failures.pop(username, None)
        token = self.store.open_session(username)
        self.send_json(user, cookie=f"{COOKIE}={token}; Max-Age={SESSION_DAYS * 86400}")

    def register(self):
        data = self.body() or {}

        def fail(message, status=400):
            self.send_json({"error": message}, status)

        username = str(data.get("username", "")).strip().lower()
        name = str(data.get("name", "")).strip()
        password = str(data.get("password", ""))
        if not PINYIN.fullmatch(username):
            return fail("用户名为姓名的小写全拼，2–32 位英文字母")
        if not CHINESE_NAME.fullmatch(name):
            return fail("请输入 2–32 个汉字的中文全名")
        if len(password) < 8:
            return fail("密码至少 8 位")
        if not self.store.add_user(username, password, name, approved=False):
            return fail(f"用户名 {username} 已被注册", 409)
        self.send_json({"ok": True, "message": "注册已提交，请等待管理员审核后再登录"})

    def password(self):
        data = self.body() or {}
        old, new = str(data.get("old", "")), str(data.get("new", ""))
        if not self.store.check(self.user["username"], old):
            return self.send_json({"error": "当前密码不对"}, 400)
        if len(new) < 8:
            return self.send_json({"error": "新密码至少 8 位"}, 400)
        self.store.change_password(self.user["username"], new, keep=self.cookie())
        self.send_json({"ok": True})

    def accounts_changed(self):
        """Hook: called after an account is created, edited or removed."""

    def accounts(self, method):
        """System admins only: GET lists, POST creates, PUT ?username= edits, DELETE ?username= removes; replies the
        list. Rights: admin (system admin), sim (admin | member | guest), datasets (admin | viewer)."""

        def fail(message, status=400):
            self.send_json({"error": message}, status)

        if not self.user["admin"]:
            return fail("需要系统管理员权限", 403)
        if method == "GET":
            return self.send_json(self.store.users())
        data = self.body() if method != "DELETE" else {}
        if data is None:
            return fail("请求格式不对")
        target = parse_qs(urlparse(self.path).query).get("username", [""])[0]
        username = str(data.get("username", "")).strip() if method == "POST" else target
        name = str(data.get("name") or "").strip()[:32] or None
        password = str(data.get("password") or "") or None
        if method == "POST" and "password" not in data:
            password = "12345678"
        admin = None if data.get("admin") is None else bool(data["admin"])
        approved = None if data.get("approved") is None else bool(data["approved"])
        guest = sim_admin = ds_admin = None
        if (sim := data.get("sim")) is not None:
            if sim not in ("admin", "member", "guest"):
                return fail("仿真平台角色只能是管理员、成员或访客")
            sim_admin, guest = sim == "admin", sim == "guest"
        if (datasets := data.get("datasets")) is not None:
            if datasets not in ("admin", "viewer"):
                return fail("数据平台角色只能是管理员或查看")
            ds_admin = datasets == "admin"
        if (password and len(password) < 8) or (method == "POST" and not password):
            return fail("密码至少 8 位")
        if method == "POST":
            if not USERNAME.fullmatch(username):
                return fail("用户名为 1–32 位字母、数字或 _ . -")
            if not self.store.add_user(
                username, password, name, bool(admin), bool(guest), bool(sim_admin), bool(ds_admin), approved=True
            ):
                return fail(f"用户名 {username} 已存在", 409)
        elif username == self.user["username"] and (method == "DELETE" or admin is False or approved is False):
            return fail("不能删除、停用自己，也不能取消自己的系统管理员权限")
        elif method == "PUT":
            if not self.store.edit_user(username, name, password, admin, guest, sim_admin, ds_admin, approved):
                return fail(f"没有账号 {username}", 404)
        elif not self.store.remove_user(username):
            return fail(f"没有账号 {username}", 404)
        self.accounts_changed()
        self.send_json(self.store.users())

    def api_keys(self, method):
        """The account's own API keys: GET lists (?all=1: everyone's, system admins), POST {name, scope, days} makes
        one and replies its token once, DELETE ?id= revokes (system admins: anyone's)."""
        query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        me, admin = self.user["username"], self.user["admin"]
        if method == "GET":
            return self.send_json(self.store.keys(None if admin and query.get("all") == "1" else me))
        if method == "DELETE":
            if not self.store.revoke_key(query.get("id", ""), None if admin else me):
                return self.send_json({"error": "没有这个 key"}, 404)
            return self.send_json({"ok": True})
        data = self.body()
        if data is None:
            return self.send_json({"error": "请求格式不对"}, 400)
        name, scope, days = str(data.get("name") or "").strip()[:40], data.get("scope"), data.get("days", KEY_DAYS)
        if not name:
            return self.send_json({"error": "给 key 起个名字，写明用在哪里"}, 400)
        if scope not in KEY_SCOPES:
            return self.send_json({"error": "权限只能是 read（只读）或 write（读写，不能删除）"}, 400)
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= KEY_MAX_DAYS:
            return self.send_json({"error": f"有效期是 1–{KEY_MAX_DAYS} 天"}, 400)
        if len(self.store.keys(me)) >= KEYS_PER_USER:
            return self.send_json({"error": f"每个账号最多 {KEYS_PER_USER} 个 key，先撤销不用的"}, 409)
        token, key = self.store.create_key(me, name, scope, days)
        self.audit_note = {"key_id": key["id"]}
        self.send_json({"token": token, "key": key})
