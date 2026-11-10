"""Push the PAI-DLC job list of the workspace to the panel's /dlc board, from dsw-1 (Python 3.12, aliyun CLI).

The panel host has no Aliyun credentials; dsw-1 lists jobs with its DSW instance role every minute and posts only the
fields the public board shows (no commands, envs, data sources or images: job envs hold API keys in plain text).
GPU utilization of running jobs comes from CloudMonitor (acs_pai_dlc); the role needs cms:DescribeMetricLast for it.
    install -d -m 700 /root/dlc-push && cp dlc_push.py /root/dlc-push/   # plus the panel's .dlc_push_secret as secret
    cd /root/dlc-push && setsid nohup python3 dlc_push.py >>push.log 2>&1 < /dev/null &
Rerun after the DSW instance is rebuilt (the container layer is not kept).
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

ACTIVE = {"Creating", "Queuing", "Dequeued", "EnvPreparing", "Running", "Restarting", "Stopping"}
LONG_ACTIVE = ("Running", "Queuing", "EnvPreparing", "Restarting")  # the other active states last minutes
KEEP_DONE = 3 * 86400


def ts(s):
    if not s or s.startswith("0001-"):
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def view(j):
    end = max(
        filter(
            None, map(ts, (j.get(k) for k in ("GmtSuccessedTime", "GmtFailedTime", "GmtStoppedTime", "GmtFinishTime")))
        ),
        default=None,
    )
    return {
        "id": j["JobId"],
        "name": j.get("DisplayName"),
        "user": j.get("Username") or j.get("UserId"),
        "status": j.get("Status"),
        "reason": j.get("ReasonCode"),
        "type": j.get("JobType"),
        "priority": j.get("Priority"),
        "position": j.get("Position") or None,
        "gpus": j.get("RequestGPU"),
        "cpus": j.get("RequestCPU"),
        "mem_gib": j.get("RequestMemory"),
        "pods": j.get("PodCount"),
        "restarts": j.get("JobRestartCount") or 0,
        "quota": j.get("ResourceName"),
        "created": ts(j.get("GmtCreateTime")),
        "started": ts(j.get("GmtRunningTime")),
        "ended": None if j.get("Status") in ACTIVE else end,
        "limit_min": j.get("JobMaxRunningTimeMinutes") or None,
    }


def aliyun_jobs(a, *args):
    """All pages of ListJobs over the whole workspace (without --ShowOwn false it lists only the caller's jobs)."""
    jobs, page = [], 1
    while True:
        out = subprocess.run(
            [
                "aliyun",
                "pai-dlc",
                "ListJobs",
                "--region",
                a.region,
                "--WorkspaceId",
                a.workspace,
                "--ShowOwn",
                "false",
                "--PageSize",
                "100",
                "--PageNumber",
                str(page),
                "--read-timeout",
                "60",  # the 3-day query takes ~10 s, the CLI default
                *args,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if out.returncode:
            raise RuntimeError(f"ListJobs {' '.join(args)}: {(out.stderr or out.stdout).strip()[-300:]}")
        d = json.loads(out.stdout)
        jobs += d.get("Jobs") or []
        if page * 100 >= (d.get("TotalCount") or 0):
            return jobs
        page += 1


def list_jobs(a):
    """Active jobs however old (one query per state: ListJobs takes a single Status) and every job created in the last
    3 days; finished jobs created earlier are left out."""
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - KEEP_DONE))
    queries = [("--Status", s) for s in LONG_ACTIVE] + [("--StartTime", since)]
    with ThreadPoolExecutor(3) as pool:
        batches = list(pool.map(lambda q: aliyun_jobs(a, *q), queries))
    seen = {}
    for j in (j for b in batches for j in b):
        seen[j["JobId"]] = j
    jobs = list(seen.values())
    return [view(j) for j in jobs], (jobs[0].get("WorkspaceName") if jobs else None)


def gpu_metric(a, metric):
    """Latest value per job of a CloudMonitor acs_pai_dlc metric over the workspace (needs cms:DescribeMetricLast)."""
    vals, token = {}, None
    while True:
        cmd = ["aliyun", "cms", "DescribeMetricLast", "--region", a.region, "--Namespace", "acs_pai_dlc"]
        cmd += ["--MetricName", metric, "--Dimensions", json.dumps([{"workspaceId": a.workspace}]), "--Length", "1000"]
        cmd += ["--read-timeout", "60"]
        cmd += ["--NextToken", token] if token else []
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        d = json.loads(out.stdout) if out.stdout.strip().startswith("{") else {}
        if out.returncode or str(d.get("Code", "200")) != "200":
            raise RuntimeError(d.get("Message") or (out.stderr or out.stdout).strip()[-200:])
        for p in json.loads(d.get("Datapoints") or "[]"):
            v = next((p[k] for k in ("Average", "Value", "Maximum") if p.get(k) is not None), None)
            if p.get("jobId") and v is not None:
                vals[p["jobId"]] = round(float(v), 1)
        token = d.get("NextToken")
        if not token:
            return vals


def add_gpu_util(a, jobs):
    """Fill gpu_util / gpu_mem (percent) of running jobs; return the error text if CloudMonitor can't be read."""
    if not any(j["status"] == "Running" for j in jobs):
        return None
    try:
        util, mem = gpu_metric(a, "JOB_GPU_ACCELERATOR_DUTTY_UTIL"), gpu_metric(a, "JOB_GPU_ACCELERATOR_MEMORY_UTIL")
    except Exception as e:
        return f"cms:DescribeMetricLast: {e}"[:300]
    for j in jobs:
        if j["status"] == "Running":
            j["gpu_util"], j["gpu_mem"] = util.get(j["id"]), mem.get(j["id"])
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--panel", default="http://123.56.183.38:10100/dlc/push")
    p.add_argument("--workspace", default="419331")
    p.add_argument("--region", default="cn-beijing")
    p.add_argument("--secret", default=str(Path(__file__).with_name("secret")))
    p.add_argument("--every", type=int, default=60)
    a = p.parse_args()
    secret = Path(a.secret).read_text().strip()
    failing = False
    while True:
        try:
            jobs, ws_name = list_jobs(a)
            util_error = add_gpu_util(a, jobs)
            body = json.dumps(
                {
                    "time": time.time(),
                    "workspace": a.workspace,
                    "workspace_name": ws_name,
                    "gpu_util_error": util_error,
                    "jobs": jobs,
                }
            ).encode()
            req = urllib.request.Request(a.panel, body, {"Content-Type": "application/json", "X-Push-Secret": secret})
            urllib.request.urlopen(req, timeout=30).read()
            if failing:
                print(time.strftime("%F %T"), "recovered", flush=True)
            failing = False
        except Exception as e:  # keep looping: the board shows the data age
            print(time.strftime("%F %T"), "push failed:", repr(e)[:500], flush=True)
            failing = True
        time.sleep(a.every)


if __name__ == "__main__":
    os.umask(0o077)
    main()
