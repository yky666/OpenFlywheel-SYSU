"""Explicitly authorized GPU-0 single-job sharing, with a free-memory guard."""

import argparse
from dataclasses import asdict
import os
import signal
import subprocess
import sys
import time

from scripts.dexhands.bench import campaign
from scripts.dexhands.bench.idle_gpu_runner import acquire_lease, bound_environment, snapshot, write_status


def eligible(card):
    return card.index == 0 and card.total_mib - card.used_mib >= 11000 and card.utilization <= 10
def actual_free_mib():
    return int(
        subprocess.check_output(
            ["nvidia-smi", "--id=0", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], text=True, timeout=10
        ).strip()
    )


def eligible(card, free_mib):
    return card.index == 0 and free_mib >= 11000 and card.utilization <= 10


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    args = parser.parse_args()
    campaign.check_contract_receipt()
    root = campaign.RUN
    status = root / "queues" / (args.case + ".json")
    state = dict(
        owner=os.getpid(),
        status="waiting_shared_gpu0",
        authorized_sharing=True,
        gpu=0,
        task_success=None,
        free_memory_stop_mib=4096,
        minimum_start_free_mib=11000,
    )
    child = lease = log = None
    stop = False

    def interrupted(signum, frame):
        nonlocal stop
        stop = True

    for sig in [signal.SIGINT, signal.SIGTERM]:
        signal.signal(sig, interrupted)
    try:
        count = 0
        while not stop:
            cards, occupied = snapshot()
            card = next(c for c in cards if c.index == 0)
            state["resource_sample"] = asdict(card)
            count = count + 1 if eligible(card) else 0
            count = count + 1 if eligible(card, actual_free_mib()) else 0
            write_status(status, state)
            if count >= 3:
                lease = acquire_lease(campaign.BASE / "runs/gpu-leases", card)
                if lease is not None:
                    fresh = next(c for c in snapshot()[0] if c.index == 0)
                    if eligible(fresh, actual_free_mib()):
                        break
                    lease.close()
                    lease = None
                    count = 0
            time.sleep(5)
        if stop:
            return 130
        campaign.check_contract_receipt()
        log = status.with_suffix(".job.log").open("a")
        environment = bound_environment(card)
        environment["ROBODOJO_GPU_LEASE_FD"] = str(lease.fileno())
        child = subprocess.Popen(
            [sys.executable, "-u", "scripts/dexhands/bench/campaign.py", "one", "--case", args.case],
            cwd=campaign.ROOT,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            pass_fds=(lease.fileno(),),
        )
        state.update(status="running_job", child_pid=child.pid, gpu_uuid=card.uuid)
        minimum = actual_free_mib()
        started = time.monotonic()
        while child.poll() is None and not stop:
            fresh = next(c for c in snapshot()[0] if c.index == 0)
            free = actual_free_mib()
            minimum = min(minimum, free)
            state.update(
                resource_sample=asdict(fresh),
                minimum_observed_free_mib=minimum,
                job_elapsed_seconds=round(time.monotonic() - started),
            )
            if free < 4096:
                state["stop_reason"] = "shared_gpu_free_memory_below_4096_mib"
                stop = True
            write_status(status, state)
            time.sleep(2)
        if stop and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
        rc = child.wait()
        state.update(
            status="interrupted" if stop else "command_succeeded" if rc == 0 else "command_failed", returncode=rc
        )
        write_status(status, state)
        return 130 if stop else rc
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            child.wait(timeout=20)
        if lease is not None:
            lease.close()
        if log is not None:
            log.close()


if __name__ == "__main__":
    sys.exit(main())
