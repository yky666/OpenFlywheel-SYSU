"""Run an RSI exam's jobs on one model (rsi/AGENTS.md 5.3 step 2, gate G2): the referee's ops tool.

    python scripts/datagen/rsi_exam_run.py --manifest ../rounds/r1/manifest.json --run-id exam_r1 \
        --lanes 0:3,1:4,2:5 --ops ../ops/ops.jsonl --env1 fold_clothes

One policy server per task and lane, the task's jobs (seed folder x env config) as clients against it. A job whose
result dir gets no new file for --stall-min minutes is killed (Isaac ignores SIGTERM) and rerun whole with the same
run id, which resumes it; at most --retries reruns. Every dispatch, stall and rerun is a line in ops.jsonl. Tasks in
--env1 (cloth diverges with ten) and jobs flagged stage_wide_light run with one parallel env, through <env cfg>_env1
copies of their env configs.
G2 at the end: every job exited 0 and its _result.json has eval_time == the planned episodes.

A lane host:policy_gpu:env_gpu runs on another host that mirrors this checkout at the same path (code, Assets,
env_cfg, XPolicyLab with the checkpoints, policy env). The tasks planned on that host's lanes go to one runner there
(over ssh, --tasks, its ops lines streamed into --ops tagged with the host); when it ends, its result dirs and job logs
are copied back into this checkout's eval_result/ and logs/, and G2 judges every job here. --tasks alone is the split
mode: one runner per host by hand, then the same rsync back.

Lane capacity on a 32 GB card: the OpenWAM server (25 GB) needs a GPU of its own and serves one client only (the
model keeps the last update_obs_batch for the next get_action_batch, so a second client would get actions computed
from the other client's observations). Give every lane its own env GPU too: an Isaac client with ten envs peaks at
14.5 GB on stack_* but two make_toast / pour_liquid_into_cup clients on one card reach 32 GB and fail with
ERROR_OUT_OF_DEVICE_MEMORY (four stack_* clients on one card hang the same way).
"""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
POLICY = dict(dir="XPolicyLab/policy/OpenWAM", ckpt="OpenWAM-Alpha-Sim-RoboDojo", action="ee")
BROKEN = re.compile(r"\[PhysX\] broken envs=\[[^\]]*\] -> abandon seeds=\[([\d, ]*)\]")
_ops_lock = threading.Lock()


def log_op(path, **row):
    write_op(path, {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **row})


def write_op(path, row):
    with _ops_lock, open(path, "a") as f:
        f.write(json.dumps(row) + "\n")
        f.flush()


def parse_lanes(spec):
    """'0:4,5090-6:0:1' -> [(None, 0, 4), ('5090-6', 0, 1)]: host None is this host."""
    lanes = []
    for s in spec.split(","):
        *host, p, e = s.split(":")
        lanes.append((host[0] if host else None, int(p), int(e)))
    return lanes


def lane_name(lane):
    return ":".join(str(x) for x in lane if x is not None)


def remote_cmd(host, lanes, run_id, a):
    """ssh command running this script on host for its lanes and its manifest; ops lines go to its stdout."""
    logs = f"logs/{run_id}"
    args = [
        "python", "scripts/datagen/rsi_exam_run.py", "--manifest", f"{logs}/manifest_{host}.json", "--run-id", run_id,
        "--lanes", ",".join(f"{p}:{e}" for _, p, e in lanes), "--ops", "/dev/stdout",
        "--policy-env", a.policy_env, "--ckpt", a.ckpt, "--env1", a.env1, "--stall-min", str(a.stall_min),
        "--retries", str(a.retries), "--base-port", str(a.base_port), "--out", f"{logs}/g2_{host}.json",
    ]  # fmt: skip
    script = f"cd {ROOT} && {a.remote_setup} && export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y && " + " ".join(
        f"'{x}'" for x in args
    )
    return ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=60", host, script]


def pull_cmds(host, run_id):
    """rsync commands copying host's result dirs and job logs of run_id into this checkout."""
    res = ROOT / "eval_result" / "RoboDojo"
    return [
        [
            "rsync",
            "-a",
            "-m",
            "--include=*/",
            f"--include=**/{run_id}_*/**",
            "--exclude=*",
            f"{host}:{res}/",
            f"{res}/",
        ],
        ["rsync", "-a", f"{host}:{ROOT}/logs/{run_id}/", f"{ROOT}/logs/{run_id}/"],
    ]


def run_remote(host, lanes, mine, a, logs, results):
    (logs / f"manifest_{host}.json").write_text(json.dumps({"jobs": mine}, indent=1) + "\n")
    lost = [{"job": f"{j['task']}:{j['seed']}", "rc": "remote_failed", "planned": j["episodes"]} for j in mine]
    remote_logs = f"{ROOT}/logs/{a.run_id}"
    stage = [
        ["ssh", "-o", "BatchMode=yes", host, f"mkdir -p {remote_logs}"],
        ["rsync", "-a", str(logs / f"manifest_{host}.json"), f"{host}:{remote_logs}/"],
    ]
    if not all(subprocess.run(c, stdin=subprocess.DEVNULL).returncode == 0 for c in stage):
        log_op(a.ops, job=a.run_id, action="remote_failed", host=host, stage="manifest")
        results.extend(lost)
        return
    with open(logs / f"remote_{host}.log", "a") as err:
        proc = subprocess.Popen(
            remote_cmd(host, lanes, a.run_id, a), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
            text=True,
        )  # fmt: skip
        for line in proc.stdout:
            try:
                row = json.loads(line)
            except ValueError:
                err.write(line)
                continue
            write_op(a.ops, {**row, "host": host})
        proc.wait()
    pulled = all(subprocess.run(c, stdin=subprocess.DEVNULL).returncode == 0 for c in pull_cmds(host, a.run_id))
    report = logs / f"g2_{host}.json"
    if not pulled or not report.exists():
        log_op(a.ops, job=a.run_id, action="remote_failed", host=host, rc=proc.returncode, pulled=pulled)
        results.extend(lost)
        return
    results.extend(r for r in json.loads(report.read_text())["results"] if "planned" in r)


def job_cost(job, env1):
    """One Isaac start + one batch per job; single-env jobs one batch per episode."""
    return 1 + (job["episodes"] if job["task"] in env1 or job.get("stage_wide_light") else 1)


def assign(jobs, lanes, env1):
    """{lane: {task: [job, ...]}}, greedy on cost. Tasks are cut into chunks of about half a lane's share (each one
    more policy server start) so that one long task (fold_clothes on one env) does not bound the whole exam."""
    by_task = defaultdict(list)
    for j in jobs:
        by_task[j["task"]].append(j)
    limit = sum(job_cost(j, env1) for j in jobs) / len(lanes) / 2
    chunks = []
    for task, tj in by_task.items():
        n = max(1, min(len(tj), round(sum(job_cost(j, env1) for j in tj) / limit)))
        parts = [[] for _ in range(n)]
        for j in sorted(tj, key=lambda j: job_cost(j, env1), reverse=True):
            min(parts, key=lambda p: sum(job_cost(x, env1) for x in p)).append(j)
        chunks += [(task, p, 1 + sum(job_cost(j, env1) for j in p)) for p in parts]
    load = {lane: 0.0 for lane in lanes}
    out = {lane: defaultdict(list) for lane in lanes}
    for task, part, cost in sorted(chunks, key=lambda c: c[2], reverse=True):
        lane = min(load, key=load.get)
        out[lane][task] += part
        load[lane] += cost
    return {lane: dict(plan) for lane, plan in out.items()}


def make_env1(env_cfg, assets):
    """<env cfg>_env1: same config on sim_config_env1 (num_envs 1), sharing the layout folders."""
    name = f"{env_cfg}_env1"
    sim = ROOT / "env_cfg" / "sim"
    if not (sim / "sim_config_env1.yml").exists():
        text = (sim / "sim_config.yml").read_text()
        assert "  num_envs: 10\n" in text
        (sim / "sim_config_env1.yml").write_text(text.replace("  num_envs: 10\n", "  num_envs: 1\n"))
    src = (ROOT / "env_cfg" / f"{env_cfg}.yml").read_text()
    text = src.replace(f"config_name: {env_cfg}\n", f"config_name: {name}\n").replace(
        "  sim: sim_config\n", "  sim: sim_config_env1\n"
    )
    assert text != src
    (ROOT / "env_cfg" / f"{name}.yml").write_text(text)
    link = Path(assets) / "Eval_Layout" / "RoboDojo" / name
    if not link.exists():
        link.symlink_to(env_cfg)
    return name


def result_dir(task, run_id):
    found = sorted((ROOT / "eval_result" / "RoboDojo" / task).glob(f"**/{run_id}"))
    return found[0] if found else None


def newest_mtime(d):
    times = [p.stat().st_mtime for p in d.rglob("*") if p.is_file()] if d else []
    return max(times, default=0.0)


def kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def wait_port(port, timeout, proc=None):
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        if proc is not None and proc.poll() is not None:
            return False
        time.sleep(10)
    return False


def run_job(job, lane, port, a, logs):
    env_cfg = job["run_env_cfg"]
    rid = f"{a.run_id}_{job['task']}_{env_cfg}_{job['seed']}"
    cmd = [
        "bash", "scripts/robodojo.sh", "client", "--task", job["task"], "--policy-dir", POLICY["dir"],
        "--policy-host", "127.0.0.1", "--policy-port", str(port), "--eval-num", str(job["episodes"]),
        "--env-cfg", env_cfg, "--seed", str(job["seed"]), "--env-gpu", str(lane[1]),
        "--ckpt", POLICY["ckpt"], "--action-type", POLICY["action"],
    ]  # fmt: skip
    for attempt in range(a.retries + 1):
        log_op(a.ops, job=rid, action="dispatch" if attempt == 0 else "rerun", lane=list(lane), attempt=attempt)
        with open(logs / f"{rid}.log", "a") as f:
            proc = subprocess.Popen(
                cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, start_new_session=True,
                env={**os.environ, "ROBODOJO_RUN_ID": rid},
            )  # fmt: skip
            start = time.time()
            while proc.poll() is None:
                time.sleep(60)
                if time.time() - max(start, newest_mtime(result_dir(job["task"], rid))) > a.stall_min * 60:
                    log_op(a.ops, job=rid, action="stall_kill", minutes=a.stall_min)
                    kill_group(proc)
                    break
        if proc.returncode == 0:
            break
    rdir = result_dir(job["task"], rid)
    return {"job": rid, "rc": proc.returncode, "dir": str(rdir or ""), "attempts": attempt + 1}


def run_lane(lane, port, plan, a, logs, results):
    for task, jobs in plan.items():
        # A server that dies while loading (another tenant's memory on a shared GPU) is restarted, like a job.
        for attempt in range(a.retries + 1):
            log = open(logs / f"server_{task}_{lane[0]}_{lane[1]}.log", "a" if attempt else "w")
            server = subprocess.Popen(
                [
                    "bash", "scripts/robodojo.sh", "server", "--policy-dir", POLICY["dir"], "--task", task,
                    "--ckpt", POLICY["ckpt"], "--policy-env", a.policy_env, "--action-type", POLICY["action"],
                    "--policy-gpu", str(lane[0]), "--policy-port", str(port), "--bind-host", "127.0.0.1",
                ],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )  # fmt: skip
            log_op(a.ops, job=f"server_{task}", action="dispatch", lane=list(lane), port=port, attempt=attempt)
            if wait_port(port, 900, server):
                break
            log_op(a.ops, job=f"server_{task}", action="server_exit" if server.poll() is not None else "server_timeout")
            kill_group(server)
            time.sleep(60)
        else:
            results.extend({"job": f"{task}:{j['seed']}", "rc": "no_server", "planned": j["episodes"]} for j in jobs)
            continue
        for job in jobs:
            results.append({**run_job(job, lane, port, a, logs), "planned": job["episodes"]})
        kill_group(server)
        log_op(a.ops, job=f"server_{task}", action="stopped")


def abandoned(log):
    """Layouts the engine gave up on as broken envs (PhysX), from a job log: unstable, recorded, not scored."""
    seeds = set()
    if log.exists():
        for m in BROKEN.finditer(log.read_text(errors="replace")):
            seeds.update(int(s) for s in m.group(1).split(",") if s.strip())
    return sorted(seeds)


def gate(results, logs):
    """G2: exit 0, and every planned episode either scored or abandoned by the engine as a broken env (a layout
    abandoned and then scored after a restart counts as scored)."""
    bad = []
    for r in results:
        f = Path(r["dir"]) / "_result.json" if r.get("dir") else None
        res = json.loads(f.read_text()) if f and f.exists() else {"eval_time": 0, "details": {}}
        r["eval_time"] = res["eval_time"]
        scored = {int(d["layout_id"]) for d in res["details"].values()}
        r["unstable"] = [s for s in abandoned(logs / f"{r['job']}.log") if s not in scored]
        if r["rc"] != 0 or r["eval_time"] + len(r["unstable"]) != r["planned"]:
            bad.append(r["job"])
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest")
    ap.add_argument("--run-id")
    ap.add_argument("--lanes", help="[host:]policy_gpu:env_gpu,... one lane each; host = an ssh name of a mirror")
    ap.add_argument("--tasks", default="", help="comma-separated: run only these tasks of the manifest (split mode)")
    ap.add_argument(
        "--remote-setup",
        default="source /root/miniconda3/bin/activate /root/miniconda3/envs/RoboDojo",
        help="shell run on a remote host before its runner (activates its sim env)",
    )
    ap.add_argument("--ops", required=True)
    ap.add_argument("--policy-env", default="/root/miniconda3/envs/openwam-bench")
    ap.add_argument("--ckpt", default=POLICY["ckpt"], help="model dir name under XPolicyLab/policy/OpenWAM/checkpoints")
    ap.add_argument("--assets", default=str(ROOT / "Assets"))
    ap.add_argument("--env1", default="", help="comma-separated tasks run with one parallel env")
    ap.add_argument("--stall-min", type=float, default=30)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--base-port", type=int, default=18600)
    ap.add_argument("--out")
    ap.add_argument("--regate", help="a previous run's g2.json: judge G2 again from its results, run nothing")
    a = ap.parse_args(argv)
    POLICY["ckpt"] = a.ckpt

    if a.regate:
        report = json.loads(Path(a.regate).read_text())
        results = [r for r in report["results"] if "planned" in r]
        bad = gate(results, ROOT / "logs" / report["run_id"])
        return finish(a, report["run_id"], results, bad)

    jobs = json.loads(Path(a.manifest).read_text())["jobs"]
    if a.tasks:
        jobs = [j for j in jobs if j["task"] in a.tasks.split(",")]
    env1 = set(filter(None, a.env1.split(",")))
    lanes = parse_lanes(a.lanes)
    for j in jobs:
        single = j["task"] in env1 or j.get("stage_wide_light")  # a Distant light reaches every env of the stage
        j["run_env_cfg"] = make_env1(j["env_cfg"], a.assets) if single else j["env_cfg"]
    plan = assign(jobs, lanes, env1)
    logs = ROOT / "logs" / a.run_id
    logs.mkdir(parents=True, exist_ok=True)
    Path(a.ops).parent.mkdir(parents=True, exist_ok=True)
    log_op(
        a.ops,
        job=a.run_id,
        action="start",
        plan={lane_name(lane): {t: len(tj) for t, tj in p.items()} for lane, p in plan.items()},
    )

    results = []
    remote = defaultdict(list)
    threads = []
    for i, lane in enumerate(lanes):
        if lane[0] is None:
            args = (lane[1:], a.base_port + i, plan[lane], a, logs, results)
            threads.append(threading.Thread(target=run_lane, args=args))
        else:
            remote[lane[0]].append(lane)
    for host, host_lanes in remote.items():
        mine = [j for lane in host_lanes for tj in plan[lane].values() for j in tj]
        threads.append(threading.Thread(target=run_remote, args=(host, host_lanes, mine, a, logs, results)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return finish(a, a.run_id, results, gate(results, logs))


def finish(a, run_id, results, bad):
    unstable = {r["job"]: r["unstable"] for r in results if r.get("unstable")}
    report = {
        "run_id": run_id, "jobs": len(results), "failed": bad, "passed": not bad, "unstable": unstable,
        "results": results,
    }  # fmt: skip
    log_op(a.ops, job=run_id, action="end", passed=not bad, failed=bad, unstable=unstable)
    Path(a.out or ROOT / "logs" / run_id / "g2.json").write_text(json.dumps(report, indent=1) + "\n")
    print(f"G2 {'passed' if not bad else 'failed'}: {len(results)} jobs, failed {bad}, unstable {unstable}")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
