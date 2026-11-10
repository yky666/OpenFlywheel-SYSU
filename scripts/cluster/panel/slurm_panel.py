"""Compute platform pages of the GPU server panel (dsw-management-panel on the Aliyun host, Python 3.6, Flask 2.0):
/slurm and /dlc, next to the panel's own GPU server page.

/dlc shows the PAI-DLC jobs of the workspace; the panel has no Aliyun credentials, so dsw-1 posts the list every
minute (dlc_push.py, header X-Push-Secret = .dlc_push_secret) and the page shows how old it is.
The /slurm page is a read-only board (nodes, running/queued/finished jobs, how to submit from the login node); jobs are
submitted on 5090-10 or with scripts/cluster/slurm.py. The cluster's job gateway is reached through the slurm-tunnel
SSH forward on 127.0.0.1:16821: the board's overview uses the admin secret, /slurm/api passes the caller's own Slurm
JWT (X-SLURM-USER-TOKEN) for slurm.py off the cluster.
Install: copy next to app.py with bzf.css, bzf.js (the BanzhiFlywheel look the pages share),
scripts/cluster/SKILL.md as slurm_skill.md, DLC_SKILL.md as dlc_skill.md, DATAGEN_SKILL.md as datagen_skill.md;
slurm.html and dlc.html into templates/; run restyle_index.py once on the panel's templates/index.html; and in app.py
after `db = DatabaseManager()`:
    from slurm_panel import slurm_bp
    app.register_blueprint(slurm_bp)
"""

import hmac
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
DLC_SECRET_FILE = os.path.join(HERE, ".dlc_push_secret")
DLC_FILE = os.path.join(HERE, ".dlc_jobs.json")
SAMPLE_EVERY = 30
PASS_HEADERS = ("Content-Type", "X-Log-Size", "X-Log-Offset")
USER_PATHS = re.compile(r"^(gw/v1/(?!admin)|slurm/|slurmdb/|openapi)")

slurm_bp = Blueprint("slurm", __name__)
_overview = {"at": 0, "data": None}
_cached = {}  # admin route -> {"at", "data"}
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
    return send_file(os.path.join(HERE, "slurm_skill.md"), mimetype="text/markdown")


@slurm_bp.route("/slurm/datagen-skill.md")
def datagen_skill():
    return send_file(os.path.join(HERE, "datagen_skill.md"), mimetype="text/markdown")


@slurm_bp.route("/slurm/bzf.<ext>")
def slurm_style(ext):
    types = {"css": "text/css", "js": "application/javascript; charset=utf-8"}
    if ext not in types:
        return jsonify({"error": "not found"}), 404
    return send_file(os.path.join(HERE, "bzf." + ext), mimetype=types[ext], max_age=300)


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


def admin_cached(name):
    """GET /gw/v1/admin/<name>, kept for 60 s."""
    c = _cached.setdefault(name, {"at": 0, "data": None})
    if time.time() - c["at"] > 60 or c["data"] is None:
        try:
            r = requests.get(GATEWAY + "/gw/v1/admin/" + name, headers={"X-Admin-Secret": admin_secret()}, timeout=60)
        except requests.RequestException as e:
            return gateway_error(e)
        if r.status_code != 200:
            return Response(r.content, r.status_code, content_type="application/json")
        c["at"], c["data"] = time.time(), r.json()
    return jsonify(c["data"])


@slurm_bp.route("/slurm/images")
def slurm_images():
    return admin_cached("images")


@slurm_bp.route("/slurm/storage")
def slurm_storage():
    return admin_cached("storage")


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


@slurm_bp.route("/dlc")
def dlc_page():
    return render_template("dlc.html")


@slurm_bp.route("/dlc/skill.md")
def dlc_skill():
    return send_file(os.path.join(HERE, "dlc_skill.md"), mimetype="text/markdown")


@slurm_bp.route("/dlc/overview")
def dlc_overview():
    if not os.path.exists(DLC_FILE):
        return jsonify({"error": "dsw-1 尚未推送 PAI-DLC 作业列表"}), 503
    return send_file(DLC_FILE, mimetype="application/json", max_age=0)


@slurm_bp.route("/dlc/push", methods=["POST"])
def dlc_push():
    with open(DLC_SECRET_FILE) as f:
        secret = f.read().strip()
    if not hmac.compare_digest(request.headers.get("X-Push-Secret", ""), secret):
        return jsonify({"error": "forbidden"}), 403
    if (request.content_length or 0) > 8 << 20:
        return jsonify({"error": "too large"}), 413
    data = request.get_json(force=True)
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return jsonify({"error": "bad payload"}), 400
    data["received"] = time.time()
    with open(DLC_FILE + ".tmp", "w") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(DLC_FILE + ".tmp", DLC_FILE)
    return jsonify({"ok": True, "jobs": len(data["jobs"])})
