#!/usr/bin/env python3
"""Submit and manage jobs on the RoboDojo 5090 Slurm cluster, the self-hosted counterpart of the PAI-DLC flow.

Talks to the job gateway through the panel (http://123.56.183.38:10100/slurm/api) with the caller's Slurm JWT; only
the standard library, so it runs on a DSW host, a laptop or inside an agent. Configuration:
    SLURM_JWT     the token (or the file ~/.config/robodojo/slurm_jwt); an admin issues it with add_user.sh.
                  On the login node 5090-10 (installed as `rjob`) neither is needed: `scontrol token` signs one.
    RJOB_API      gateway URL, default http://123.56.183.38:10100/slurm/api (on the cluster's nodes the gateway itself)

    python scripts/cluster/slurm.py submit --name smoke --gpus 1 -- nvidia-smi
    python scripts/cluster/slurm.py submit --name train --gpus 4 --code . \
        --input data=obs://yw-2030-extern/Public/datasets/pour_beans/v3/ \
        --output obs://yw-2030-extern/Employee/<user>/runs/train-001/ --sync-every 600 \
        --image pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime \
        -- 'torchrun --nproc_per_node=4 train.py --data $RJOB_INPUT_DATA --out $RJOB_OUTPUT_DIR'
    python scripts/cluster/slurm.py status <id> | logs <id> [-f] | cancel <id> | list [--all] [--history] | nodes

A command given as one argument is a bash script run on each node, so single-quote it when it uses these variables;
several arguments are quoted one by one and nothing in them is expanded.
The command runs in the unpacked code dir (--code: a dir packed like DLC's code.tar, honoring .gitignore when it is a
git checkout) with RANK, WORLD_SIZE, NPROC_PER_NODE, MASTER_ADDR, MASTER_PORT, RJOB_OUTPUT_DIR and RJOB_INPUT_<NAME>
set, inside --image when given (Apptainer; without it, the node's system Python plus --setup, e.g.
`source ~/envs/main/bin/activate`); whatever it writes to $RJOB_OUTPUT_DIR is uploaded to --output (synced every
--sync-every seconds and at the end). The job counts as COMPLETED only after that upload is checked. Outputs go under
Employee/<user>/.
"""

import argparse
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

ON_CLUSTER = Path("/etc/robodojo-cluster/cluster.env").exists()
DEFAULT_API = "http://192.168.0.24:6821" if ON_CLUSTER else "http://123.56.183.38:10100/slurm/api"
TOKEN_FILE = Path.home() / ".config" / "robodojo" / "slurm_jwt"
DONE = {
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "TIMEOUT",
    "OUT_OF_MEMORY",
    "NODE_FAIL",
    "PREEMPTED",
    "BOOT_FAIL",
    "DEADLINE",
}


def token():
    t = os.environ.get("SLURM_JWT") or (TOKEN_FILE.read_text().strip() if TOKEN_FILE.exists() else "")
    if not t and shutil.which("scontrol"):
        # on the cluster's login node the Linux account is the identity: Slurm signs a short token for it
        r = subprocess.run(["scontrol", "token", "lifespan=3600"], capture_output=True, text=True)
        t = r.stdout.strip() if r.returncode == 0 else ""
    if not t:
        sys.exit(f"no token: set SLURM_JWT or write it to {TOKEN_FILE}")
    return t.removeprefix("SLURM_JWT=")


def call(method, path, body=None, raw=None, headers_out=None):
    url = os.environ.get("RJOB_API", DEFAULT_API).rstrip("/") + path
    headers = {"X-SLURM-USER-TOKEN": token()}
    data = raw
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        headers["Content-Type"] = "application/octet-stream"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            if headers_out is not None:
                headers_out.update(r.headers)
            out = r.read()
            return json.loads(out) if r.headers.get_content_type() == "application/json" else out
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            text = json.loads(text).get("error", text)
        except ValueError:
            pass
        sys.exit(f"{method} {path}: HTTP {e.code}: {text}")


def pack_code(src):
    """A .tar.gz of src: the tracked and untracked-but-not-ignored files of a git checkout, else the whole dir."""
    src = Path(src).resolve()
    try:
        files = (
            subprocess.run(
                ["git", "-C", str(src), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                capture_output=True,
                check=True,
            )
            .stdout.decode()
            .split("\0")
        )
        files = [f for f in files if f and (src / f).is_file()]
    except (subprocess.CalledProcessError, FileNotFoundError):
        files = [str(p.relative_to(src)) for p in src.rglob("*") if p.is_file()]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in files:
            tar.add(src / f, arcname=f, recursive=False)
    return buf.getvalue(), len(files)


def fmt_time(t):
    return time.strftime("%m-%d %H:%M", time.localtime(t)) if t else "-"


def cmd_submit(a):
    if len(a.command) > 1 and any("$" in x for x in a.command):
        sys.exit(
            "[slurm] $VARIABLES in a multi-word command are not expanded on the node; "
            "give the whole command as one single-quoted argument: -- 'torchrun ... --node_rank=$RANK ...'"
        )
    body = {
        "name": a.name,
        "command": shlex.join(a.command) if len(a.command) > 1 else a.command[0],
        "nodes": a.nodes,
        "gpus": a.gpus,
        "time_min": a.time,
    }
    for k in ("cpus", "mem_mb", "setup", "image", "output", "sync_every", "account", "qos", "partition"):
        if getattr(a, k) is not None:
            body[k] = getattr(a, k)
    if a.allow_public:
        body["allow_public"] = True
    if a.env:
        body["env"] = dict(kv.split("=", 1) for kv in a.env)
    if a.input:
        body["inputs"] = [dict(zip(("name", "src"), kv.split("=", 1))) for kv in a.input]
    if a.code:
        data, n = pack_code(a.code)
        body["code"] = call("POST", "/gw/v1/code", raw=data)["code"]
        print(f"[slurm] code {a.code}: {n} files, {len(data) / 1e6:.1f} MB -> {body['code'][:12]}", flush=True)
    r = call("POST", "/gw/v1/jobs", body)
    print(f"[slurm] job {r['job_id']} submitted as {r['user']}", flush=True)
    if r.get("warning"):
        print(f"[slurm] 警告：{r['warning']}", file=sys.stderr, flush=True)
    if a.wait:
        a.job_id, a.follow = r["job_id"], True
        cmd_logs(a)


def cmd_status(a):
    print(json.dumps(call("GET", f"/gw/v1/jobs/{a.job_id}"), indent=2, ensure_ascii=False))


def cmd_logs(a):
    off = 0 if a.follow or not a.tail else -a.tail
    while True:
        h = {}
        data = call("GET", f"/gw/v1/jobs/{a.job_id}/log?offset={off}", headers_out=h)
        sys.stdout.write(data.decode(errors="replace"))
        sys.stdout.flush()
        off = int(h.get("X-Log-Offset", off if off >= 0 else 0)) + len(data)
        if not a.follow:
            return
        job = call("GET", f"/gw/v1/jobs/{a.job_id}")
        if job["state"] in DONE and len(data) == 0:
            print(f"[slurm] job {a.job_id} {job['state']} exit {job['exit_code']}", flush=True)
            sys.exit(0 if job["state"] == "COMPLETED" else 1)
        if not data:
            time.sleep(5)


def cmd_cancel(a):
    print(call("DELETE", f"/gw/v1/jobs/{a.job_id}"))


def cmd_list(a):
    q = "&".join(x for x, on in (("all=1", a.all), ("history=1", a.history)) if on)
    jobs = call("GET", "/gw/v1/jobs" + (f"?{q}" if q else ""))["jobs"]
    print(f"{'JOBID':>7} {'STATE':<10} {'USER':<10} {'GPUS':>4} {'SUBMIT':<11} {'NODES':<24} NAME")
    for j in jobs:
        print(
            f"{j['job_id']:>7} {j['state'] or '-':<10} {j['user'] or '-':<10} {j['gpus']:>4} "
            f"{fmt_time(j['submit_time']):<11} {(j['nodes'] or j.get('reason') or '-')[:24]:<24} {j['name']}"
        )


def cmd_nodes(_):
    print(f"{'NODE':<9} {'STATE':<16} {'GPU':>7} {'CPU':>9} REASON")
    for n in call("GET", "/gw/v1/nodes")["nodes"]:
        print(
            f"{n['alias']:<9} {n['state']:<16} {n['alloc_gpus']:>3}/{n['gpus']:<3} {n['alloc_cpus']:>4}/{n['cpus']:<4} "
            f"{n['reason'] or ''}"
        )


def cmd_whoami(_):
    print(call("GET", "/gw/v1/whoami")["user"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit", help="submit a job; the command follows --")
    s.add_argument("--name", default="job")
    s.add_argument("--gpus", type=int, default=1, help="GPUs per node (whole cards)")
    s.add_argument("--nodes", type=int, default=1)
    s.add_argument("--cpus", type=int, help="CPUs per node (default 30 per GPU)")
    s.add_argument("--mem-mb", type=int, help="memory per node (default 160000 per GPU)")
    s.add_argument("--time", type=int, default=240, help="time limit in minutes")
    s.add_argument("--code", help="dir to pack and run in")
    s.add_argument("--setup", help="shell run before the command, e.g. activating an env")
    s.add_argument("--image", help="container image: Docker reference (Docker Hub via the cluster mirror) or .sif path")
    s.add_argument("--input", action="append", metavar="NAME=SRC", help="obs://... or /shared/... , repeatable")
    s.add_argument("--output", help="obs://yw-2030-extern/Employee/<user>/... (or /shared/...)")
    s.add_argument("--sync-every", type=int, help="seconds between output uploads while running")
    s.add_argument("--allow-public", action="store_true", help="allow --output under Public/ (create-only)")
    s.add_argument("--env", action="append", metavar="K=V")
    s.add_argument("--account")
    s.add_argument("--qos")
    s.add_argument("--partition")
    s.add_argument("--wait", action="store_true", help="follow the log until the job ends")
    s.add_argument("command", nargs="+")
    s.set_defaults(fn=cmd_submit)
    for name, fn in (("status", cmd_status), ("cancel", cmd_cancel)):
        x = sub.add_parser(name)
        x.add_argument("job_id", type=int)
        x.set_defaults(fn=fn)
    lg = sub.add_parser("logs")
    lg.add_argument("job_id", type=int)
    lg.add_argument("-f", "--follow", action="store_true")
    lg.add_argument("--tail", type=int, default=0, help="last N bytes")
    lg.set_defaults(fn=cmd_logs)
    ls = sub.add_parser("list")
    ls.add_argument("--all", action="store_true", help="every user's jobs")
    ls.add_argument("--history", action="store_true", help="include finished jobs (7 days)")
    ls.set_defaults(fn=cmd_list)
    sub.add_parser("nodes").set_defaults(fn=cmd_nodes)
    sub.add_parser("whoami").set_defaults(fn=cmd_whoami)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
