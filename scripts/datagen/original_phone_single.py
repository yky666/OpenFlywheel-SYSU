"""Freeze and run exactly one original Shenzhen-lab phone-box demonstration.

Run from the dedicated worktree after staging its new task/plugin/expert files.
--prepare-only freezes code/assets/inputs and writes commands without starting Isaac.
The execution path collects layout 0 once, then exports, audits, replays and makes
the three-view review video. Any rejected sample or failed check stops the chain.
"""

import argparse
from collections import deque
from datetime import UTC, datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import threading
import time
import uuid

SOURCE = Path(__file__).resolve().parents[2]
MAIN = Path("/root/RoboDojo")
DEFAULT_RUN = Path("/data/robodojo-runs/phone-original-shenzhen-lab-single-20261029-v1")
SIM_PYTHON = "/root/miniconda3/envs/RoboDojo/bin/python"
EXPORT_PYTHON = "/root/miniconda3/envs/robodojo-lerobot/bin/python"
TASK = "g1d_put_phone_into_the_box"
ENV_CFG = "g1d_shenzhen_lab"
DATASET = "g1d_phone_original_shenzhen_lab_single_20261029_v1"
PREVIEW = Path("/data/robodojo-runs/make_phone_preview_20261029.py")
DEPENDENCIES = Path("/root/robodojo-pro_benchmark/runtime")
DEPENDENCY_ENTRIES = (
    "XPolicyLab/scripts/transform_lerobot_v30_format.py",
    "XPolicyLab/utils/process_data.py",
    "XPolicyLab/utils/data_loader.py",
    "third_party/IsaacLab/source/isaaclab/isaaclab/__init__.py",
    "third_party/curobo/curobo/__init__.py",
)
FROZEN_PROFILE = (
    "env/robot_manager/robot_config/g1d.py",
    "env/robot_manager/robot_class/g1d.py",
    "env_cfg/g1d_shenzhen_lab.yml",
    "env_cfg/robot/g1d_shenzhen_lab.yml",
    "env_cfg/camera/g1d_camera.yml",
    "env_cfg/camera/template.py",
    "env_cfg/sim/g1d_sim_config.yml",
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def now():
    return datetime.now(UTC).isoformat()


def save(path, value):
    path = Path(path)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def git(*args):
    return subprocess.check_output(["git", "-C", str(SOURCE), *args])


def tracked_files():
    rows = []
    for raw in git("ls-files", "--stage", "-z").split(b"\0"):
        if not raw:
            continue
        info, name = raw.decode().split("\t", 1)
        if info.split()[0] == "160000" or Path(name).parts[0] in ("XPolicyLab", "third_party", "Assets"):
            continue
        rows.append(name)
    return sorted(set(rows))


def dependency_manifest(root):
    root = root.resolve(strict=True)
    for name in DEPENDENCY_ENTRIES:
        if not (root / name).is_file():
            raise FileNotFoundError(f"Existing dependency entrypoint missing: {root / name}")
    libraries = {}
    for name in ("XPolicyLab", "third_party/IsaacLab", "third_party/curobo"):
        path = (root / name).resolve(strict=True)
        result = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True)
        expected = git("ls-tree", "HEAD", name).decode().strip().split()
        libraries[name] = {
            "path": str(path),
            "git_commit": result.stdout.strip() if result.returncode == 0 else None,
            "git_metadata_available": result.returncode == 0,
            "source_repo_gitlink": expected[2] if len(expected) >= 3 else None,
        }
    return {
        "root": str(root),
        "scope": "Existing XPolicyLab and third_party only; no benchmark env/task/robot/scene source is copied",
        "libraries": libraries,
        "entrypoint_sha256": {name: sha(root / name) for name in DEPENDENCY_ENTRIES},
    }


def prepare(run, seed, dependencies):
    runtime = run / "runtime"
    assets = run / "Assets"
    if not assets.is_dir():
        raise FileNotFoundError(f"Private asset overlay missing: {assets}")
    layout = assets / "Eval_Layout/RoboDojo" / ENV_CFG / str(seed) / f"{TASK}_0.json"
    if not layout.is_file():
        raise FileNotFoundError(f"Provide exactly layout 0 here: {layout}")
    split = json.loads((layout.parent / "split.json").read_text())
    if split.get("split") != "train":
        raise ValueError("The private layout must be marked train")
    request = json.loads((run / "request.json").read_text())
    if request.get("bulk_allowed") is not False or request.get("allowed_successful_episodes") != 1:
        raise ValueError("request.json must explicitly authorize one successful episode and disable bulk")
    if request.get("task") != TASK or request.get("env_cfg") != ENV_CFG:
        raise ValueError("Request task or original environment differs")
    files = tracked_files()
    required = {
        f"task/RoboDojo/config/{TASK}.yml",
        f"task/RoboDojo/tasks/{TASK}.py",
        f"scripts/datagen/plugins/{TASK}.py",
        "scripts/datagen/original_phone_single.py",
    }
    if missing := required.difference(files):
        raise ValueError(f"Stage the new implementation before freezing: {sorted(missing)}")
    profile = {}
    for name in FROZEN_PROFILE:
        if sha(SOURCE / name) != sha(MAIN / name):
            raise ValueError(f"Original robot/camera/sim profile was changed: {name}")
        profile[name] = sha(SOURCE / name)
    inputs = ["request.json", "user_platform_prompt.txt", "registration.json", "instructions.json"]
    for name in inputs:
        if not (run / name).is_file():
            raise FileNotFoundError(run / name)
    if not PREVIEW.is_file():
        raise FileNotFoundError(PREVIEW)
    dependency = dependency_manifest(dependencies)
    signature = {
        "source": str(SOURCE),
        "revision": {"commit": git("rev-parse", "HEAD").decode().strip(), "dirty": bool(git("status", "--porcelain"))},
        "tracked_source_sha256": {name: sha(SOURCE / name) for name in files},
        "original_profile_sha256": profile,
        "inputs_sha256": {name: sha(run / name) for name in inputs},
        "layout": str(layout),
        "layout_sha256": sha(layout),
        "layout_seed": seed,
        "target_episodes": 1,
        "bulk_allowed": False,
        "dependencies": dependency,
        "preview_tool_sha256": sha(PREVIEW),
    }
    manifest = run / "runtime_manifest.json"
    if runtime.exists():
        old = json.loads(manifest.read_text())
        if old != signature:
            raise ValueError("Prepared runtime source/input/layout changed; use a fresh run root")
        for name, value in old["tracked_source_sha256"].items():
            if sha(runtime / name) != value:
                raise ValueError(f"Prepared runtime changed: {name}")
        return runtime, signature
    runtime.mkdir()
    for name in files:
        src, dst = SOURCE / name, runtime / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst, follow_symlinks=False)
    for name in ("XPolicyLab", "third_party"):
        src = Path(dependency["root"]) / name
        (runtime / name).symlink_to(src, target_is_directory=True)
    (runtime / "Assets").symlink_to(assets, target_is_directory=True)
    provenance = runtime / "input_provenance"
    provenance.mkdir()
    for name in inputs:
        shutil.copy2(run / name, provenance / name)
    # Tasks read their registered instruction templates from the usual location.
    registered = runtime / "real2sim/tasks" / TASK
    registered.mkdir(parents=True, exist_ok=True)
    for name in ("registration.json", "instructions.json"):
        shutil.copy2(run / name, registered / name)
    preview = runtime / "scripts/datagen/original_phone_preview.py"
    shutil.copy2(PREVIEW, preview)
    save(manifest, signature)
    return runtime, signature


def gpu_snapshot():
    try:
        value = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=8,
            check=True,
        )
        return value.stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError) as exc:
        return {"unavailable": str(exc)}


class Runner:
    def __init__(self, run, runtime, signature, gpu):
        self.run, self.runtime = run, runtime
        self.start = time.monotonic()
        self.status = {"task": TASK, "env_cfg": ENV_CFG, "target_episodes": 1, "bulk_allowed": False, "stages": []}
        self.env = os.environ.copy()
        self.env.update(
            PYTHONPATH=os.pathsep.join(
                map(
                    str,
                    [
                        runtime,
                        runtime / "XPolicyLab",
                        *[
                            runtime / "third_party/IsaacLab/source" / name
                            for name in (
                                "isaaclab",
                                "isaaclab_assets",
                                "isaaclab_tasks",
                                "isaaclab_rl",
                                "isaaclab_mimic",
                                "isaaclab_contrib",
                            )
                        ],
                        runtime / "third_party/curobo",
                    ],
                )
            ),
            CUDA_VISIBLE_DEVICES=",".join(map(str, range(gpu + 1))),
            ROBODOJO_REVISION=json.dumps(signature["revision"]),
            PYTHONUNBUFFERED="1",
            EVAL_NUM="1",
            OMNI_KIT_ACCEPT_EULA="YES",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
        )
        save(
            run / "environment.json",
            {
                name: self.env[name]
                for name in (
                    "OMNI_KIT_ACCEPT_EULA",
                    "OMP_NUM_THREADS",
                    "OPENBLAS_NUM_THREADS",
                    "MKL_NUM_THREADS",
                    "PYTHONPATH",
                    "CUDA_VISIBLE_DEVICES",
                )
            },
        )

    def update(self, **values):
        self.status.update(values, updated_at=now(), wall_seconds=round(time.monotonic() - self.start, 3))
        save(self.run / "status.json", self.status)

    def stage(self, name, command, timeout):
        log = self.run / f"{name}.log"
        if log.exists():
            raise FileExistsError(f"No automatic retry or overwrite: {log}")
        stage_start = time.monotonic()
        self.update(phase=name, command=command, log=str(log), phase_timeout_seconds=timeout)
        env = self.env | {"ROBODOJO_RUN_ID": f"phone_original_single_{name}_{uuid.uuid4().hex[:10]}"}
        tail = deque(maxlen=12)
        tail_lock = threading.Lock()
        child = subprocess.Popen(
            command,
            cwd=self.runtime,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
            start_new_session=True,
        )

        def drain():
            with log.open("w", buffering=1) as out:
                for line in child.stdout:
                    out.write(line)
                    with tail_lock:
                        tail.append(line.rstrip())
                out.flush()
                os.fsync(out.fileno())

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        failure = None
        try:
            while child.poll() is None:
                elapsed = time.monotonic() - stage_start
                if elapsed > timeout:
                    raise TimeoutError(f"{name} exceeded {timeout}s wall time")
                with tail_lock:
                    log_tail = list(tail)
                self.update(pid=child.pid, phase_wall_seconds=round(elapsed, 3), gpu=gpu_snapshot(), log_tail=log_tail)
                time.sleep(3)
        except BaseException as exc:
            failure = repr(exc)
            raise
        finally:
            # Each stage owns one process group. Only this group's descendants are stopped.
            # Also clean up on an apparent normal exit: a renderer must not survive its parent.
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=10)
            reader.join(timeout=5)
            with tail_lock:
                log_tail = list(tail)
            result = {
                "phase": name,
                "returncode": child.returncode,
                "wall_seconds": round(time.monotonic() - stage_start, 3),
                "timeout_seconds": timeout,
                "error": failure,
                "log": str(log),
            }
            self.status["stages"].append(result)
            self.update(pid=None, log_tail=log_tail)
        if child.returncode:
            raise RuntimeError(f"{name} failed ({child.returncode}); see {log}")


def validate_raw(raw):
    quality = json.loads(raw.with_suffix(".json").read_text())
    expected = {"task": TASK, "env_cfg": ENV_CFG, "fps": 30, "accepted": True, "layout_id": 0}
    if any(quality.get(k) != value for k, value in expected.items()):
        raise ValueError(f"Single sample rejected or wrong contract: {quality}")
    if sorted(quality["cameras"]) != ["cam_head", "cam_left_wrist", "cam_right_wrist"]:
        raise ValueError("Wrong three RGB cameras")
    if not raw.is_file() or quality["frames"] < quality["hold_frames"]:
        raise ValueError("Incomplete raw episode")
    return quality


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--seed", type=int, default=46000)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--dependencies-root", type=Path, default=DEPENDENCIES)
    parser.add_argument("--collect-timeout", type=int, default=1200)
    parser.add_argument("--export-timeout", type=int, default=600)
    parser.add_argument("--audit-timeout", type=int, default=300)
    parser.add_argument("--replay-timeout", type=int, default=1200)
    parser.add_argument("--preview-timeout", type=int, default=600)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    run = args.run.resolve(strict=True)
    if args.gpu < 0:
        parser.error("--gpu must be nonnegative")
    timeouts = {name: getattr(args, f"{name}_timeout") for name in ("collect", "export", "audit", "replay", "preview")}
    if min(timeouts.values()) <= 0:
        parser.error("Stage timeouts must be positive")
    lock = (run / "single_execution.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    runtime, signature = prepare(run, args.seed, args.dependencies_root)
    output = run / "output"
    raw_dir = output / "raw" / f"seed{args.seed}"
    raw = raw_dir / "episode_000000.hdf5"
    dataset = output / "lerobot" / DATASET
    replay = run / "replay.json"
    gpu_flags = ["--device", f"cuda:{args.gpu}", "--device_id", str(args.gpu)]
    commands = {
        "collect": [
            SIM_PYTHON,
            "scripts/datagen/collect.py",
            "--task",
            TASK,
            "--env-cfg",
            ENV_CFG,
            "--seed",
            str(args.seed),
            "--layout-ids",
            "0",
            "--output",
            str(raw_dir),
            *gpu_flags,
        ],
        "export": [
            EXPORT_PYTHON,
            "scripts/datagen/export.py",
            "--run",
            str(output),
            "--episodes",
            "1",
            "--name",
            DATASET,
        ],
        "audit": [SIM_PYTHON, "scripts/datagen/audit.py", "--dataset", str(dataset)],
        "replay": [
            SIM_PYTHON,
            "scripts/datagen/replay.py",
            "--raw",
            str(raw_dir),
            "--report",
            str(replay),
            "--env-cfg",
            ENV_CFG,
            "--layout-ids",
            "0",
            *gpu_flags,
        ],
        "preview": [
            SIM_PYTHON,
            "scripts/datagen/original_phone_preview.py",
            "--raw",
            str(raw),
            "--out",
            str(run / "preview"),
        ],
    }
    save(run / "commands.json", commands)
    save(run / "timeouts.json", timeouts)
    runner = Runner(run, runtime, signature, args.gpu)

    def terminate(signum, _frame):
        raise RuntimeError(f"Launcher received signal {signum}; stop its own active stage")

    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGHUP, terminate)
    if args.prepare_only:
        runner.update(phase="prepared", runtime=str(runtime), layout=signature["layout"], gpu=args.gpu)
        print(json.dumps({"status": "prepared", "runtime": str(runtime), "commands": str(run / "commands.json")}))
        return
    try:
        if raw.with_suffix(".json").exists() or replay.exists() or dataset.exists():
            raise FileExistsError("An episode/export/replay already exists; single launcher never resumes or retries")
        output.mkdir(exist_ok=True)
        save(
            output / "collection_config.json",
            {
                "task": TASK,
                "env_cfg": ENV_CFG,
                "target": 1,
                "seeds": [args.seed],
                "layout_ids": [0],
                "revision": signature["revision"],
                "bulk_allowed": False,
                "runtime_manifest": str(run / "runtime_manifest.json"),
            },
        )
        runner.stage("collect", commands["collect"], timeouts["collect"])
        quality = validate_raw(raw)
        if len(list((output / "raw").rglob("episode_*.json"))) != 1:
            raise ValueError("Expected exactly one recorded episode")
        runner.update(accepted_episodes=1, frames=quality["frames"], duration_seconds=quality["frames"] / 30)
        runner.stage("export", commands["export"], timeouts["export"])
        runner.stage("audit", commands["audit"], timeouts["audit"])
        runner.stage("replay", commands["replay"], timeouts["replay"])
        result = json.loads(replay.read_text())
        episodes = result.get("episodes", [])
        if len(episodes) != 1 or not episodes[0].get("accepted") or not episodes[0].get("task_success"):
            raise ValueError("Recorded-action replay failed strict acceptance/task success")
        deviations = episodes[0]["max_state_deviation"]
        if not deviations or max(deviations.values()) > 1e-3:
            raise ValueError(f"Replay state deviation exceeds 1e-3: {deviations}")
        runner.stage("preview", commands["preview"], timeouts["preview"])
        runner.update(
            phase="ready_for_user_review",
            accepted_episodes=1,
            raw=str(raw),
            dataset=str(dataset),
            replay=str(replay),
            video=str(run / "preview/three_views_fullres.mp4"),
            review_required_before_bulk=True,
        )
    except BaseException as exc:
        runner.update(phase="failed", error=repr(exc), bulk_allowed=False)
        raise


if __name__ == "__main__":
    main()
