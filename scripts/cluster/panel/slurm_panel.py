"""/slurm pages of the GPU server panel (dsw-management-panel on the Aliyun host, Python 3.6, Flask 2.0).

The page is a read-only board (nodes, running/queued/finished jobs, how to submit from the login node); jobs are
submitted on 5090-10 or with scripts/cluster/slurm.py. The cluster's job gateway is reached through the slurm-tunnel
SSH forward on 127.0.0.1:16821: the board's overview uses the admin secret, /slurm/api passes the caller's own Slurm
JWT (X-SLURM-USER-TOKEN) for slurm.py off the cluster.
Install: copy next to app.py with scripts/cluster/SKILL.md as slurm_skill.md, templates/slurm.html into templates/,
and in app.py after `db = DatabaseManager()`:
    from slurm_panel import slurm_bp
    app.register_blueprint(slurm_bp)
"""

import json
import os
import re
import threading
import time

from flask import Blueprint, Response, jsonify, render_template, request, send_file
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
GATEWAY = os.environ.get("SLURM_GATEWAY", "http://127.0.0.1:16821")
STATUS_URL = "http://127.0.0.1:{}/api/status".format(os.environ.get("PORT", "10100"))  # the panel's own GPU readings
SECRET_FILE = os.path.join(HERE, ".slurm_admin_secret")
EFF_FILE = os.path.join(HERE, ".slurm_gpu_eff.json")
SAMPLE_EVERY = 30
PASS_HEADERS = ("Content-Type", "X-Log-Size", "X-Log-Offset")
USER_PATHS = re.compile(r"^(gw/v1/(?!admin)|slurm/|slurmdb/|openapi)")

slurm_bp = Blueprint("slurm", __name__)
_overview = {"at": 0, "data": None}
_eff = {}  # job id -> [utilization sum, samples, latest]; GPU efficiency = sum / samples over the job's run


def admin_secret():
    with open(SECRET_FILE) as f:
        return f.read().strip()


def gateway_error(e):
    return jsonify({"error": f"集群网关不可达: {e}"}), 502


@slurm_bp.route("/slurm")
def slurm_page():
    return render_template("slurm.html")


@slurm_bp.route("/slurm/skill.md")
def slurm_skill():
    return send_file(os.path.join(HERE, "slurm_skill.md"), mimetype="text/markdown; charset=utf-8")


def gpu_utilization(status):
    """{server name: {GPU index: utilization %}} from the panel's nvidia-smi CSV readings."""
    out = {}
    for name, s in status.items():
        cards = out.setdefault(name, {})
        for line in (s.get("gpu_status") or "").splitlines()[1:]:
            f = [x.strip() for x in line.split(",")]
            if len(f) > 3 and f[0].isdigit() and f[3].rstrip(" %").isdigit():
                cards[int(f[0])] = int(f[3].rstrip(" %"))
    return out


def sample_efficiency():
    if os.path.exists(EFF_FILE):
        with open(EFF_FILE) as f:
            _eff.update({int(k): v for k, v in json.load(f).items()})
    while True:
        try:
            jobs = requests.get(
                GATEWAY + "/gw/v1/admin/overview", headers={"X-Admin-Secret": admin_secret()}, timeout=20
            ).json()["jobs"]
            util = gpu_utilization(requests.get(STATUS_URL, timeout=20).json())
            for j in jobs:
                vals = [util.get(n, {}).get(i) for n, idx in j.get("gpu_alloc") or [] for i in idx]
                vals = [v for v in vals if v is not None]
                if j["state"] == "RUNNING" and vals:
                    e = _eff.setdefault(j["job_id"], [0, 0, 0])
                    e[0], e[1], e[2] = e[0] + sum(vals) / len(vals), e[1] + 1, round(sum(vals) / len(vals))
            listed = {j["job_id"] for j in jobs}
            for k in [k for k in _eff if k not in listed]:
                del _eff[k]
            with open(EFF_FILE + ".tmp", "w") as f:
                json.dump(_eff, f)
            os.replace(EFF_FILE + ".tmp", EFF_FILE)
        except Exception:  # gateway or panel briefly down: try again next round
            pass
        time.sleep(SAMPLE_EVERY)


@slurm_bp.record_once
def start_sampler(_state):
    threading.Thread(target=sample_efficiency, name="slurm-gpu-eff", daemon=True).start()


@slurm_bp.route("/slurm/overview")
def slurm_overview():
    if time.time() - _overview["at"] > 5 or _overview["data"] is None:
        try:
            r = requests.get(GATEWAY + "/gw/v1/admin/overview", headers={"X-Admin-Secret": admin_secret()}, timeout=20)
        except requests.RequestException as e:
            return gateway_error(e)
        if r.status_code != 200:
            return Response(r.content, r.status_code, content_type="application/json")
        _overview["at"], _overview["data"] = time.time(), r.json()
    for j in _overview["data"]["jobs"]:
        e = _eff.get(j["job_id"])
        j["gpu_eff"], j["gpu_util"] = (round(e[0] / e[1]), e[2]) if e else (None, None)
    return jsonify(_overview["data"])


@slurm_bp.route("/slurm/api/<path:path>", methods=["GET", "POST", "DELETE"])
def slurm_api(path):
    if not USER_PATHS.match(path):
        return jsonify({"error": "not allowed: " + path}), 404
    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() in ("x-slurm-user-token", "content-type", "content-length")
    }
    url = GATEWAY + "/" + path + ("?" + request.query_string.decode() if request.query_string else "")
    try:
        r = requests.request(
            request.method, url, headers=headers, data=request.stream if request.method == "POST" else None, timeout=600
        )
    except requests.RequestException as e:
        return gateway_error(e)
    out = Response(r.content, r.status_code)
    for k in PASS_HEADERS:
        if k in r.headers:
            out.headers[k] = r.headers[k]
    return out
