import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rsi_exam_run


def jobs_of(plan):
    return sorted(j["id"] for p in plan.values() for tj in p.values() for j in tj)


def test_assign_runs_every_job_once_and_splits_a_long_task():
    jobs = [{"task": "fold_clothes", "episodes": 6}] * 4 + [{"task": "stack_bowls", "episodes": 2}] * 6
    jobs += [{"task": "push_T", "episodes": 10}]
    jobs = [{**j, "id": i} for i, j in enumerate(jobs)]
    plan = rsi_exam_run.assign(jobs, [(0, 3), (1, 4)], env1={"fold_clothes"})
    assert jobs_of(plan) == list(range(len(jobs)))
    assert all("fold_clothes" in p for p in plan.values())  # 4 starts + 24 single-env batches: split over both
    for p in plan.values():
        assert all(len({j["task"] for j in tj} | {t}) == 1 for t, tj in p.items())


def test_gate_needs_exit_zero_and_every_planned_episode(tmp_path):
    for name, n in (("a", 3), ("b", 2)):
        (tmp_path / name).mkdir()
        details = {str(i): {"layout_id": i + 1, "score": 1.0} for i in range(n)}
        (tmp_path / name / "_result.json").write_text(json.dumps({"eval_time": n, "details": details}))
    results = [
        {"job": "a", "rc": 0, "dir": str(tmp_path / "a"), "planned": 3},
        {"job": "b", "rc": 0, "dir": str(tmp_path / "b"), "planned": 3},
        {"job": "c", "rc": -9, "dir": "", "planned": 1},
        {"job": "d", "rc": 0, "dir": str(tmp_path / "b"), "planned": 3},
    ]
    log = "[PhysX] broken envs=[{0}] -> abandon seeds=[{0}]; refill from queue=[]\n"
    (tmp_path / "d.log").write_text(log.format(0) + log.format(1))
    assert rsi_exam_run.gate(results, tmp_path) == ["b", "c"]
    assert results[3]["unstable"] == [0]  # 1 was abandoned, then scored after a restart


def test_parse_lanes_and_plan_over_hosts():
    lanes = rsi_exam_run.parse_lanes("0:4,1:5,5090-6:0:1")
    assert lanes == [(None, 0, 4), (None, 1, 5), ("5090-6", 0, 1)]
    assert [rsi_exam_run.lane_name(lane) for lane in lanes] == ["0:4", "1:5", "5090-6:0:1"]
    jobs = [{"task": t, "episodes": 1, "id": i} for i, t in enumerate("abcc")]
    plan = rsi_exam_run.assign(jobs, lanes, env1=set())
    assert jobs_of(plan) == [0, 1, 2, 3]
    assert all(plan.values())


def test_remote_cmd_runs_the_hosts_manifest_on_its_lanes():
    a = argparse.Namespace(
        policy_env="/env", ckpt="M_1", env1="fold_clothes", stall_min=30, retries=3, base_port=18600,
        remote_setup="source act",
    )  # fmt: skip
    cmd = rsi_exam_run.remote_cmd("5090-6", [("5090-6", 0, 1), ("5090-6", 2, 3)], "exam_r2", a)
    assert cmd[:-1] == ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=60", "5090-6"]
    script = cmd[-1]
    assert script.startswith(f"cd {rsi_exam_run.ROOT} && source act && ")
    logs = "logs/exam_r2"
    for part in (
        "'--lanes' '0:1,2:3'", "'--ops' '/dev/stdout'", "'--ckpt' 'M_1'",
        f"'--manifest' '{logs}/manifest_5090-6.json'", f"'--out' '{logs}/g2_5090-6.json'",
    ):  # fmt: skip
        assert part in script


@pytest.mark.skipif(not shutil.which("rsync"), reason="needs rsync")
def test_run_lane_restarts_a_server_that_dies_while_loading(tmp_path, monkeypatch):
    class Server:
        started = 0

        def __init__(self, *args, **kwargs):
            Server.started += 1
            self.alive = Server.started == 2

        def poll(self):
            return None if self.alive else 1

    monkeypatch.setattr(rsi_exam_run.subprocess, "Popen", Server)
    monkeypatch.setattr(rsi_exam_run, "wait_port", lambda port, timeout, proc: proc.poll() is None)
    monkeypatch.setattr(rsi_exam_run, "kill_group", lambda proc: None)
    monkeypatch.setattr(rsi_exam_run, "run_job", lambda job, lane, port, a, logs: {"job": job["id"], "rc": 0})
    monkeypatch.setattr(rsi_exam_run.time, "sleep", lambda s: None)
    a = argparse.Namespace(ops=tmp_path / "ops.jsonl", policy_env="env", retries=1)
    results = []
    rsi_exam_run.run_lane((0, 1), 18600, {"t": [{"id": "j", "episodes": 2}]}, a, tmp_path, results)
    assert Server.started == 2 and results == [{"job": "j", "rc": 0, "planned": 2}]
    a.retries, Server.started, results = 0, 0, []
    rsi_exam_run.run_lane((0, 1), 18600, {"t": [{"id": "j", "seed": 5, "episodes": 2}]}, a, tmp_path, results)
    assert results == [{"job": "t:5", "rc": "no_server", "planned": 2}]


def test_pull_copies_only_the_run_ids_result_dirs(tmp_path, monkeypatch):
    src, dst = tmp_path / "src", tmp_path / "dst"
    for rid in ("exam_r2_stack_bowls_arx_x5_9000", "exam_r20_stack_bowls_arx_x5_9000", "sealed_m1_stack_bowls_x_9"):
        d = src / "eval_result/RoboDojo/stack_bowls/OpenWAM/arx_x5/9000_ckpt_name=M_1,action_type=ee" / rid
        d.mkdir(parents=True)
        (d / "_result.json").write_text("{}")
    (src / "logs/exam_r2").mkdir(parents=True)
    (src / "logs/exam_r2/job.log").write_text("x")
    monkeypatch.setattr(rsi_exam_run, "ROOT", dst)
    for cmd in rsi_exam_run.pull_cmds("host", "exam_r2"):
        cmd = [c.replace(f"host:{dst}", str(src)) for c in cmd]
        (Path(cmd[-1])).mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, check=True)
    got = sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file())
    assert got == [
        "eval_result/RoboDojo/stack_bowls/OpenWAM/arx_x5/9000_ckpt_name=M_1,action_type=ee/"
        "exam_r2_stack_bowls_arx_x5_9000/_result.json",
        "logs/exam_r2/job.log",
    ]
