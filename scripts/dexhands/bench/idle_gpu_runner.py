"""Claim an idle Linux NVIDIA GPU and run one real job while holding its lease.

Example: python scripts/internal/idle_gpu_runner.py --status /run/job.json --
python worker.py --device cuda:{gpu} --device_id {gpu}

Leases coordinate cooperating launchers; nvidia-smi is rechecked after locking.
No shell, dummy allocations, or signals to other users' processes are used.
"""

import argparse
import csv
from dataclasses import asdict, dataclass
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time


@dataclass(frozen=True)
class GPU:
    index: int
    uuid: str
    used_mib: int
    total_mib: int
    utilization: int


def parse_gpus(output):
    result = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        if len(row) != 5:
            raise ValueError("Unexpected nvidia-smi GPU columns")
        try:
            index, used, total, utilization = map(int, (row[0], row[2], row[3], row[4]))
        except ValueError:
            continue  # Unsupported/unknown metrics cannot qualify this card.
        uuid = row[1].strip()
        if not re.fullmatch(r"GPU-[A-Za-z0-9-]+", uuid):
            raise ValueError("Invalid GPU UUID")
        if min(index, used, utilization) < 0 or total < used or utilization > 100:
            raise ValueError("Invalid GPU metrics")
        result.append(GPU(index, uuid, used, total, utilization))
    return result


def snapshot():
    def query(fields):
        return subprocess.check_output(["nvidia-smi", fields, "--format=csv,noheader,nounits"], text=True, timeout=15)

    cards = parse_gpus(query("--query-gpu=index,uuid,memory.used,memory.total,utilization.gpu"))
    occupied = set()
    for row in csv.reader(query("--query-compute-apps=gpu_uuid,pid").splitlines(), skipinitialspace=True):
        if len(row) != 2 or not re.fullmatch(r"GPU-[A-Za-z0-9-]+", row[0].strip()):
            raise ValueError("Unknown GPU process occupancy")
        int(row[1])
        occupied.add(row[0].strip())
    return cards, occupied


def is_idle(card, occupied, max_used, min_free, max_utilization):
    return (
        card.uuid not in occupied
        and card.used_mib <= max_used
        and card.total_mib - card.used_mib >= min_free
        and card.utilization <= max_utilization
    )


def acquire_lease(directory, card):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stream = (directory / (card.uuid + ".lock")).open("a+")
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        stream.close()
        return None
    return stream


def bind_command(command, card):
    return [arg.replace("{gpu}", str(card.index)).replace("{uuid}", card.uuid) for arg in command]


def bound_environment(card):
    env = os.environ.copy()
    env.update(
        ROBODOJO_GPU_INDEX=str(card.index),
        ROBODOJO_GPU_UUID=card.uuid,
        # Keep physical indices aligned with Isaac's Vulkan/renderer index.
        CUDA_VISIBLE_DEVICES=",".join(map(str, range(card.index + 1))),
    )
    return env


def write_status(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    value["updated_at"] = datetime.datetime.now(datetime.UTC).isoformat()
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpus", default="0,1,2,3,4,5,6,7")
    parser.add_argument("--status", required=True)
    parser.add_argument("--lease-dir", default="/data/robodojo-runs/gpu-leases")
    parser.add_argument("--cwd")
    parser.add_argument("--log")
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--idle-samples", type=int, default=3)
    parser.add_argument("--max-used-mib", type=int, default=512)
    parser.add_argument("--min-free-mib", type=int, default=10000)
    parser.add_argument("--max-utilization", type=int, default=5)
    parser.add_argument("--wait-timeout", type=float, default=0, help="Seconds; 0 waits until a card is idle")
    parser.add_argument("--job-timeout", type=float, default=21600)
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command and not args.probe_only:
        parser.error("A real job command is required")
    if (
        args.interval < 1
        or args.idle_samples < 1
        or min(args.max_used_mib, args.min_free_mib, args.wait_timeout, args.job_timeout) < 0
        or not 0 <= args.max_utilization <= 100
    ):
        parser.error("Invalid resource limits")
    indices = {int(i) for i in args.gpus.split(",")}
    if not indices or min(indices) < 0:
        parser.error("Invalid GPU indices")
    state = dict(owner=os.getpid(), status="waiting_idle_gpu", command=command, task_success=None)
    stop = False

    def interrupted(signum, frame):
        nonlocal stop
        stop = True

    old_handlers = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    for sig in old_handlers:
        signal.signal(sig, interrupted)
    since = time.monotonic()
    counts = {}
    lease = child = log = None
    try:
        while not stop:
            cards, occupied = snapshot()
            candidates = [c for c in cards if c.index in indices]
            idle = [
                c
                for c in candidates
                if is_idle(c, occupied, args.max_used_mib, args.min_free_mib, args.max_utilization)
            ]
            idle_ids = {c.uuid for c in idle}
            counts = {c.uuid: counts.get(c.uuid, 0) + 1 if c.uuid in idle_ids else 0 for c in candidates}
            state.update(
                waited_seconds=round(time.monotonic() - since),
                gpus=[
                    dict(asdict(c), has_compute_process=c.uuid in occupied, idle_samples=counts[c.uuid])
                    for c in candidates
                ],
            )
            write_status(args.status, state)
            if args.probe_only:
                state.update(status="probe_only", idle_gpu_indices=[c.index for c in idle])
                write_status(args.status, state)
                return 0
            for card in idle:
                if counts[card.uuid] < args.idle_samples:
                    continue
                lease = acquire_lease(args.lease_dir, card)
                if lease is None:
                    continue
                fresh, processes = snapshot()
                current = next((c for c in fresh if c.uuid == card.uuid and c.index == card.index), None)
                if current is None or not is_idle(
                    current, processes, args.max_used_mib, args.min_free_mib, args.max_utilization
                ):
                    lease.close()
                    lease = None
                    counts[card.uuid] = 0
                    continue
                if stop:
                    lease.close()
                    lease = None
                    break
                actual_command = bind_command(command, card)
                state.update(status="starting_job", gpu=card.index, gpu_uuid=card.uuid, actual_command=actual_command)
                write_status(args.status, state)
                if args.log:
                    log = Path(args.log).open("a")
                env = bound_environment(card)
                env["ROBODOJO_GPU_LEASE_FD"] = str(lease.fileno())
                child = subprocess.Popen(
                    actual_command,
                    cwd=args.cwd,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT if log else None,
                    start_new_session=True,
                    pass_fds=(lease.fileno(),),
                )
                state.update(status="running_job", child_pid=child.pid)
                lease.seek(0)
                lease.truncate()
                json.dump(state, lease)
                lease.flush()
                started = time.monotonic()
                while child.poll() is None and not stop:
                    state["job_elapsed_seconds"] = round(time.monotonic() - started)
                    write_status(args.status, state)
                    if args.job_timeout and time.monotonic() - started >= args.job_timeout:
                        state["stop_reason"] = "job_timeout"
                        stop = True
                        break
                    time.sleep(1)
                if stop and child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                    try:
                        child.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
                rc = child.wait()
                state.update(
                    status="interrupted" if stop else "command_succeeded" if rc == 0 else "command_failed",
                    returncode=rc,
                )
                write_status(args.status, state)
                return 130 if stop else rc if rc >= 0 else 128 - rc
            if args.wait_timeout and time.monotonic() - since >= args.wait_timeout:
                state.update(status="resource_wait_timeout")
                write_status(args.status, state)
                return 75
            # Small increments let a stopped waiter exit promptly without touching a GPU.
            until = time.monotonic() + args.interval
            while not stop and time.monotonic() < until:
                time.sleep(min(1, max(0, until - time.monotonic())))
        state.update(status="interrupted")
        write_status(args.status, state)
        return 130
    except Exception as exc:
        state.update(status="scheduler_error", error=repr(exc))
        write_status(args.status, state)
        raise
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            child.wait(timeout=20)
        if lease is not None:
            lease.close()
        if log is not None:
            log.close()
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit(main())
