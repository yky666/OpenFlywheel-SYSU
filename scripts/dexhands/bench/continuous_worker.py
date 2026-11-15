"""Drain real pending trials while a separately owned GPU reservation persists.

A single lease stays held across episode boundaries. No foreign job is signalled.
The reservation is started explicitly by the operator, with a bounded TTL.
"""

import argparse
import fcntl
import importlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from scripts.dexhands.bench import campaign
from scripts.dexhands.bench.idle_gpu_runner import acquire_lease, bound_environment, snapshot, write_status


def next_cases(root):
    manifest = json.loads((root / "manifest.json").read_text())
    return [
        case
        for case in manifest["cases"]
        if case.get("runtime_admitted", case["task"] == "g1d_pour_beans_cup_to_cup")
        and not case.get("dispatch_paused", False)
        and case.get("status") == "ready"
        and not (root / "episodes" / case["id"]).exists()
    ]


def stop_waiter(status, case_id):
    if not status.exists():
        return
    state = json.loads(status.read_text())
    if state.get("status") not in {"waiting_idle_gpu", "interrupted"}:
        raise RuntimeError("Case is not an unstarted waiter: " + case_id)
    process = Path("/proc") / str(state.get("owner", 0))
    if process.exists():
        command = (process / "cmdline").read_bytes().replace(b"\0", b" ").decode()
        if process.stat().st_uid != os.getuid() or "idle_gpu_runner.py" not in command or case_id not in command:
            raise RuntimeError("Unexpected process owns the case")
        os.kill(int(state["owner"]), signal.SIGTERM)
        for _ in range(50):
            if not process.exists() or ") Z " in (process / "stat").read_text():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Waiter has not stopped")


def reservation_ready(root, gpu):
    path = root / "card_holds" / ("gpu" + str(gpu) + ".json")
    if not path.exists():
        return False
    state = json.loads(path.read_text())
    if state.get("uid") != os.getuid() or state.get("phase") != "held":
        return False
    process = Path("/proc") / str(state.get("pid", 0))
    try:
        ticks = (process / "stat").read_text().rsplit(")", 1)[1].split()[19]
        return process.stat().st_uid == os.getuid() and ticks == state["start_ticks"]
    except FileNotFoundError:
        return False


def source_admitted():
    # Refresh the source list only between trials; running children stay frozen.
    importlib.reload(campaign)
    try:
        campaign.check_contract_receipt()
        return True
    except (FileNotFoundError, RuntimeError):
        return False


def trial_free_memory_floor(episode):
    trace = Path(episode) / "native_grasp_measurements.jsonl.gz"
    initialized = trace.exists() and trace.stat().st_size > 100
    return 2048 if initialized else 512


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gpu", type=int, required=True)
    parser.add_argument("--ttl", type=int, default=21600)
    parser.add_argument("--tasks", default="")
    parser.add_argument("--models", default="")
    args = parser.parse_args()
    root = campaign.RUN
    status = root / "card_holds" / ("worker" + str(args.gpu) + ".json")
    card = next(card for card in snapshot()[0] if card.index == args.gpu)
    lease = None
    deadline = time.monotonic() + args.ttl
    while time.monotonic() < deadline:
        if not reservation_ready(root, args.gpu):
            write_status(status, dict(status="waiting_for_continuity_reservation", gpu=args.gpu, owner=os.getpid()))
            time.sleep(2)
            continue
        lease = acquire_lease(campaign.BASE / "runs/gpu-leases", card)
        if lease is not None:
            break
        time.sleep(1)
    if lease is None:
        return 75
    with lease:
        while time.monotonic() < deadline:
            write_status(status, dict(status="waiting_for_queued_trials", gpu=args.gpu, owner=os.getpid()))
            tasks = args.tasks.split(",") if args.tasks else []
            models = {"g1d_wuji_hand2_2": 0, "g1d_wuji_hand2_1": 1, "g1d_sharpa_wave": 2}
            cases = sorted(
                next_cases(root),
                key=lambda case: (models.get(case["embodiment"], 99), case.get("lane_order", 0), case["id"]),
            )
            allowed_models = set(args.models.split(",")) if args.models else set()
            for case in cases:
                if allowed_models and case["embodiment"] not in allowed_models:
                    continue
                if tasks and case["task"] not in tasks:
                    continue
                if not reservation_ready(root, args.gpu):
                    break
                lock_dir = root / "case-leases"
                lock_dir.mkdir(exist_ok=True)
                with (lock_dir / (case["id"] + ".lock")).open("a+") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        continue
                    if (root / "episodes" / case["id"]).exists():
                        continue
                    # Real free memory includes the continuity reservation.
                    free = int(
                        subprocess.check_output(
                            [
                                "nvidia-smi",
                                "--id=" + str(args.gpu),
                                "--query-gpu=memory.free",
                                "--format=csv,noheader,nounits",
                            ],
                            text=True,
                        ).strip()
                    )
                    if free < 8000:
                        break
                    if not source_admitted():
                        write_status(
                            status,
                            dict(
                                status="waiting_for_source_admission", gpu=args.gpu, owner=os.getpid(), case=case["id"]
                            ),
                        )
                        break
                    state_path = root / "queues" / (case["id"] + ".json")
                    try:
                        stop_waiter(state_path, case["id"])
                    except RuntimeError as exc:
                        # A requeue can race the previous terminal queue write.
                        # Keep the lane alive without signalling an unexpected owner.
                        write_status(
                            status,
                            dict(
                                status="waiting_for_case_queue",
                                gpu=args.gpu,
                                owner=os.getpid(),
                                case=case["id"],
                                reason=str(exc),
                            ),
                        )
                        continue
                    env = bound_environment(card)
                    env["ROBODOJO_GPU_LEASE_FD"] = str(lease.fileno())
                    with state_path.with_suffix(".job.log").open("a") as log:
                        log.seek(0, os.SEEK_END)
                        log_start_offset = log.tell()
                        child = subprocess.Popen(
                            [sys.executable, "-u", "scripts/dexhands/bench/campaign.py", "one", "--case", case["id"]],
                            cwd=campaign.ROOT,
                            env=env,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                            pass_fds=(lease.fileno(),),
                            start_new_session=True,
                        )
                        state = dict(
                            status="running_job",
                            owner=os.getpid(),
                            child_pid=child.pid,
                            gpu=args.gpu,
                            continuity_reserved=True,
                            log_start_offset=log_start_offset,
                            task_success=None,
                        )
                        write_status(state_path, state)
                        write_status(status, state | dict(case=case["id"]))
                        while child.poll() is None:
                            remaining = int(
                                subprocess.check_output(
                                    [
                                        "nvidia-smi",
                                        "--id=" + str(args.gpu),
                                        "--query-gpu=memory.free",
                                        "--format=csv,noheader,nounits",
                                    ],
                                    text=True,
                                ).strip()
                            )
                            floor = trial_free_memory_floor(root / "episodes" / case["id"])
                            if remaining < floor:
                                # Model import has a temporary memory peak before
                                # recording starts. Keep its separate startup floor.
                                os.killpg(child.pid, signal.SIGTERM)
                                state["stop_reason"] = "trial_free_memory_below_" + str(floor) + "_mib"
                                break
                            time.sleep(2)
                        rc = child.wait()
                    write_status(
                        state_path,
                        state | dict(status="command_succeeded" if rc == 0 else "command_failed", returncode=rc),
                    )
                    campaign.refresh()
            time.sleep(2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
