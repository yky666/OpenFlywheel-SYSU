#!/usr/bin/env python3
"""Thin job API in front of slurmrestd on the controller (systemd: robodojo-slurm-gateway, runs as SlurmUser).

Every user request carries the caller's Slurm JWT in X-SLURM-USER-TOKEN; slurmrestd checks it, so the job runs as
that user under their account and limits. Routes:
    /slurm/..., /slurmdb/..., /openapi/...   passed through to slurmrestd unchanged
    GET  /gw/v1/whoami                       {"user"} of a valid token
    POST /gw/v1/code                         body: a .tar.gz of code -> {"code": sha256}, stored per user
    POST /gw/v1/jobs                         DLC-style submit (fields: see build_job), -> {"job_id"}
    GET  /gw/v1/jobs[?all=1&history=1]       own jobs (all users with all=1); history adds finished ones
    GET  /gw/v1/jobs/<id>                    one job (falls back to accounting once slurmctld forgot it)
    GET  /gw/v1/jobs/<id>/log?offset=N       log bytes from offset N; X-Log-Size has the full size
    DELETE /gw/v1/jobs/<id>                  cancel
    GET  /gw/v1/nodes                        nodes with GPU totals and use
Admin routes, X-Admin-Secret (only the panel has it):
    GET  /gw/v1/admin/overview               nodes + all jobs, for the panel's public status board
    GET  /gw/v1/admin/images                 the SIFs under /shared/images with what each is for (images.json next
                                             to this file, else the image's own `description` label or %help)
    GET  /gw/v1/admin/storage                /shared usage per user against the quota (robodojo-storage, hourly)
"""

import base64
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
from urllib.parse import parse_qs, urlparse
import urllib.request

UPSTREAM = os.environ.get("SLURMRESTD", "http://127.0.0.1:6820")
API = os.environ.get("SLURM_API", "v0.0.44")
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "")
JWT_KEY = Path(os.environ.get("JWT_KEY", "/etc/slurm/jwt_hs256.key"))
SHARED = Path(os.environ.get("SHARED_ROOT", "/scratch/shared"))  # this host's path of the nodes' /shared
NODE_ALIAS = dict(kv.split("=") for kv in os.environ.get("NODE_ALIAS", "").split(",") if "=" in kv)
PARTITION = os.environ.get("DEFAULT_PARTITION", "gpu")
MAX_CODE = 2 << 30
LOG_PATH = "/shared/logs/{user}.{job}.log"
CPU_PER_GPU, MEM_PER_GPU = 30, 160000  # the partitions' DefCpuPerGPU/DefMemPerGPU; 8x32 does not fit 5090-10
CATALOG = Path(os.environ.get("IMAGES_CATALOG", Path(__file__).with_name("images.json")))
MIRRORS = ("192.168.0.24:5000/", "swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/")
DESCRIPTION_LABELS = ("description", "org.opencontainers.image.description")
_labels = {}  # path -> ((mtime, size), labels, help)


class HTTPError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def b64url(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def jwt_user(token):
    """User of a Slurm HS256 JWT after checking its signature and expiry (slurmrestd's /ping does not check it)."""
    try:
        head, payload, sig = token.split(".")
        want = hmac.new(JWT_KEY.read_bytes(), f"{head}.{payload}".encode(), hashlib.sha256).digest()
        claims = json.loads(b64url(payload))
        ok = hmac.compare_digest(want, b64url(sig)) and claims.get("exp", 0) > time.time()
    except (ValueError, KeyError):
        ok = False
    if not ok:
        raise HTTPError(401, "invalid or expired token")
    return claims["sun"]


def rest(method, path, token, body=None, user=None):
    headers = {"X-SLURM-USER-TOKEN": token, "Content-Type": "application/json"}
    if user:
        headers["X-SLURM-USER-NAME"] = user
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(UPSTREAM + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            errs = json.loads(text).get("errors") or []
            text = "; ".join(x.get("description") or x.get("error", "") for x in errs) or text
        except ValueError:
            pass
        raise HTTPError(e.code, f"slurmrestd {method} {path}: {text[:1000]}")


def num(v):
    """Slurm's {"set", "infinite", "number"} wrapper, or a plain value."""
    if isinstance(v, dict):
        return v.get("number") if v.get("set", True) and not v.get("infinite") else None
    return v


_admin = {"token": None, "until": 0}


def admin_token():
    if time.time() > _admin["until"]:
        _admin["token"] = issue_token(None, 3600)
        _admin["until"] = time.time() + 3000
    return _admin["token"]


def issue_token(user, lifespan):
    cmd = ["scontrol", "token", f"lifespan={int(lifespan)}"] + ([f"username={user}"] if user else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise HTTPError(400, r.stderr.strip() or r.stdout.strip())
    return r.stdout.strip().split("=", 1)[1]


def gpus_of(tres):
    m = re.search(r"gres/gpu(?::[\w-]+)?[=:](\d+)", tres or "")
    return int(m.group(1)) if m else 0


def mem_mb(tres):
    m = re.search(r"\bmem=([\d.]+)([KMGT]?)", tres or "")
    return round(float(m.group(1)) * {"K": 1 / 1024, "": 1, "M": 1, "G": 1024, "T": 1 << 20}[m.group(2)]) if m else None


def gpu_alloc(j):
    """[[node alias, [GPU index, ...]], ...]: gres_detail lines up with the allocation's node order."""
    hosts = [a.get("name") for a in ((j.get("job_resources") or {}).get("nodes") or {}).get("allocation") or []]
    out = []
    for host, gres in zip(hosts, j.get("gres_detail") or []):
        m = re.search(r"IDX:([\d,-]+)", gres)
        idx = []
        for part in m.group(1).split(",") if m else []:
            a, _, b = part.partition("-")
            idx += range(int(a), int(b or a) + 1)
        out.append([NODE_ALIAS.get(host, host), idx])
    return out


def job_view(j):
    state = j.get("job_state")
    tres = j.get("tres_alloc_str") or j.get("tres_req_str")
    return {
        "job_id": j.get("job_id"),
        "name": j.get("name"),
        "user": j.get("user_name"),
        "account": j.get("account"),
        "partition": j.get("partition"),
        "state": state[0] if isinstance(state, list) and state else state,
        "reason": j.get("state_reason"),
        "nodes": j.get("nodes"),
        "node_count": num(j.get("node_count")),
        "gpus": gpus_of(tres),
        "gpu_alloc": gpu_alloc(j),
        "cpus": num(j.get("cpus")),
        "mem_mb": mem_mb(tres),
        "restarts": j.get("restart_cnt"),
        "submit_time": num(j.get("submit_time")),
        "start_time": num(j.get("start_time")),
        "end_time": num(j.get("end_time")),
        "time_limit_min": num(j.get("time_limit")),
        "exit_code": num((j.get("exit_code") or {}).get("return_code")),
        "priority": num(j.get("priority")),
        "comment": j.get("comment"),
    }


def db_job_view(j):
    st = j.get("state") or {}
    cur = st.get("current")
    t = j.get("time") or {}
    alloc = (j.get("tres") or {}).get("allocated") or (j.get("tres") or {}).get("requested") or []
    count = {x.get("type"): x.get("count") for x in alloc if x.get("type") in ("cpu", "mem", "node")}
    return {
        "job_id": j.get("job_id"),
        "name": j.get("name"),
        "user": j.get("user"),
        "account": j.get("account"),
        "partition": j.get("partition"),
        "state": cur[0] if isinstance(cur, list) and cur else cur,
        "reason": st.get("reason"),
        "nodes": j.get("nodes"),
        "node_count": count.get("node") or j.get("allocation_nodes"),
        "gpus": sum(x.get("count", 0) for x in alloc if x.get("type") == "gres" and x.get("name") == "gpu"),
        "cpus": count.get("cpu"),
        "mem_mb": count.get("mem"),
        "restarts": j.get("restart_cnt"),
        "priority": num(j.get("priority")),
        "submit_time": num(t.get("submission")),
        "start_time": num(t.get("start")),
        "end_time": num(t.get("end")),
        "time_limit_min": num(t.get("limit")),
        "exit_code": num((j.get("exit_code") or {}).get("return_code")),
        "comment": (j.get("comment") or {}).get("job") if isinstance(j.get("comment"), dict) else j.get("comment"),
    }


def node_view(n):
    def total(gres):
        return sum(int(x) for x in re.findall(r"gpu(?::[\w-]+)?:(\d+)", gres or ""))

    state = n.get("state")
    return {
        "name": n.get("name"),
        "alias": NODE_ALIAS.get(n.get("name"), n.get("name")),
        "address": n.get("address"),
        "partitions": n.get("partitions") or [],
        "login": "login" in (n.get("features") or []),
        "state": "+".join(state) if isinstance(state, list) else state,
        "reason": n.get("reason"),
        "cpus": n.get("effective_cpus") or n.get("cpus"),
        "alloc_cpus": n.get("alloc_cpus"),
        "memory_mb": n.get("real_memory"),
        "alloc_memory_mb": n.get("alloc_memory"),
        "gpus": total(n.get("gres")),
        "alloc_gpus": total(n.get("gres_used")),
    }


def cached_ref(name):
    """The Docker reference rimg cached as `name` (its cache names turn '/' and ':' into '_'; tags have none)."""
    host, *repo, tag = name.removesuffix(".sif").split("_")
    ref = "/".join(repo) + ":" + tag
    return ref.removeprefix("library/") if host == "docker.io" else f"{host}/{ref}"


def base_ref(labels):
    """What a SIF was built from: a cached Docker image, another SIF under /shared/images, or the OCI base."""
    if labels.get("org.label-schema.usage.singularity.deffile.bootstrap") == "docker":
        return None
    src = labels.get("org.label-schema.usage.singularity.deffile.from", "")
    if src.endswith(".sif") and src.startswith(("/scratch/images/", "/shared/images/cache/")):
        return cached_ref(src.rsplit("/", 1)[1])
    if src.startswith("/shared/images/"):
        return src
    base = labels.get("org.opencontainers.image.base.name", "")  # sandbox builds record only the OCI base
    for m in MIRRORS:
        base = base.removeprefix(m)
    return base.removeprefix("library/") if base and "@" not in base else None


def sif_meta(path, st):
    """(labels, %help text) of a SIF, inspected again only when the file changed."""
    key, hit = (st.st_mtime, st.st_size), _labels.get(path)
    if not hit or hit[0] != key:
        try:
            out = subprocess.run(
                ["apptainer", "inspect", "--json", "--labels", "--helpfile", str(path)],
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout
            a = json.loads(out)["data"]["attributes"]
            hit = (key, a.get("labels") or {}, a.get("helpfile") or "")
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            hit = (key, {}, "")
        _labels[path] = hit
    return hit[1], hit[2]


def image_list():
    catalog = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
    out = []
    for f in sorted((SHARED / "images").glob("*/*.sif")):
        if f.is_symlink():  # an old path kept after the image moved to common/
            continue
        st = f.stat()
        path = "/shared/" + f.relative_to(SHARED).as_posix()
        kind = f.parent.name if f.parent.name in ("common", "cache") else "user"
        labels, helptext = sif_meta(f, st)
        image = cached_ref(f.name) if kind == "cache" else path
        note = catalog.get(image) or {}
        own = next((v for k, v in labels.items() if k.lower() in DESCRIPTION_LABELS), "")
        own = own or next((s.strip() for s in helptext.splitlines() if s.strip()), "")
        try:
            owner = f.owner() if kind != "user" else f.parent.name
        except KeyError:
            owner = str(st.st_uid)
        out.append(
            {
                "image": image,
                "path": path,
                "kind": kind,
                "owner": owner,
                "size": st.st_size,
                "mtime": st.st_mtime,
                "base": base_ref(labels),
                "use": note.get("use") or own or None,
                "warn": note.get("warn"),
                "use_from": "catalog" if note.get("use") else "label" if own else None,
            }
        )
    return out


def storage():
    """robodojo-storage's last usage scan, {} before the first one."""
    try:
        return json.loads((SHARED / "usage.json").read_text())
    except (OSError, ValueError):
        return {}


def build_job(user, b):
    """DLC-style fields -> slurmrestd job submit body."""
    if not b.get("command"):
        raise HTTPError(400, "command is required")
    nodes = int(b.get("nodes", 1))
    gpus = int(b.get("gpus", 1))
    cpus = int(b.get("cpus") or (CPU_PER_GPU * gpus if gpus else 4))
    mem = int(b.get("mem_mb") or (MEM_PER_GPU * gpus if gpus else 32000))
    if b.get("code") and not (SHARED / "code" / user / f"{b['code']}.tar.gz").is_file():
        raise HTTPError(400, f"code {b['code']} not uploaded by {user}")
    out = b.get("output") or ""
    if out.startswith("obs://"):
        key = out.split("/", 3)[3] if out.count("/") >= 3 else ""
        if not (key.startswith(f"Employee/{user}/") or (key.startswith("Public/") and b.get("allow_public"))):
            raise HTTPError(400, f"output must be under obs://<bucket>/Employee/{user}/ (or Public/ with allow_public)")
    elif out and not out.startswith("/shared/"):
        raise HTTPError(400, "output must be obs://... or under /shared/")
    for i in b.get("inputs", []):
        if not (i.get("name") and i.get("src")):
            raise HTTPError(400, "each input needs name and src")
    if b.get("image") and not re.fullmatch(r"[\w./:@+-]{1,300}", b["image"]):
        raise HTTPError(400, "image must be a Docker reference or a .sif path")
    keys = ("command", "setup", "code", "inputs", "output", "sync_every", "env", "allow_public", "image")
    spec = {k: b[k] for k in keys if k in b}
    spec["user"] = user
    spec_b64 = base64.b64encode(json.dumps(spec).encode()).decode()
    script = f"#!/bin/bash\nexport RJOB_SPEC_B64={spec_b64}\nexec /usr/local/bin/robodojo-job batch\n"
    job = {
        "name": b.get("name") or "job",
        "partition": b.get("partition") or PARTITION,
        "minimum_nodes": nodes,
        "maximum_nodes": nodes,
        "tasks": nodes,
        "tasks_per_node": 1,
        "cpus_per_task": cpus,
        "memory_per_node": {"set": True, "number": mem},
        "time_limit": {"set": True, "number": int(b.get("time_min", 240))},
        "current_working_directory": "/scratch/jobs",
        "standard_output": LOG_PATH.format(user="%u", job="%j"),
        "environment": [
            f"HOME=/shared/home/{user}",
            f"USER={user}",
            "PATH=/usr/local/bin:/usr/bin:/bin",
            "LANG=C.UTF-8",
        ],
        "comment": (b.get("output") or "")[:200],
    }
    if gpus:
        job["tres_per_node"] = f"gres/gpu:{gpus}"
    for k in ("account", "qos"):
        if b.get(k):
            job[k] = b[k]
    return {"script": script, "job": job}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def send(self, status, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def body(self, limit=1 << 20):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise HTTPError(413, "body too large")
        return self.rfile.read(n) if n else b""

    def token(self):
        t = self.headers.get("X-SLURM-USER-TOKEN")
        if not t:
            raise HTTPError(401, "missing X-SLURM-USER-TOKEN")
        return t

    def user(self):
        t = self.token()
        return t, jwt_user(t)

    def admin(self):
        if not ADMIN_SECRET or not hmac.compare_digest(self.headers.get("X-Admin-Secret", ""), ADMIN_SECRET):
            raise HTTPError(403, "admin secret required")

    def proxy(self):
        data = self.body(16 << 20) if self.command in ("POST", "PUT") else None
        headers = {
            k: v for k, v in self.headers.items() if k.lower().startswith("x-slurm") or k.lower() == "content-type"
        }
        req = urllib.request.Request(UPSTREAM + self.path, data=data, method=self.command, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                self.send(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            self.send(e.code, e.read(), e.headers.get("Content-Type", "application/json"))

    def route(self):
        url = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        p = url.path.rstrip("/")
        m = self.command

        if p.startswith(("/slurm/", "/slurmdb/", "/openapi")):
            return self.proxy()
        if p == "/gw/v1/health":
            return self.send(200, {"ok": True, "api": API})
        if p == "/gw/v1/whoami" and m == "GET":
            return self.send(200, {"user": self.user()[1]})
        if p == "/gw/v1/nodes" and m == "GET":
            nodes = rest("GET", f"/slurm/{API}/nodes", self.token()).get("nodes", [])
            return self.send(200, {"nodes": [node_view(n) for n in nodes]})
        if p == "/gw/v1/code" and m == "POST":
            t, user = self.user()
            data = self.body(MAX_CODE)
            if data[:2] != b"\x1f\x8b":
                raise HTTPError(400, "code must be a .tar.gz")
            sha = hashlib.sha256(data).hexdigest()
            d = SHARED / "code" / user
            d.mkdir(parents=True, exist_ok=True)
            f = d / f"{sha}.tar.gz"
            if not f.exists():
                tmp = f.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.chmod(0o644)
                tmp.rename(f)
            return self.send(200, {"code": sha, "bytes": len(data)})
        if p == "/gw/v1/jobs" and m == "POST":
            t, user = self.user()
            quota = storage().get("users", {}).get(user, {})
            if quota.get("blocked"):  # job_submit.lua refuses it too; this puts the reason in the API's error
                raise HTTPError(403, f"/shared 用量{quota['blocked']}，新作业暂停提交；用量看 /shared/usage.txt")
            b = json.loads(self.body() or b"{}")
            r = rest("POST", f"/slurm/{API}/job/submit", t, build_job(user, b))
            out = {"job_id": r.get("job_id"), "user": user, "log": LOG_PATH.format(user=user, job=r.get("job_id"))}
            if quota.get("warning"):
                out["warning"] = quota["warning"]
            return self.send(200, out)
        if p == "/gw/v1/jobs" and m == "GET":
            t, user = self.user()
            jobs = [job_view(j) for j in rest("GET", f"/slurm/{API}/jobs", t).get("jobs", [])]
            if q.get("history"):
                since = int(time.time() - 86400 * int(q.get("days", 7)))
                qs = f"?start_time={since}" + ("" if q.get("all") else f"&users={user}")
                seen = {j["job_id"] for j in jobs}
                db = rest("GET", f"/slurmdb/{API}/jobs{qs}", t).get("jobs", [])
                jobs += [db_job_view(j) for j in db if j.get("job_id") not in seen]
            if not q.get("all"):
                jobs = [j for j in jobs if j["user"] == user]
            jobs.sort(key=lambda j: j["job_id"] or 0, reverse=True)
            return self.send(200, {"jobs": jobs})
        mm = re.fullmatch(r"/gw/v1/jobs/(\d+)(/log)?", p)
        if mm:
            job_id, is_log = mm.group(1), mm.group(2)
            t = self.token()
            if m == "DELETE" and not is_log:
                rest("DELETE", f"/slurm/{API}/job/{job_id}", t)
                return self.send(200, {"job_id": int(job_id), "cancelled": True})
            job = self.find_job(t, job_id)
            if not is_log:
                return self.send(200, job)
            if job["user"] != jwt_user(t) and jwt_user(t) not in ("slurm", "root"):
                raise HTTPError(403, "not your job")
            path = SHARED / "logs" / f"{job['user']}.{job_id}.log"
            if not path.exists():
                return self.send(200, b"", "text/plain; charset=utf-8", {"X-Log-Size": "0"})
            off = int(q.get("offset", 0))
            size = path.stat().st_size
            if off < 0:
                off = max(0, size + off)
            with open(path, "rb") as f:
                f.seek(off)
                data = f.read(min(size - off, int(q.get("limit", 4 << 20))))
            return self.send(
                200, data, "text/plain; charset=utf-8", {"X-Log-Size": str(size), "X-Log-Offset": str(off)}
            )
        if p == "/gw/v1/admin/overview" and m == "GET":
            self.admin()
            t = admin_token()
            nodes = [node_view(n) for n in rest("GET", f"/slurm/{API}/nodes", t).get("nodes", [])]
            jobs = [job_view(j) for j in rest("GET", f"/slurm/{API}/jobs", t).get("jobs", [])]
            since = int(time.time() - 86400 * int(q.get("days", 3)))
            db = rest("GET", f"/slurmdb/{API}/jobs?start_time={since}", t).get("jobs", [])
            seen = {j["job_id"] for j in jobs}
            jobs += [db_job_view(j) for j in db if j.get("job_id") not in seen]
            jobs.sort(key=lambda j: j["job_id"] or 0, reverse=True)
            return self.send(200, {"nodes": nodes, "jobs": jobs[:300], "time": time.time()})
        if p == "/gw/v1/admin/images" and m == "GET":
            self.admin()
            return self.send(200, {"images": image_list(), "time": time.time()})
        if p == "/gw/v1/admin/storage" and m == "GET":
            self.admin()
            return self.send(200, storage())
        raise HTTPError(404, f"no route {m} {p}")

    def find_job(self, t, job_id):
        try:
            jobs = rest("GET", f"/slurm/{API}/job/{job_id}", t).get("jobs", [])
            if jobs:
                return job_view(jobs[0])
        except HTTPError as e:
            if e.status not in (404, 500):
                raise
        jobs = rest("GET", f"/slurmdb/{API}/job/{job_id}", t).get("jobs", [])
        if not jobs:
            raise HTTPError(404, f"job {job_id} not found")
        return db_job_view(jobs[0])

    def handle_any(self):
        try:
            self.route()
        except HTTPError as e:
            self.send(e.status, {"error": str(e)})
        except Exception as e:  # report, keep serving
            self.send(500, {"error": f"{type(e).__name__}: {e}"})

    do_GET = do_POST = do_DELETE = do_PUT = handle_any


def main():
    host, port = os.environ.get("LISTEN", "127.0.0.1:6821").rsplit(":", 1)
    print(f"slurm gateway on {host}:{port} -> {UPSTREAM} ({API})", flush=True)
    ThreadingHTTPServer((host, int(port)), Handler).serve_forever()


if __name__ == "__main__":
    main()
