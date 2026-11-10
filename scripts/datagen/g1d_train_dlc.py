"""Post-train the G1-D OpenWAM on released RoboDojo G1-D datasets (export.py LeRobot v3) as a PAI-DLC PyTorchJob.

Recipe of the Shenzhen bean-pouring model (openwam_g1/ckpts_sz, 2026-10-22): OpenWAM's `g1d_self` reader on torso-frame
EEF20 samples rebuilt from the joint states (`g1d_self_convert`, schema sim16), warm start from the G1-Dex1 mid-train
step 20000, its normalization stats unchanged, lr 1e-4 cosine, global batch 256.

Runs on a DSW host with the ossfs /mnt/data and the aliyun CLI (dsw-share1, dsw-1); every path is on /mnt/data:
    python scripts/datagen/g1d_train_dlc.py submit --name g1d_pour_beans_plus_1000 \
        --dataset /mnt/data/chongzheng/openwam_g1/data/g1d_pour_beans_plus_1000.tar --nodes 4 --steps 6000
Writes <out-root>/<name>-<stamp>/ (job.json, code.tar, train-rank<N>.log refreshed every few minutes, timing, and
the run dir with every saved checkpoint under out/), submits the job and polls it until it ends (--no-wait: returns
after submission). Each pod copies the init model, the OpenWAM code and the datasets to its local disk, converts the
datasets to EEF20 there (the reader is slow on ossfs; the converted parquet points at the local videos) and trains.
"""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rsi_train import GPUS_PER_NODE, MOUNT, aliyun, dlc_job, fetch, mirror, per_gpu_batch, save_pod_logs  # noqa: E402

G1D = f"{MOUNT}/chongzheng/openwam_g1"
POD_DISK = "/root/g1d-dlc"
LOG_EVERY = 300  # seconds between train.log copies to the job dir


def train_overrides(a, local):
    return [
        "dataloader=g1d_self",
        f"dataloader.dataset_dir={local / 'eef'}",
        f"dataloader.normalization_stats_path={local / 'init' / 'normalization_stats.npy'}",
        f"training.finetune_ckpt_path={local / 'init'}",
        f"training.output_path={local / 'out'}",
        "training.num_epochs=null",
        f"training.max_steps={a.steps}",
        f"training.save_steps={a.save_steps}",
        f"training.learning_rate={a.lr}",
        f"training.batch_size={a.batch_size}",
        f"training.gradient_accumulation_steps={a.grad_accum}",
        f"training.warmup_ratio={a.warmup_ratio}",
        f"training.lr_min_ratio={a.lr_min_ratio}",
        f"training.prompt_embed_cache_size={a.prompt_cache}",
        f"training.dataset_num_workers={a.workers}",
        f"project.wandb.run_name={a.name}",
        *a.extra,
    ]


def worker_argv(a, job_dir, batch):
    argv = [
        "--name",
        a.name,
        "--init",
        a.init,
        "--openwam",
        a.openwam,
        "--steps",
        a.steps,
        "--save-steps",
        a.save_steps,
    ]
    argv += ["--lr", a.lr, "--batch-size", batch, "--grad-accum", a.grad_accum, "--warmup-ratio", a.warmup_ratio]
    argv += ["--lr-min-ratio", a.lr_min_ratio, "--prompt-cache", a.prompt_cache, "--workers", a.workers]
    argv += [x for d in a.dataset for x in ("--dataset", d)]
    return [str(x) for x in argv + ["--job-dir", job_dir, *a.extra]]


def dataset_name(path):
    return Path(path).name.removesuffix(".tar")


def fetch_init(src, dst):
    """The init checkpoint dir to dst; a checkpoint_step_*.safetensors of a training run dir brings that file and the
    dir's config, normalization stats and tokenizer, not its other checkpoints (24.8 GB each). Returns GB."""
    if not src.endswith(".safetensors"):
        return fetch(src, dst)
    run = Path(src).parent
    gb = fetch(run / "tokenizer", dst / "tokenizer")
    for f in (Path(src), run / "config.yaml", run / "normalization_stats.npy"):
        shutil.copyfile(f, dst / f.name)
        gb += f.stat().st_size / 1e9
    return gb


def init_found(path):
    if not path.endswith(".safetensors"):
        return Path(path).is_dir()
    run = Path(path).parent
    return all((run / f).exists() for f in (Path(path).name, "config.yaml", "normalization_stats.npy", "tokenizer"))


def fetch_dataset(src, dst):
    """A dataset dir, or a tar of one (ossfs writes many small files slowly), to dst on the pod; returns GB."""
    if not src.endswith(".tar"):
        return fetch(src, dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "xf", src, "-C", str(dst.parent)], check=True)
    if not dst.is_dir():
        sys.exit(f"{src}: has no top-level dir {dst.name}")
    return Path(src).stat().st_size / 1e9


def cmd_submit(a):
    for path in (a.init, a.openwam, *a.dataset):
        if path == a.init:
            found = init_found(path)
        else:
            found = Path(path).is_file() if path.endswith(".tar") else Path(path).is_dir()
        if not path.startswith(MOUNT + "/") or not found:
            sys.exit(f"{path}: not a dir (or dataset .tar, or init checkpoint) on the OSS mount {MOUNT}")
    batch = per_gpu_batch(a.global_batch, a.nodes, a.gpus_per_node)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    job_dir = Path(a.out_root) / f"{a.name}-{stamp}"
    job_dir.mkdir(parents=True)
    with tarfile.open(job_dir / "code.tar", "w") as tar:
        for name in ("g1d_train_dlc.py", "rsi_train.py"):
            tar.add(Path(__file__).resolve().parent / name, arcname=name)
    command = f"set -e; mkdir -p {POD_DISK}/code; tar xf {job_dir}/code.tar -C {POD_DISK}/code; cd {POD_DISK}/code; "
    command += "exec python -u g1d_train_dlc.py worker " + shlex.join(worker_argv(a, job_dir, batch))
    name = f"g1d-{a.name}-{a.nodes}x{a.gpus_per_node}-{stamp.lower()}".replace("_", "-")
    body = dlc_job(name, command, a.nodes, a)
    (job_dir / "job.json").write_text(json.dumps(body, indent=2) + "\n")
    job_id = aliyun("CreateJob", body=body)["JobId"]
    (job_dir / "job_id").write_text(job_id + "\n")
    print(
        f"[g1d_train] {job_id}: {a.nodes} x {a.gpus_per_node} GPUs x {batch} x {a.grad_accum}, priority "
        f"{a.priority}; {job_dir}",
        flush=True,
    )
    if a.no_wait:
        return
    seen = None
    while seen not in ("Succeeded", "Failed", "Stopped"):
        job = aliyun("GetJob", JobId=job_id)
        if job["Status"] != seen:
            seen = job["Status"]
            print(f"[g1d_train] {time.strftime('%F %T')} {job_id} {seen} {job.get('ReasonMessage', '')}", flush=True)
        time.sleep(a.poll)
    save_pod_logs(job, job_dir / "pods")
    (job_dir / "get_job.json").write_text(json.dumps(job, indent=2) + "\n")
    if seen != "Succeeded":
        sys.exit(f"{job_id} {seen}; logs in {job_dir}")


def cmd_worker(a):
    """On every pod: init, code and datasets to the local disk, EEF20 conversion, training; rank 0 uploads the run."""
    rank, nodes = int(os.environ.get("RANK", 0)), int(os.environ.get("WORLD_SIZE", 1))
    job_dir, local = Path(a.job_dir), Path(POD_DISK)
    timing = dict(rank=rank, nodes=nodes, host=os.uname().nodename, start=time.time())
    t = time.time()
    timing["init_gb"] = fetch_init(a.init, local / "init")
    shutil.copytree(a.openwam, local / "openwam", ignore=shutil.ignore_patterns("__pycache__", "outputs", "wandb"))
    for d in a.dataset:
        timing[f"{dataset_name(d)}_gb"] = fetch_dataset(d, local / "data" / dataset_name(d))
    timing["fetch_s"] = time.time() - t
    sys.path.insert(0, str(local / "openwam"))
    from openwam.dataloader.utils.g1d_self_convert import G1ArmFK, convert_bucket

    fk = G1ArmFK()
    for d in a.dataset:
        name = dataset_name(d)
        timing[f"{name}_convert"] = convert_bucket(local / "data" / name, local / "eef" / name, "sim16", fk)
    print(f"[g1d_train] rank {rank}: data ready in {time.time() - timing['start']:.0f} s {timing}", flush=True)
    out = local / "out"
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, NNODES=str(nodes), NODE_RANK=str(rank))
    env.setdefault("WANDB_MODE", "offline")
    cmd = ["bash", "scripts/train.sh", *train_overrides(a, local)]
    print("[g1d_train]", " ".join(cmd), flush=True)
    timing["train_start"] = last = time.time()
    with open(out / "train.log", "wb") as log:
        proc = subprocess.Popen(cmd, cwd=local / "openwam", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        while chunk := proc.stdout.read1(1 << 16):
            log.write(chunk)
            sys.stdout.buffer.write(chunk)
            sys.stdout.flush()
            if time.time() - last > LOG_EVERY:
                log.flush()
                shutil.copyfile(out / "train.log", job_dir / f"train-rank{rank}.log")
                last = time.time()
    timing["train_end"], timing["returncode"] = time.time(), proc.wait()
    shutil.copyfile(out / "train.log", job_dir / f"train-rank{rank}.log")
    if rank == 0 and not timing["returncode"]:
        for run_dir in (p for p in out.iterdir() if p.is_dir()):
            mirror(run_dir, job_dir / "out" / run_dir.name)
        timing["upload_s"] = time.time() - timing["train_end"]
    (job_dir / f"timing-rank{rank}.json").write_text(json.dumps(timing, indent=2, default=str) + "\n")
    sys.exit(timing["returncode"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def recipe(p):
        p.add_argument("--name", required=True, help="run name (job dir, wandb run)")
        p.add_argument("--dataset", action="append", required=True, help="LeRobot v3 dir or its .tar (repeatable)")
        p.add_argument(
            "--init",
            default=f"{G1D}/ckpts/step20000",
            help="G1-Dex1 mid-train step 20000; or a checkpoint_step_*.safetensors of an earlier run's out/<stamp>/ "
            "to warm-start from it (weights only: fresh optimizer and LR schedule, step count from 0)",
        )
        p.add_argument("--openwam", default=f"{G1D}/code/owam_g1dsim", help="OpenWAM with the g1d_self reader")
        p.add_argument("--steps", type=int, default=6000)
        p.add_argument("--save-steps", type=int, default=1000)
        p.add_argument("--lr", type=float, default=1e-4)
        p.add_argument("--grad-accum", type=int, default=1)
        p.add_argument("--warmup-ratio", type=float, default=0.05)
        p.add_argument("--lr-min-ratio", type=float, default=0.01)
        p.add_argument("--prompt-cache", type=int, default=1024, help="cached text-encoder outputs per GPU")
        p.add_argument("--workers", type=int, default=8, help="DataLoader workers per GPU")
        p.add_argument("extra", nargs="*", help="further Hydra overrides")

    p = sub.add_parser("submit", help="submit the training job")
    recipe(p)
    p.add_argument("--nodes", type=int, default=4, help="pods of --gpus-per-node GPUs")
    p.add_argument("--gpus-per-node", type=int, default=GPUS_PER_NODE)
    p.add_argument("--global-batch", type=int, default=256, help="per-GPU batch = global / (GPUs per node x nodes)")
    p.add_argument("--priority", type=int, default=9, choices=range(1, 10), help="DLC queue priority (9 highest)")
    p.add_argument("--out-root", default=f"{G1D}/dlc")
    p.add_argument("--no-wait", action="store_true")
    p.add_argument("--image", default="acr-gpu-registry-vpc.cn-beijing.cr.aliyuncs.com/gpu/sglang:jepa-wam")
    p.add_argument("--workspace", default=os.environ.get("PAI_WORKSPACE_ID", "419331"))
    p.add_argument("--resource-id", default="quotajz7caynwy4i", help="the workspace's Lingjun quota")
    p.add_argument("--data-source", default="d-88tn5egxf1zduc4xk1")
    p.add_argument("--cpus", type=int, default=160)
    p.add_argument("--memory", default="1600Gi")
    p.add_argument("--shm", default="256Gi")
    p.add_argument("--max-minutes", type=int, default=1440)
    p.add_argument("--poll", type=int, default=60)
    p = sub.add_parser("worker", help="(run by submit on each pod)")
    recipe(p)
    p.add_argument("--batch-size", type=int, required=True)
    p.add_argument("--job-dir", required=True)
    a = ap.parse_args(argv)
    {"submit": cmd_submit, "worker": cmd_worker}[a.cmd](a)


if __name__ == "__main__":
    main()
