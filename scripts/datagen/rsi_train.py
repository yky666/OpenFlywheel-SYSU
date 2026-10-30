"""RSI step 7 (rsi/AGENTS.md section 5.3): post-train OpenWAM on official + audited generated data, one model per round.

Runs on the training host (rsi.example.yaml `training.host`); every path below is on that host.

    # 1. add a round's audited episodes (collect.py output: episode_*.hdf5 + episode_*.json quality sidecars)
    python scripts/datagen/rsi_train.py stage --run-root /mnt/data/<user>/rsi/rsi-<name> --round 1 \
        --from 5090-2 /data/robodojo-runs/rsi-<name>/data/rounds/r1/episodes/<batch> ...
    # 2. train M_1 from M_0 (init: previous; data: cumulative), 8 GPUs
    python scripts/datagen/rsi_train.py train --run-root ... --round 1 --init <M_0 dir> --steps 3000
    # 3. assemble the deployable M_1 and copy it to the eval host
    python scripts/datagen/rsi_train.py finalize --run-root ... --round 1 --init <M_0 dir>
    python scripts/datagen/rsi_train.py push --model /root/rsi-train/runs/models/M_1 \
        --dest 5090-2:/data/robodojo-runs/rsi-<name>/models

Layout under --run-root: generated/<task>/arx_x5/data/episode_r<RR>_<NNNNNN>.hdf5 (cumulative over rounds, the
OpenWAM robodojo reader's layout), generated/manifest.jsonl (one line per staged episode), models/M_<r>/.
Training writes to --work on the local disk; ossfs only holds data and finished models.

The generated episodes are already in the official X5 trajectory format (scripts/datagen/CONTRACT.md), so staging only
keeps accepted episodes, renames them into that layout and validates them with the reader itself. Normalization stays
M_0's normalization_stats.npy for every round: generated poses outside its min-max range are reported, not refit.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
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


def cmd_stage(a):
    import numpy as np

    sys.path.insert(0, str(OPENWAM))
    run_root = Path(a.run_root)
    src = pull(a.from_host, a.src, run_root / "incoming" / f"r{a.round:02d}", a.streams) if a.from_host else a.src
    stats = np.load(Path(a.init) / "normalization_stats.npy", allow_pickle=True).item()["eef"]
    lo, hi = (np.asarray(stats[k])[list(POSITION_DIMS)] for k in ("min", "max"))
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


def train_overrides(a, init, out):
    stats = Path(init) / "normalization_stats.npy"
    ov = [
        f"hydra.searchpath=[file://{MIX_CONFIGS}]",
        "dataloader=rsi_mix",
        f"dataloader.datasets.official.dataset_dir={a.official}",
        f"dataloader.datasets.generated.dataset_dir={Path(a.run_root) / 'generated'}",
        f"dataloader.datasets.official.weight={a.mix_official}",
        f"dataloader.datasets.generated.weight={1 - a.mix_official}",
        f"training.finetune_ckpt_path={init}",
        f"training.output_path={out}",
        "training.num_epochs=null",
        f"training.max_steps={a.steps}",
        f"training.save_steps={a.save_steps}",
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
        ov.append(f"+dataloader.datasets.{source}.normalization_stats_path={stats}")
    return ov + a.extra


def cmd_train(a):
    out = Path(a.work) / f"r{a.round:02d}"
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=a.gpus, NPROC_PER_NODE=str(len(a.gpus.split(","))))
    env.setdefault("WANDB_MODE", "offline")
    cmd = ["bash", "scripts/train.sh", *train_overrides(a, a.init, out)]
    print("[rsi_train]", " ".join(cmd), flush=True)
    with open(out / "train.log", "ab") as log:
        sys.exit(subprocess.run(cmd, cwd=OPENWAM, env=env, stdout=log, stderr=subprocess.STDOUT).returncode)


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


def cmd_finalize(a):
    runs = sorted(p for p in (Path(a.work) / f"r{a.round:02d}").iterdir() if p.is_dir())
    run_dir = runs[-1]
    step, ckpt = latest_checkpoint(run_dir)
    init = Path(a.init)
    model = Path(a.work) / "models" / (a.name or f"M_{a.round}")
    model.mkdir(parents=True, exist_ok=True)
    (model / "config.yaml").write_text(deploy_config(run_dir / "config.yaml", init / "config.yaml"))
    shutil.copyfile(init / "normalization_stats.npy", model / "normalization_stats.npy")
    shutil.copytree(init / "tokenizer", model / "tokenizer", dirs_exist_ok=True)
    weights = model / ckpt.name
    os.replace(ckpt, weights)
    manifest = Path(a.run_root) / "generated" / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text().splitlines()] if manifest.is_file() else []
    episodes = {}
    for r in rows:
        episodes.setdefault(f"r{r['round']:02d}", {}).setdefault(r["task"], 0)
        episodes[f"r{r['round']:02d}"][r["task"]] += 1
    info = dict(round=a.round, init=str(init), run_dir=str(run_dir), step=step, generated_episodes=episodes)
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
    p.add_argument("--from", dest="from_host", help="SSH alias holding the episode dirs; pulled first")
    p.add_argument("--streams", type=int, default=3, help="dirs pulled at once")
    p.add_argument("src", nargs="+", help="collect.py output dirs (episode_*.hdf5 + episode_*.json)")
    p = sub.add_parser("train", help="train M_r on official + generated/")
    run_args(p)
    p.add_argument("--official", default=OFFICIAL)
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
    p.add_argument("--gpus", default="0,1,2,3,4,5,6,7")
    p.add_argument("extra", nargs="*", help="further Hydra overrides")
    p = sub.add_parser("finalize", help="assemble the deployable M_r and archive it under run-root/models")
    run_args(p)
    p.add_argument("--name", help="model dir name (default M_<round>)")
    p = sub.add_parser("push", help="copy a finalized model dir to the eval host")
    p.add_argument("--model", required=True)
    p.add_argument("--dest", required=True, help="<ssh alias>:<dir>")
    p.add_argument("--streams", type=int, default=8)
    a = ap.parse_args(argv)
    {"stage": cmd_stage, "train": cmd_train, "finalize": cmd_finalize, "push": cmd_push}[a.cmd](a)


if __name__ == "__main__":
    main()
