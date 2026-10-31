"""RSI step 7 (rsi/AGENTS.md section 5.3): post-train OpenWAM on official + audited generated data, one model per round.

Runs on the training host (rsi.example.yaml `training.host`); every path below is on that host.

    # 1. add a round's released LeRobot v3 dataset (rsi_release.py output: an OSS copy, or its ModelScope repo)
    python scripts/datagen/rsi_train.py stage --run-root /mnt/data/<user>/rsi-dlc/rsi-<name> --round 1 \
        --lerobot /mnt/data/<user>/rsi-dlc/rsi-<name>/lerobot/round01      # or modelscope:<owner>/rsi_<name>_round01
    #    (transition: audited HDF5 episodes, collect.py output, with --generated hdf5 at train time)
    python scripts/datagen/rsi_train.py stage --run-root ... --round 1 \
        --from 5090-2 /data/robodojo-runs/rsi-<name>/data/rounds/r1/episodes/<batch> ...
    # 2. train M_1 from M_0 (init: previous; data: cumulative), 8 GPUs
    python scripts/datagen/rsi_train.py train --run-root ... --round 1 --init <M_0 dir> --steps 3000
    # 3. assemble the deployable M_1 and copy it to the eval host
    python scripts/datagen/rsi_train.py finalize --run-root ... --round 1 --init <M_0 dir>
    python scripts/datagen/rsi_train.py push --model /root/rsi-train/runs/models/M_1 \
        --dest 5090-2:/data/robodojo-runs/rsi-<name>/models

`train --backend dlc --nodes N` runs step 2 as a PAI-DLC PyTorchJob instead (any DSW host with the ossfs /mnt/data and
the aliyun CLI): it mirrors generated/ and the init model onto OSS under --oss-root/<run-root name>/, submits N nodes x
8 GPUs at the same global batch (--global-batch / 8N per GPU), polls, saves the pod logs, and copies the final run dir
back into --work/r<RR>/ for finalize. Each pod copies official + generated + init from the OSS mount to its local disk
first (the reader is slow on ossfs) and rank 0 writes the run dir back to the job dir on OSS.

Layout under --run-root: lerobot/<name>/ (one LeRobot v3 dataset per round) and lerobot/datasets.jsonl (one line per
staged round); with HDF5, generated/<task>/arx_x5/data/episode_r<RR>_<NNNNNN>.hdf5 (cumulative over rounds, the
OpenWAM robodojo reader's layout) and generated/manifest.jsonl (one line per staged episode); models/M_<r>/.
Training writes to --work; ossfs only holds data and finished models.

M_r trains on official RoboDojo (HDF5, OpenWAM `robodojo` reader) plus the generated data of rounds 1..r:
`--generated lerobot` (default) reads every staged round's LeRobot dataset with OpenWAM's `robodojo_lerobot` reader
(same EEF20 samples as the HDF5 reader, rebuilt from joint states; images decoded from video), `--generated hdf5`
reads generated/. Staging validates the data with the reader itself. Normalization stays M_0's
normalization_stats.npy for every round: generated poses outside its min-max range are reported, not refit.

From rsi/train_selection.json's `from_round` on (v0.12), `train` picks the generated episodes M_r reads (excluded
(round, task) sets, length over a share of the task's eval step limit, a cap on generated frames per task relative to
rsi/official_frames.json) and hands the reader an episode allowlist; episode_allowlist.json, selection.json and
selection.txt land in the job dir (dlc) or --work/r<RR>/ (local). Preview without training:
    python scripts/datagen/rsi_train.py select --run-root ... --round 3 --out /tmp/sel
"""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OPENWAM = ROOT / "XPolicyLab" / "policy" / "OpenWAM" / "OpenWAM"
MIX_CONFIGS = Path(__file__).resolve().parent / "openwam"
OFFICIAL = "/mnt/data/datasets/RoboDojo/data/RoboDojo"
EMBODIMENT = "arx_x5"
POSITION_DIMS = (0, 1, 2, 10, 11, 12)  # EEF20 xyz of both arms; rot6d and grippers are bounded by construction
CKPT = re.compile(r"checkpoint_step_(\d+)\.safetensors$")
MOUNT = "/mnt/data"  # ossfs mount of oss://ai-yw2030-oss/2030-EAI/ on the DSW hosts, and DLC data source DATA_SOURCE
DATA_SOURCE = "d-88tn5egxf1zduc4xk1"
REGION = "cn-beijing"
GPUS_PER_NODE = 8
POD_DISK = "/root/rsi-dlc"
LEROBOT_INDEX = "datasets.jsonl"
SELECTION = ROOT / "rsi" / "train_selection.json"
OFFICIAL_FRAMES = ROOT / "rsi" / "official_frames.json"


def accepted_episodes(src_dirs):
    """[(hdf5, quality)] of every accepted episode in collect.py output dirs, sorted by path."""
    out = []
    for d in src_dirs:
        for q in sorted(Path(d).glob("episode_*.json")):
            quality = json.loads(q.read_text())
            h5 = q.with_suffix(".hdf5")
            if quality.get("accepted") and h5.is_file():
                out.append((h5, quality))
    return out


def stage_plan(episodes, generated, rnd):
    """[(src, dst, task)]: per task, numbered after what earlier rounds and earlier calls of this round left."""
    plan, nxt = [], {}
    for h5, quality in episodes:
        task = quality["task"]
        data = Path(generated) / task / EMBODIMENT / "data"
        if task not in nxt:
            nxt[task] = len(list(data.glob(f"episode_r{rnd:02d}_*.hdf5")))
        plan.append((h5, data / f"episode_r{rnd:02d}_{nxt[task]:06d}.hdf5", task))
        nxt[task] += 1
    return plan


def pull(host, src_dirs, incoming, streams=3):
    """Copy accepted episodes and their sidecars from host into incoming/<i>/, one tar stream per dir and `streams`
    dirs at a time (one stream is capped far below the link, too many get reset by the far sshd); a dir already
    holding the same files and sizes is skipped, so a restarted stage resumes, and a failed dir is retried. Keep
    incoming/ on a local disk: parallel writes on ossfs fail with stale file handles. Returns the local dirs."""
    from concurrent.futures import ThreadPoolExecutor

    accepted = 'for j in episode_*.json; do grep -q \'"accepted": true\' "$j" && echo "$j" "${j%.json}.hdf5"; done'

    def one(i, d):
        dst = Path(incoming) / str(i)
        dst.mkdir(parents=True, exist_ok=True)
        listing = f"cd {d} && {accepted} | xargs -r stat -c '%n %s'"
        for attempt in range(4):
            if attempt:
                time.sleep(30 * attempt)
            got = subprocess.run(["ssh", host, listing], capture_output=True, text=True)
            if got.returncode:
                continue
            want = {tuple(line.rsplit(" ", 1)) for line in got.stdout.split("\n") if line}
            if want and want <= {(f.name, str(f.stat().st_size)) for f in dst.iterdir() if f.is_file()}:
                return dst
            tar = subprocess.Popen(["ssh", host, f"cd {d} && {accepted} | xargs -r tar cf -"], stdout=subprocess.PIPE)
            untar = subprocess.run(
                ["tar", "xf", "-", "--no-same-owner", "--no-same-permissions", "-C", str(dst)], stdin=tar.stdout
            )
            if not tar.wait() and not untar.returncode:
                return dst
        sys.exit(f"pull from {host}:{d} failed 4 times")

    with ThreadPoolExecutor(streams) as pool:
        return list(pool.map(one, range(len(src_dirs)), src_dirs))


def check_episode(path, lo, hi):
    """Validate with the OpenWAM reader; returns (frames, worst excess in metres beyond M_0's position range)."""
    from openwam.dataloader.robodojo import read_calibrated_eef20, validate_robodojo_episode
    from openwam.dataloader.robodojo_contract import resolve_robodojo_calibration

    frames = validate_robodojo_episode(path)["length"]
    pos = read_calibrated_eef20(path, resolve_robodojo_calibration(None))[:, POSITION_DIMS]
    return frames, float(max((lo - pos).max(), (pos - hi).max(), 0.0))


def lerobot_rows(run_root):
    """{dataset name: datasets.jsonl row}; a restaged name keeps its last row."""
    index = Path(run_root) / "lerobot" / LEROBOT_INDEX
    rows = [json.loads(line) for line in index.read_text().splitlines() if line] if index.is_file() else []
    return {r["name"]: r for r in rows}


def lerobot_dirs(run_root, rnd):
    """LeRobot datasets staged for rounds 1..rnd, in round order: the generated source of M_rnd."""
    rows = sorted(
        (r for r in lerobot_rows(run_root).values() if r["round"] <= rnd), key=lambda r: (r["round"], r["name"])
    )
    return [Path(run_root) / "lerobot" / r["name"] for r in rows]


def fetch_lerobot(src, dst):
    """A released dataset into dst: from ModelScope (`modelscope:<owner>/<repo>`) or a dir on this host."""
    if src.startswith("modelscope:"):
        cmd = ["modelscope", "download", "--dataset", src.split(":", 1)[1], "--local_dir", str(dst)]
        subprocess.run(cmd, check=True)
    elif Path(src).resolve() != Path(dst).resolve():
        n, size = mirror(src, dst)
        print(f"[rsi_train] {src} -> {dst}: {n} files, {size / 1e9:.1f} GB", flush=True)


def check_lerobot(path, lo, hi):
    """Validate with the OpenWAM reader; returns (episodes per task, frames, worst excess beyond M_0's positions)."""
    from openwam.dataloader.robodojo_lerobot import lerobot_state_to_eef20, load_lerobot_episodes

    tasks, frames, excess = {}, 0, 0.0
    for e in load_lerobot_episodes(path):
        pos = lerobot_state_to_eef20(e.state)[:, POSITION_DIMS]
        tasks[e.task] = tasks.get(e.task, 0) + 1
        frames += len(pos)
        excess = max(excess, float(max((lo - pos).max(), (pos - hi).max(), 0.0)))
    return tasks, frames, excess


def stage_lerobot(a, run_root, lo, hi):
    name = a.name or Path(a.lerobot.removeprefix("modelscope:")).name
    dst = run_root / "lerobot" / name
    fetch_lerobot(a.lerobot, dst)
    tasks, frames, excess = check_lerobot(dst, lo, hi)
    row = dict(round=a.round, name=name, src=a.lerobot, episodes=sum(tasks.values()), frames=frames, tasks=tasks)
    with open(run_root / "lerobot" / LEROBOT_INDEX, "a") as index:
        index.write(json.dumps(row | {"pos_excess_m": round(excess, 4)}) + "\n")
    if excess > 0.02:
        print(f"[rsi_train] {name}: poses up to {excess:.3f} m outside M_0's range", flush=True)
    print(f"[rsi_train] staged {name} ({row['episodes']} episodes, {frames} frames) for round {a.round}: {tasks}")


def cmd_stage(a):
    import numpy as np

    sys.path.insert(0, str(OPENWAM))
    run_root = Path(a.run_root)
    stats = np.load(Path(a.init) / "normalization_stats.npy", allow_pickle=True).item()["eef"]
    lo, hi = (np.asarray(stats[k])[list(POSITION_DIMS)] for k in ("min", "max"))
    if bool(a.lerobot) == bool(a.src):
        sys.exit("stage takes either --lerobot or HDF5 episode dirs")
    if a.lerobot:
        return stage_lerobot(a, run_root, lo, hi)
    src = pull(a.from_host, a.src, run_root / "incoming" / f"r{a.round:02d}", a.streams) if a.from_host else a.src
    plan = stage_plan(accepted_episodes(src), run_root / "generated", a.round)
    with open(run_root / "generated" / "manifest.jsonl", "a") as manifest:
        for h5, dst, task in plan:
            frames, excess = check_episode(h5, lo, hi)
            dst.parent.mkdir(parents=True, exist_ok=True)
            (os.replace if a.from_host else shutil.copyfile)(h5, dst)  # pulled copies are ours to move
            row = dict(round=a.round, task=task, src=str(h5), dst=str(dst), frames=frames)
            manifest.write(json.dumps(row | {"pos_excess_m": round(excess, 4)}) + "\n")
            if excess > 0.02:
                print(f"[rsi_train] {dst.name}: poses up to {excess:.3f} m outside M_0's range", flush=True)
    if a.from_host:
        shutil.rmtree(run_root / "incoming" / f"r{a.round:02d}")
    print(f"[rsi_train] staged {len(plan)} episodes of round {a.round} into {run_root / 'generated'}")


def official_frames(official, threads=32):
    """{task: {episodes, frames}} of the official HDF5 dataset, frames as the `robodojo` reader counts them."""
    from concurrent.futures import ThreadPoolExecutor

    import h5py

    def length(path):
        with h5py.File(path, "r") as f:
            return int(f["state/left_ee_poses"].shape[0])

    out = {}
    for data in sorted(Path(official).glob(f"*/{EMBODIMENT}/data")):
        with ThreadPoolExecutor(threads) as pool:
            lengths = list(pool.map(length, sorted(data.glob("episode_*.hdf5"))))
        out[data.parents[1].name] = dict(episodes=len(lengths), frames=sum(lengths))
    return out


def select_episodes(datasets, rules, limits, official):
    """Generated episodes M_r trains on (rsi/AGENTS.md 5.3 step 7, v0.12), from [(round, name, rsi_episodes.json rows)]:
    drop rules["exclude"]'s (round, task) sets and episodes over max_len_ratio x the task's step limit, then keep per
    task at most cap_official_ratio x its official frames, newest round first, in a seeded shuffle within a round.
    Returns ({dataset name: sorted episode indices}, {(round, task): counts})."""
    excluded = {(e["round"], e["task"]) for e in rules["exclude"]}
    tally, eligible = {}, {}
    for rnd, name, rows in datasets:
        for r in rows:
            task, frames = r["task"], int(r["frames"])
            zero = dict(episodes=0, frames=0, excluded=0, too_long=0, cap=0, kept=0, kept_frames=0)
            t = tally.setdefault((rnd, task), zero)
            t["episodes"], t["frames"] = t["episodes"] + 1, t["frames"] + frames
            if (rnd, task) in excluded:
                t["excluded"] += 1
            elif frames > rules["max_len_ratio"] * limits[task]:
                t["too_long"] += 1
            else:
                eligible.setdefault(task, {}).setdefault(rnd, []).append((name, int(r["episode_index"]), frames))
    keep = {name: [] for _, name, _ in datasets}
    for task, by_round in eligible.items():
        cap = rules["cap_official_ratio"] * official[task]["frames"] if task in official else math.inf
        total = 0
        for rnd in sorted(by_round, reverse=True):
            episodes = list(by_round[rnd])
            random.Random(f"{rules['seed']}:{task}:{rnd}").shuffle(episodes)
            t = tally[(rnd, task)]
            for name, index, frames in episodes:
                if total + frames > cap:
                    t["cap"] += 1
                    continue
                total += frames
                keep[name].append(index)
                t["kept"], t["kept_frames"] = t["kept"] + 1, t["kept_frames"] + frames
    return {name: sorted(v) for name, v in keep.items()}, tally


def selection_report(tally, official, limits, mix_official):
    """Rows per (round, task) and per task: kept / dropped by reason, frames, official frames, generated / official
    and the task's generated share of training samples (windows ~ frames; each source's weight split by frames)."""
    gen_total = sum(t["kept_frames"] for t in tally.values()) or 1
    off_total = sum(v["frames"] for v in official.values()) or 1
    rows, tasks = [], {}
    for (rnd, task), t in sorted(tally.items()):
        rows.append(dict(round=rnd, task=task, step_lim=limits[task], **t))
        tasks[task] = tasks.get(task, 0) + t["kept_frames"]
    per_task = []
    for task, kept in sorted(tasks.items()):
        off = official.get(task, {}).get("frames")
        gen = (1 - mix_official) * kept / gen_total
        share = gen / (gen + mix_official * off / off_total) if off else None
        ratio = kept / off if off else None
        per_task.append(dict(task=task, kept_frames=kept, official_frames=off, ratio=ratio, gen_share=share))
    return rows, per_task


def selection_table(rows, per_task):
    head = f"{'round':>5} {'task':<24} {'eps':>5} {'kept':>5} {'excl':>5} {'long':>5} {'cap':>5} "
    head += f"{'frames':>8} {'kept_fr':>8} {'step_lim':>8}"
    lines = [head]
    for r in rows:
        lines.append(
            f"{r['round']:>5} {r['task']:<24} {r['episodes']:>5} {r['kept']:>5} {r['excluded']:>5} {r['too_long']:>5}"
            f" {r['cap']:>5} {r['frames']:>8} {r['kept_frames']:>8} {r['step_lim']:>8}"
        )
    lines += ["", f"{'task':<24} {'kept_fr':>8} {'official':>8} {'ratio':>6} {'gen_share':>9}"]
    for t in per_task:
        ratio = "-" if t["ratio"] is None else f"{t['ratio']:.2f}"
        share = "-" if t["gen_share"] is None else f"{t['gen_share']:.2f}"
        lines.append(f"{t['task']:<24} {t['kept_frames']:>8} {t['official_frames'] or '-':>8} {ratio:>6} {share:>9}")
    return "\n".join(lines) + "\n"


def write_selection(a, out_dir):
    """episode_allowlist.json (the reader's), selection.json and selection.txt of M_<a.round> into out_dir; returns
    the allowlist path, or None before rsi/train_selection.json's from_round (every staged episode is read)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from rsi_audit import step_limits

    rules = json.loads(Path(a.selection).read_text())
    if a.generated != "lerobot" or a.round < rules["from_round"]:
        return None
    official = json.loads(Path(a.official_frames).read_text())
    if official["dataset"] != a.official:
        print(f"[rsi_train] official frames are of {official['dataset']}, training reads {a.official}", flush=True)
    rows = lerobot_rows(a.run_root)
    datasets = []
    for d in lerobot_dirs(a.run_root, a.round):
        datasets.append((rows[d.name]["round"], d.name, json.loads((d / "rsi_episodes.json").read_text())))
    limits = step_limits()
    keep, tally = select_episodes(datasets, rules, limits, official["tasks"])
    per_round, per_task = selection_report(tally, official["tasks"], limits, a.mix_official)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "episode_allowlist.json").write_text(json.dumps(keep) + "\n")
    report = dict(round=a.round, rules=rules, official=official["dataset"], rows=per_round, tasks=per_task)
    (out_dir / "selection.json").write_text(json.dumps(report, indent=1) + "\n")
    text = selection_table(per_round, per_task)
    (out_dir / "selection.txt").write_text(text)
    print(f"[rsi_train] episode selection for M_{a.round} -> {out_dir}\n{text}", flush=True)
    return out_dir / "episode_allowlist.json"


def cmd_official_frames(a):
    tasks = official_frames(a.official)
    Path(a.official_frames).write_text(json.dumps(dict(dataset=a.official, tasks=tasks), indent=1) + "\n")
    print(f"[rsi_train] {len(tasks)} official tasks, {sum(t['frames'] for t in tasks.values())} frames")


def reader_takes_allowlist():
    if "episode_allowlist" not in (OPENWAM / "openwam" / "dataloader" / "robodojo_lerobot.py").read_text():
        sys.exit("XPolicyLab's robodojo_lerobot reader ignores episode_allowlist: check out the fork branch")


def generated_overrides(a, lerobot=None):
    """Mix config and generated dataset dir(s): every staged round <= a.round (or the given dirs) for lerobot."""
    if a.generated == "hdf5":
        return ["dataloader=rsi_mix", f"dataloader.datasets.generated.dataset_dir={Path(a.run_root) / 'generated'}"]
    dirs = lerobot_dirs(a.run_root, a.round) if lerobot is None else lerobot
    if not dirs:
        sys.exit(f"no LeRobot dataset staged for rounds <= {a.round} under {Path(a.run_root) / 'lerobot'}")
    listed = ",".join(f"'{d}'" for d in dirs)
    ov = ["dataloader=rsi_mix_lerobot", f"dataloader.datasets.generated.dataset_dir=[{listed}]"]
    if a.episode_allowlist:
        ov.append(f"++dataloader.datasets.generated.episode_allowlist={a.episode_allowlist}")
    return ov


def train_overrides(a, init, out, lerobot=None):
    stats = Path(init) / "normalization_stats.npy"
    ov = [
        f"hydra.searchpath=[file://{MIX_CONFIGS}]",
        *generated_overrides(a, lerobot),
        f"dataloader.datasets.official.dataset_dir={a.official}",
        f"dataloader.datasets.official.weight={a.mix_official}",
        f"dataloader.datasets.generated.weight={1 - a.mix_official}",
        f"training.finetune_ckpt_path={init}",
        f"training.output_path={out}",
        "training.num_epochs=null",
        f"training.max_steps={a.steps}",
        f"training.save_steps={a.save_steps or a.steps}",  # OpenWAM writes no final weights at save_steps=0
        f"training.learning_rate={a.lr}",
        f"training.batch_size={a.batch_size}",
        f"training.gradient_accumulation_steps={a.grad_accum}",
        f"training.use_gradient_checkpointing={str(a.grad_ckpt).lower()}",
        f"training.warmup_ratio={a.warmup_ratio}",
        f"training.lr_min_ratio={a.lr_min_ratio}",
        f"training.dataset_num_workers={a.workers}",
        "training.keep_last_k_ckpts=1",
        f"project.seed={a.round}",
    ]
    for source in ("official", "generated"):
        ov.append(f"++dataloader.datasets.{source}.normalization_stats_path={stats}")
    return ov + a.extra


def cmd_train(a):
    if a.backend == "dlc":
        return cmd_train_dlc(a)
    out = Path(a.work) / f"r{a.round:02d}"
    out.mkdir(parents=True, exist_ok=True)
    a.episode_allowlist = write_selection(a, out)
    if a.episode_allowlist:
        reader_takes_allowlist()
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=a.gpus, NPROC_PER_NODE=str(len(a.gpus.split(","))))
    env.setdefault("WANDB_MODE", "offline")
    cmd = ["bash", "scripts/train.sh", *train_overrides(a, a.init, out)]
    print("[rsi_train]", " ".join(cmd), flush=True)
    with open(out / "train.log", "ab") as log:
        sys.exit(subprocess.run(cmd, cwd=OPENWAM, env=env, stdout=log, stderr=subprocess.STDOUT).returncode)


def per_gpu_batch(global_batch, nodes, gpus=GPUS_PER_NODE):
    if global_batch % (nodes * gpus):
        sys.exit(f"global batch {global_batch} does not split over {nodes} x {gpus} GPUs")
    return global_batch // (nodes * gpus)


def dlc_job(name, command, nodes, a):
    """CreateJob body: `nodes` Worker pods of 8 GPUs; DLC sets RANK / WORLD_SIZE / MASTER_ADDR, which train.sh reads."""
    resources = dict(CPU=str(a.cpus), GPU=str(GPUS_PER_NODE), Memory=a.memory, SharedMemory=a.shm)
    spec = dict(Type="Worker", PodCount=nodes, Image=a.image, RestartPolicy="Never", ResourceConfig=resources)
    return dict(
        WorkspaceId=a.workspace,
        DisplayName=name,
        JobType="PyTorchJob",
        ResourceId=a.resource_id,
        Accessibility="PRIVATE",
        JobMaxRunningTimeMinutes=a.max_minutes,
        DataSources=[dict(DataSourceId=a.data_source, MountPath=MOUNT, MountAccess="RW")],
        JobSpecs=[spec],
        Settings=dict(EnableRDMA=True),
        UserCommand=command,
    )


def worker_argv(a, run_root, init, job_dir, batch):
    """dlc-worker arguments: the train recipe of `a` with OSS paths and the per-GPU batch for this node count."""
    argv = [
        "--run-root",
        run_root,
        "--round",
        a.round,
        "--init",
        init,
        "--official",
        a.official,
        "--generated",
        a.generated,
    ]
    argv += ["--mix-official", a.mix_official, "--steps", a.steps, "--save-steps", a.save_steps, "--lr", a.lr]
    argv += ["--batch-size", batch, "--grad-accum", a.grad_accum, "--grad-ckpt" if a.grad_ckpt else "--no-grad-ckpt"]
    argv += ["--warmup-ratio", a.warmup_ratio, "--lr-min-ratio", a.lr_min_ratio, "--workers", a.workers]
    if a.episode_allowlist:
        argv += ["--episode-allowlist", a.episode_allowlist]
    return [str(x) for x in argv + ["--job-dir", job_dir, *a.extra]]


def steps_per_hour(log):
    """From the last two tqdm `N/M [h:mm:ss<` marks of a train.log: (steps, steps per hour since the first mark)."""
    marks = re.findall(r"(\d+)/\d+ \[(?:(\d+):)?(\d+):(\d+)<", log)
    if len(marks) < 2:
        return None
    (n0, *t0), (n1, *t1) = marks[0], marks[-1]
    secs = [int(h or 0) * 3600 + int(m) * 60 + int(s) for h, m, s in (t0, t1)]
    return int(n1), (int(n1) - int(n0)) * 3600 / max(secs[1] - secs[0], 1)


def mirror(src, dst):
    """Copy files of src missing in dst or of another size, one at a time: parallel writes on ossfs go stale."""
    src, dst = Path(src), Path(dst)
    n = size = 0
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        d = dst / f.relative_to(src)
        if d.is_file() and d.stat().st_size == f.stat().st_size:
            continue
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, d)
        n, size = n + 1, size + f.stat().st_size
    return n, size


def fetch(src, dst, threads=32):
    """Parallel copy of a dir from the OSS mount to the pod's disk (reads only); returns GB copied."""
    from concurrent.futures import ThreadPoolExecutor

    files = [p for p in Path(src).rglob("*") if p.is_file()]
    for d in {(Path(dst) / f.relative_to(src)).parent for f in files}:
        d.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(threads) as pool:
        list(pool.map(lambda f: shutil.copyfile(f, Path(dst) / f.relative_to(src)), files))
    return sum(f.stat().st_size for f in files) / 1e9


def aliyun(action, **params):
    exe = shutil.which("aliyun") or "/etc/dsw/runtime/export_bin/aliyun"
    cmd = [exe, "pai-dlc", action, "--region", REGION]
    if "body" in params:
        cmd += ["--header", "Content-Type=application/json", "--body", json.dumps(params.pop("body"))]
    for k, v in params.items():
        cmd += [f"--{k}", str(v)]
    for attempt in range(5):
        got = subprocess.run(cmd, capture_output=True, text=True)
        if not got.returncode:
            return json.loads(got.stdout)
        time.sleep(10 * (attempt + 1))
    sys.exit(f"aliyun pai-dlc {action} failed: {got.stderr.strip()[-500:]}")


def code_tar(path):
    """rsi_train.py, the mix configs, the vendored OpenWAM and the XPolicyLab shim its reader imports."""
    import tarfile

    skip = {"outputs", "wandb", "__pycache__"}
    xpl = ROOT / "XPolicyLab"
    with tarfile.open(path, "w") as tar:
        for p in (Path(__file__), MIX_CONFIGS, OPENWAM, xpl / "XPolicyLab.py", xpl / "__init__.py", xpl / "utils"):
            tar.add(p, arcname=str(p.relative_to(ROOT)), filter=lambda t: None if skip & set(t.name.split("/")) else t)


def save_pod_logs(job, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for pod in job.get("Pods") or []:
        logs = aliyun("GetPodLogs", JobId=job["JobId"], PodId=pod["PodId"], MaxLines=5000).get("Logs") or []
        (dest / f"{pod['PodId']}.log").write_text("\n".join(logs) + "\n")


def mirror_generated(a, run):
    """The generated data M_<a.round> trains on, from --run-root to the OSS run dir the pods read."""
    if a.generated == "hdf5":
        return mirror(Path(a.run_root) / "generated", run / "generated")
    dirs = lerobot_dirs(a.run_root, a.round)
    if not dirs:
        sys.exit(f"no LeRobot dataset staged for rounds <= {a.round} under {Path(a.run_root) / 'lerobot'}")
    n = size = 0
    for d in dirs:
        dn, ds = mirror(d, run / "lerobot" / d.name)
        n, size = n + dn, size + ds
    index = Path(a.run_root) / "lerobot" / LEROBOT_INDEX
    if index.resolve() != (run / "lerobot" / LEROBOT_INDEX).resolve():
        shutil.copyfile(index, run / "lerobot" / LEROBOT_INDEX)
    return n, size


def cmd_train_dlc(a):
    if not a.official.startswith(MOUNT + "/"):
        sys.exit(f"--official must be on the OSS mount {MOUNT} for --backend dlc")
    batch = per_gpu_batch(a.global_batch, a.nodes)
    run = Path(a.oss_root) / Path(a.run_root).name
    stamp = time.strftime("%Y%m%dT%H%M%S")
    job_dir = run / "jobs" / f"r{a.round:02d}-{stamp}"
    job_dir.mkdir(parents=True)
    a.episode_allowlist = write_selection(a, job_dir)
    if a.episode_allowlist:
        reader_takes_allowlist()
    t0 = time.time()
    n, size = mirror_generated(a, run)
    print(f"[rsi_train] {a.generated} data -> {run}: {n} files, {size / 1e9:.1f} GB in {time.time() - t0:.0f} s")
    init = Path(a.init).resolve()
    if not str(init).startswith(MOUNT + "/"):
        init = run / "models" / init.name
        t1 = time.time()
        n, size = mirror(a.init, init)
        print(f"[rsi_train] init -> {init}: {n} files, {size / 1e9:.1f} GB in {time.time() - t1:.0f} s", flush=True)
    code_tar(job_dir / "code.tar")
    argv = worker_argv(a, run, init, job_dir, batch)
    command = f"set -e; mkdir -p {POD_DISK}/code; tar xf {job_dir}/code.tar -C {POD_DISK}/code; cd {POD_DISK}/code; "
    command += "exec python -u scripts/datagen/rsi_train.py dlc-worker " + shlex.join(argv)
    name = f"rsi-{Path(a.run_root).name}-r{a.round:02d}-{a.nodes}n-{stamp.lower()}"
    body = dlc_job(name, command, a.nodes, a)
    (job_dir / "job.json").write_text(json.dumps(body, indent=2) + "\n")
    job_id = aliyun("CreateJob", body=body)["JobId"]
    print(f"[rsi_train] {job_id} {name}: {a.nodes} x {GPUS_PER_NODE} GPUs x {batch} = {a.global_batch}", flush=True)
    seen = None
    while True:
        job = aliyun("GetJob", JobId=job_id)
        if job["Status"] != seen:
            seen = job["Status"]
            print(f"[rsi_train] {time.strftime('%F %T')} {job_id} {seen} {job.get('ReasonMessage', '')}", flush=True)
        if seen in ("Succeeded", "Failed", "Stopped"):
            break
        time.sleep(a.poll)
    out = Path(a.work) / f"r{a.round:02d}"
    save_pod_logs(job, out / f"dlc-{job_id}")
    (out / f"dlc-{job_id}" / "get_job.json").write_text(json.dumps(job, indent=2) + "\n")  # Gmt*Time: queueing
    for f in job_dir.glob("*.json"):
        shutil.copyfile(f, out / f"dlc-{job_id}" / f.name)
    if seen != "Succeeded":
        sys.exit(f"{job_id} {seen}; logs in {out / f'dlc-{job_id}'}, job dir {job_dir}")
    runs = sorted(p for p in (job_dir / "out").iterdir() if p.is_dir())
    latest_checkpoint(runs[-1])
    t2 = time.time()
    mirror(runs[-1], out / runs[-1].name)
    print(f"[rsi_train] {runs[-1].name} -> {out} in {time.time() - t2:.0f} s; next: finalize", flush=True)


def cmd_dlc_worker(a):
    """On every DLC pod: copy the data to the local disk, train, and (rank 0) write the run dir to the job dir."""
    rank, nodes = int(os.environ.get("RANK", 0)), int(os.environ.get("WORLD_SIZE", 1))
    job_dir, local = Path(a.job_dir), Path(POD_DISK)
    timing = dict(rank=rank, nodes=nodes, host=os.uname().nodename, start=time.time())
    wheels = sorted(str(w) for w in (job_dir.parents[2] / "wheels").glob("*.whl"))
    if wheels:  # what dsw-6's environment adds to the image (pip freeze); none of it is on the training path
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--no-index", *wheels], check=True)
    local.mkdir(parents=True, exist_ok=True)
    paths = dict(init=Path(a.init), official=Path(a.official))
    dsts = dict(init=local / "init", official=local / "official")
    if a.generated == "hdf5":
        paths["generated"], dsts["generated"] = Path(a.run_root) / "generated", local / "run" / "generated"
    for d in lerobot_dirs(a.run_root, a.round) if a.generated == "lerobot" else []:
        paths[f"lerobot/{d.name}"], dsts[f"lerobot/{d.name}"] = d, local / "run" / "lerobot" / d.name
    for key, src in list(paths.items()):
        need = sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
        timing[f"{key}_gb"], timing[f"{key}_free_gb"] = need / 1e9, shutil.disk_usage(local).free / 1e9
        if need + 100e9 > shutil.disk_usage(local).free:  # keep room for the run dir; read this one off the mount
            print(f"[rsi_train] rank {rank}: {key} {need / 1e9:.0f} GB does not fit, read from {src}", flush=True)
            continue
        t = time.time()
        fetch(src, dsts[key])
        paths[key], timing[f"{key}_s"] = dsts[key], time.time() - t
        print(f"[rsi_train] rank {rank}: {key} {need / 1e9:.0f} GB in {timing[f'{key}_s']:.0f} s", flush=True)
    a.official, a.run_root = str(paths["official"]), str(local / "run")
    lerobot = [paths[k] for k in paths if k.startswith("lerobot/")] if a.generated == "lerobot" else None
    out = local / "out"
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, NNODES=str(nodes), NODE_RANK=str(rank))
    env.setdefault("WANDB_MODE", "offline")
    cmd = ["bash", "scripts/train.sh", *train_overrides(a, paths["init"], out, lerobot)]
    print("[rsi_train]", " ".join(cmd), flush=True)
    timing["train_start"] = time.time()
    with open(out / "train.log", "wb") as log:
        proc = subprocess.Popen(cmd, cwd=OPENWAM, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        while chunk := proc.stdout.read1(1 << 16):
            log.write(chunk)
            sys.stdout.buffer.write(chunk)
            sys.stdout.flush()
    timing["train_end"], timing["returncode"] = time.time(), proc.wait()
    timing["steps"], timing["steps_per_hour"] = steps_per_hour((out / "train.log").read_text(errors="replace")) or (
        0,
        0,
    )
    shutil.copyfile(out / "train.log", job_dir / f"train-rank{rank}.log")
    if rank == 0 and not timing["returncode"]:
        for run_dir in (p for p in out.iterdir() if p.is_dir()):
            mirror(run_dir, job_dir / "out" / run_dir.name)
        timing["upload_s"] = time.time() - timing["train_end"]
    (job_dir / f"timing-rank{rank}.json").write_text(json.dumps(timing, indent=2) + "\n")
    sys.exit(timing["returncode"])


def latest_checkpoint(run_dir):
    found = [(int(m.group(1)), p) for p in Path(run_dir).glob("*.safetensors") if (m := CKPT.search(p.name))]
    if not found:
        sys.exit(f"no checkpoint_step_*.safetensors in {run_dir}")
    return max(found)


def deploy_config(run_config, init_config):
    """The run's config with M_0's dataloader block: deploy reads normalize_mode, action_mode and the camera layout
    from `dataloader`, which under the mixture would be nested per source."""
    import yaml

    cfg = yaml.safe_load(Path(run_config).read_text())
    cfg["rsi_train_dataloader"] = cfg["dataloader"]
    cfg["dataloader"] = yaml.safe_load(Path(init_config).read_text())["dataloader"]
    return yaml.safe_dump(cfg, sort_keys=False)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def generated_episodes(run_root, run_config):
    """{generated_episodes: {r<RR>: {task: episodes}}} of the generated data the run read, plus the dataset names."""
    import yaml

    generated = yaml.safe_load(Path(run_config).read_text())["dataloader"]["datasets"]["generated"]
    episodes = {}
    if generated["type"] == "robodojo_lerobot":
        rows = [lerobot_rows(run_root)[Path(d).name] for d in generated["dataset_dir"]]
        allow = generated.get("episode_allowlist")
        keep = json.loads(Path(allow).read_text()) if allow else None
        for r in rows:
            tasks = r["tasks"]
            if keep is not None:
                listed = json.loads((Path(run_root) / "lerobot" / r["name"] / "rsi_episodes.json").read_text())
                kept = set(keep[r["name"]])
                tasks = Counter(e["task"] for e in listed if e["episode_index"] in kept)
            for task, n in tasks.items():
                key = f"r{r['round']:02d}"
                episodes.setdefault(key, {})[task] = episodes.get(key, {}).get(task, 0) + n
        out = dict(generated_episodes=episodes, generated_datasets=[r["name"] for r in rows])
        return out | ({"episode_allowlist": allow} if allow else {})
    manifest = Path(run_root) / "generated" / "manifest.jsonl"
    for r in [json.loads(line) for line in manifest.read_text().splitlines()] if manifest.is_file() else []:
        episodes.setdefault(f"r{r['round']:02d}", {}).setdefault(r["task"], 0)
        episodes[f"r{r['round']:02d}"][r["task"]] += 1
    return dict(generated_episodes=episodes)


def latest_run(out):
    """The newest OpenWAM run dir in out/ (not the dlc-<job> log dirs train --backend dlc saves next to it)."""
    runs = sorted(p for p in Path(out).iterdir() if p.is_dir() and not p.name.startswith("dlc-"))
    if not runs:
        sys.exit(f"no run dir in {out}")
    return runs[-1]


def cmd_finalize(a):
    run_dir = latest_run(Path(a.work) / f"r{a.round:02d}")
    step, ckpt = latest_checkpoint(run_dir)
    init = Path(a.init)
    model = Path(a.work) / "models" / (a.name or f"M_{a.round}")
    model.mkdir(parents=True, exist_ok=True)
    (model / "config.yaml").write_text(deploy_config(run_dir / "config.yaml", init / "config.yaml"))
    shutil.copyfile(init / "normalization_stats.npy", model / "normalization_stats.npy")
    shutil.copytree(init / "tokenizer", model / "tokenizer", dirs_exist_ok=True)
    weights = model / ckpt.name
    os.replace(ckpt, weights)
    info = dict(round=a.round, init=str(init), run_dir=str(run_dir), step=step)
    info |= generated_episodes(a.run_root, run_dir / "config.yaml")
    info["sha256"] = sha256(weights)
    (model / "rsi_train.json").write_text(json.dumps(info, indent=2) + "\n")
    archive = Path(a.run_root) / "models" / model.name
    archive.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(model, archive, dirs_exist_ok=True)
    print(f"[rsi_train] {model} (step {step}, sha256 {info['sha256'][:12]}) archived to {archive}")


def cmd_push(a):
    """Copy a model dir to host:dir in parallel byte ranges of the weights, then compare sha256 on the far side."""
    model = Path(a.model)
    host, dest = a.dest.split(":", 1)
    target = f"{dest}/{model.name}"
    info = json.loads((model / "rsi_train.json").read_text())
    weights = model / f"checkpoint_step_{info['step']}.safetensors"
    small = [p.name for p in model.iterdir() if p != weights]
    subprocess.run(["ssh", host, f"mkdir -p {target}"], check=True)
    tar = subprocess.Popen(["tar", "cf", "-", "-C", str(model), *small], stdout=subprocess.PIPE)
    subprocess.run(["ssh", host, f"tar xf - -C {target}"], stdin=tar.stdout, check=True)
    block = 64 << 20
    blocks = -(-weights.stat().st_size // block)
    per = -(-blocks // a.streams)
    jobs = []
    for i in range(a.streams):
        rng = f"bs={block} skip={i * per} count={per}"
        remote = f"dd of={target}/{weights.name} bs={block} seek={i * per} count={per} iflag=fullblock"
        remote += " conv=notrunc status=none"
        jobs.append(subprocess.Popen(f"dd if={weights} {rng} status=none | ssh {host} '{remote}'", shell=True))
        time.sleep(2)  # sshd drops simultaneous handshakes beyond MaxStartups
    if any(j.wait() for j in jobs):
        sys.exit("push failed")
    far = subprocess.run(["ssh", host, f"sha256sum {target}/{weights.name}"], capture_output=True, text=True)
    if far.returncode or far.stdout.split()[0] != info["sha256"]:
        sys.exit(f"sha256 mismatch on {host}:{target}")
    print(f"[rsi_train] {model.name} on {host}:{target}, sha256 ok")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def run_args(p):
        p.add_argument("--run-root", required=True, help="<training.data_root>/rsi-<name> on the training host")
        p.add_argument("--round", type=int, required=True)
        p.add_argument("--init", required=True, help="M_{r-1} dir (config.yaml, safetensors, normalization_stats.npy)")
        p.add_argument("--work", default="/root/rsi-train/runs", help="local disk for the raw training output")

    p = sub.add_parser("stage", help="add accepted episodes of a round to generated/")
    run_args(p)
    p.add_argument("--lerobot", help="the round's LeRobot v3 release: a dir on this host or modelscope:<owner>/<repo>")
    p.add_argument("--name", help="--lerobot: dataset name under run-root/lerobot (default: the source's basename)")
    p.add_argument("--from", dest="from_host", help="SSH alias holding the episode dirs; pulled first")
    p.add_argument("--streams", type=int, default=3, help="dirs pulled at once")
    p.add_argument("src", nargs="*", help="HDF5: collect.py output dirs (episode_*.hdf5 + episode_*.json)")

    def train_args(p):
        run_args(p)
        p.add_argument("--official", default=OFFICIAL)
        p.add_argument("--generated", choices=("lerobot", "hdf5"), default="lerobot", help="staged generated data")
        p.add_argument("--mix-official", type=float, default=0.5, help="share of each batch from official data")
        p.add_argument("--steps", type=int, required=True, help="training.steps_per_round")
        p.add_argument("--save-steps", type=int, default=0, help="0: only the final save; a crash restarts the round")
        p.add_argument("--lr", type=float, default=2e-5)
        p.add_argument("--batch-size", type=int, default=16, help="per GPU; 16 peaks at 59 GB on an H20")
        p.add_argument("--grad-accum", type=int, default=1)
        p.add_argument("--grad-ckpt", action=argparse.BooleanOptionalAction, default=True)
        p.add_argument("--warmup-ratio", type=float, default=0.05)
        p.add_argument("--lr-min-ratio", type=float, default=0.1)
        p.add_argument("--workers", type=int, default=8, help="DataLoader workers per GPU")
        selection_args(p)
        p.add_argument("--episode-allowlist", help="(set by train from --selection for the pods)")
        p.add_argument("extra", nargs="*", help="further Hydra overrides")

    def selection_args(p):
        p.add_argument("--selection", default=str(SELECTION), help="training episode selection rules (v0.12)")
        p.add_argument("--official-frames", default=str(OFFICIAL_FRAMES), help="official-frames output")

    p = sub.add_parser("train", help="train M_r on official + generated/")
    train_args(p)
    p.add_argument("--gpus", default="0,1,2,3,4,5,6,7")
    p.add_argument("--backend", choices=("local", "dlc"), default="local")
    p.add_argument("--nodes", type=int, default=2, help="dlc: pods of 8 GPUs")
    p.add_argument("--global-batch", type=int, default=128, help="dlc: replaces --batch-size; 8 x 16 as on dsw-6")
    p.add_argument("--oss-root", default=f"{MOUNT}/chongzheng/rsi-dlc", help="dlc: data, models and job dirs")
    p.add_argument("--image", default="acr-gpu-registry-vpc.cn-beijing.cr.aliyuncs.com/gpu/sglang:jepa-wam")
    p.add_argument("--workspace", default=os.environ.get("PAI_WORKSPACE_ID", "419331"))
    p.add_argument("--resource-id", default="quotajz7caynwy4i", help="the workspace's Lingjun quota")
    p.add_argument("--data-source", default=DATA_SOURCE)
    p.add_argument("--cpus", type=int, default=160)
    p.add_argument("--memory", default="1600Gi")
    p.add_argument("--shm", default="256Gi")
    p.add_argument("--max-minutes", type=int, default=1440)
    p.add_argument("--poll", type=int, default=60, help="seconds between GetJob calls")
    p = sub.add_parser("dlc-worker", help="(run by train --backend dlc on each pod)")
    train_args(p)
    p.add_argument("--job-dir", required=True)
    p = sub.add_parser("select", help="write and print the episode selection train would use, without training")
    p.add_argument("--run-root", required=True)
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--out", required=True, help="dir for episode_allowlist.json, selection.json, selection.txt")
    p.add_argument("--official", default=OFFICIAL)
    p.add_argument("--mix-official", type=float, default=0.5)
    p.add_argument("--generated", default="lerobot", choices=("lerobot",))
    selection_args(p)
    p = sub.add_parser("official-frames", help="count the official dataset's frames per task into --official-frames")
    p.add_argument("--official", default=OFFICIAL)
    p.add_argument("--official-frames", default=str(OFFICIAL_FRAMES))
    p = sub.add_parser("finalize", help="assemble the deployable M_r and archive it under run-root/models")
    run_args(p)
    p.add_argument("--name", help="model dir name (default M_<round>)")
    p = sub.add_parser("push", help="copy a finalized model dir to the eval host")
    p.add_argument("--model", required=True)
    p.add_argument("--dest", required=True, help="<ssh alias>:<dir>")
    p.add_argument("--streams", type=int, default=8)
    a = ap.parse_args(argv)
    cmds = {"stage": cmd_stage, "train": cmd_train, "dlc-worker": cmd_dlc_worker}
    cmds |= {"finalize": cmd_finalize, "push": cmd_push, "official-frames": cmd_official_frames}
    cmds["select"] = lambda a: write_selection(a, a.out) or sys.exit(f"no selection before round {a.round}")
    cmds[a.cmd](a)


if __name__ == "__main__":
    main()
