"""Release one RSI round as LeRobot v3.0 (rsi/AGENTS.md section 5.2): the episodes the referee audited go to one private
ModelScope dataset, the episodes that failed acceptance to a second one; the round's HDF5 is deleted only on order.

Run from a code run dir with XPolicyLab (and env_cfg/) next to this script; <run> is the RSI run root
(rsi-<name>/{referee,data}), datasets go to <run>/lerobot/rsi_<name>_round<NN>{,_rejected}:
    <lerobot python> scripts/datagen/rsi_release.py --run <run> --round 1 export [--only accepted|rejected]
    <modelscope python> scripts/datagen/rsi_release.py --run <run> --round 1 upload
    python scripts/datagen/rsi_release.py --run <run> --round 1 registry   # merge release records into registry.json
    python scripts/datagen/rsi_release.py --run <run> --round 1 delete [--delete-hdf5 --confirm <accepted repo name>]
export checks the submission against the referee's audit.json (same batches and counts, all passed; episodes the audit
lists as too_long, v0.12, go to the rejected dataset with the reason in rsi_episodes.json), converts with
XPolicyLab's official converter (export.convert), then checks every episode against its HDF5: length, instruction,
state and action arrays bit for bit, first and last frame of every camera decoded and close to the source JPEG. It
writes rsi_episodes.json (per episode: batch, task, level combo, layout seed and id, HDF5 sha256, quality sidecar),
final_validation.json and sha256.json. upload creates private repos, verifies them file by file (upload.py) and that
anonymous access gets 404, and writes <name>.release.json next to the dataset (its registry entry). delete lists the
round's HDF5 and only removes them with both flags.
"""

import argparse
from datetime import date
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.datagen import audit, export  # noqa: E402
from scripts.datagen.upload import local_files  # noqa: E402

SAME = ("fps", "cameras", "state_keys", "physics_dt")
# Mean absolute difference (0-255) allowed between a decoded video frame and its source JPEG; AV1 CRF 18 stays near 1.
FRAME_TOLERANCE = 6.0
MODELSCOPE = "https://www.modelscope.cn"
REGISTRY = ROOT / "scripts/datagen/registry.json"


def repo_names(run, round_):
    base = "rsi_" + run.name.removeprefix("rsi-").replace("-", "_") + f"_round{round_:02d}"
    return base, base + "_rejected"


def batch_info(batch):
    return dict(
        batch=batch["name"],
        task=batch["task"],
        combo=batch["combo"],
        levels=batch["levels"],
        explores=batch["explores"],
        batch_seed=batch["seed"],
        batch_env_cfg=batch["env_cfg"],
    )


def accepted(submission):
    """[(hdf5, quality, batch info)] for every submitted episode, in submission order."""
    records = []
    for b in submission["batches"]:
        for name in b["episodes"]:
            path = Path(b["episode_dir"].split(":", 1)[-1]) / name  # "<host>:<dir>" when collected elsewhere
            quality = json.loads(path.with_suffix(".json").read_text())
            if quality["accepted"] is not True or quality["task"] != b["task"]:
                raise ValueError(f"{path} is not an accepted {b['task']} episode")
            records.append((path, quality, batch_info(b)))
    return records


def rejected(round_dir, submission):
    """[(hdf5, quality, batch info)] for the recorded rejected episodes, and the sidecars that have no HDF5."""
    batches = {b["name"]: b for b in submission["batches"]}
    records, unrecorded = [], []
    for sidecar in sorted((round_dir / "rejected").glob("*/episode_*.json")):
        quality = json.loads(sidecar.read_text())
        if quality["accepted"]:
            raise ValueError(f"{sidecar} is under rejected/ but accepted")
        path = sidecar.with_suffix(".hdf5")
        if path.exists():
            records.append((path, quality, batch_info(batches[sidecar.parent.name])))
        else:
            unrecorded.append(str(sidecar.relative_to(round_dir)))
    return records, unrecorded


def check_audit(submission, report, records):
    """Problems that stop the release: the accepted episodes must be exactly the batches the referee passed, less the
    episodes it rejected as too long."""
    problems = []
    too_long = sum(len(d.get("too_long", [])) for d in report["detail"])
    if report["accepted"] is not True or report["rejected_batches"]:
        problems.append(f"round not accepted by the referee (rejected batches {report['rejected_batches']})")
    detail = {d["batch"]: d for d in report["detail"]}
    names = [b["name"] for b in submission["batches"]]
    if sorted(detail) != sorted(names):
        problems.append(f"audited batches {sorted(detail)} differ from submitted {sorted(names)}")
    for b in submission["batches"]:
        d = detail.get(b["name"])
        n = len(b["episodes"]) - len(d.get("too_long", [])) if d else 0
        if d and (not d["passed"] or d["episodes"] != n):
            problems.append(
                f"{b['name']}: passed {d['passed']}, {d['episodes']} audited, {n} submitted and not too long"
            )
    frames = sum(q["frames"] for _, q, _ in records)
    if not report["episodes"] == submission["accepted"] - too_long == len(records) - too_long:
        counts = f"{report['episodes']} audited, {submission['accepted']} submitted, {len(records)} found, "
        counts += f"{too_long} too long"
        problems.append(f"episodes: {counts}")
    if frames != submission["accepted_frames"]:
        problems.append(f"frames: submitted {submission['accepted_frames']}, sidecars {frames}")
    return problems


def split_too_long(records, report):
    """(kept, too long): accepted records less those the audit rejected as too long (v0.12), which carry the reason."""
    listed = {(d["batch"], e["episode"]): e for d in report["detail"] for e in d.get("too_long", [])}
    kept, moved = [], []
    for path, quality, info in records:
        e = listed.get((info["batch"], path.name))
        if e is None:
            kept.append((path, quality, info))
            continue
        reason = f"{e['frames']} frames > {e['limit']:g} ({report['max_len_ratio']} x the task's step_lim)"
        moved.append((path, quality, info | dict(referee_reject="too_long", reject_reason=reason)))
    return kept, moved


def unreadable(path, quality):
    """Why the HDF5 cannot be converted as recorded (missing keys, lengths unlike the sidecar's), or None."""
    import h5py

    try:
        with h5py.File(path, "r") as f:
            lengths = {f[f"{g}/{k}s"].shape[0] for g in ("state", "action") for k in quality["state_keys"]}
            lengths |= {f[f"vision/{c}/colors"].shape[0] for c in quality["cameras"]}
            f["instruction"][()]
    except (OSError, KeyError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None if lengths == {quality["frames"]} else f"lengths {sorted(lengths)}, sidecar frames {quality['frames']}"


def columns(dataset_dir, keys):
    """Whole-dataset parquet columns as arrays, rows ordered by the global frame index."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pq.read_table(dataset_dir / "data", columns=["index", *keys])
    order = np.argsort(table.column("index").to_numpy())
    if not np.array_equal(table.column("index").to_numpy()[order], np.arange(len(order))):
        raise ValueError(f"{dataset_dir}: frame index is not 0..{len(order) - 1}")
    out = {}
    for key in keys:
        column = table.column(key).combine_chunks()
        if pa.types.is_list(column.type) or pa.types.is_fixed_size_list(column.type):
            out[key] = np.asarray(column.flatten()).reshape(len(column), -1)[order]
        else:
            out[key] = column.to_numpy()[order]
    return out


def video_frames(path, cache):
    """Sorted frame timestamps (s) of a video file, from its packets."""
    import av

    if path not in cache:
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            pts = [p.pts for p in container.demux(stream) if p.pts is not None]
            cache[path] = np.sort(np.array(pts, dtype=float) * float(stream.time_base))
    return cache[path]


def check_episodes(dataset_dir, name, records, first):
    """Episodes first.. of the dataset against `records`: (largest pixel difference, HDF5 sha256s, problems)."""
    import h5py
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    from XPolicyLab.utils.process_data import decode_image_bit

    dataset = LeRobotDataset(name, root=dataset_dir)
    table = columns(dataset_dir, ["observation.state", "action", "episode_index", "frame_index"])
    worst, sums, problems, cache = 0.0, [], [], {}
    for index, (path, quality, _) in enumerate(records, first):
        meta = dataset.meta.episodes[index]
        start, end, n = int(meta["dataset_from_index"]), int(meta["dataset_to_index"]), quality["frames"]
        where = f"Episode {index} ({path})"
        sums.append(audit.sha256(path))
        if end - start != n or list(meta["tasks"]) != [quality["instruction"]]:
            problems.append(f"{where}: length or instruction differs")
            continue
        if (
            not (table["episode_index"][start:end] == index).all()
            or not (table["frame_index"][start:end] == np.arange(n)).all()
        ):
            problems.append(f"{where}: rows {start}..{end} are not its frames")
            continue
        for key in export.CAMERAS:
            video = dataset_dir / dataset.meta.video_path.format(
                video_key=f"observation.images.{key}",
                chunk_index=int(meta[f"videos/observation.images.{key}/chunk_index"]),
                file_index=int(meta[f"videos/observation.images.{key}/file_index"]),
            )
            low, high = (float(meta[f"videos/observation.images.{key}/{b}_timestamp"]) for b in ("from", "to"))
            times, half = video_frames(video, cache), 0.5 / dataset.fps
            count = int(((times >= low - half) & (times < high - half)).sum())
            if count != n:
                problems.append(f"{where} {key}: {count} video frames, {n} rows")
        if len(cache) > 6:
            cache.clear()
        with h5py.File(path, "r") as f:
            for group, key in (("state", "observation.state"), ("action", "action")):
                source = np.concatenate([f[f"{group}/{k}s"][()] for k in quality["state_keys"]], axis=1)
                if source.dtype != np.float32 or not np.array_equal(table[key][start:end], source):
                    problems.append(f"{where}: {key} differs from the HDF5")
            picks = sorted({int(i) for i in np.linspace(0, n - 1, 5).round()} | {n // 2})
            jpegs = {c: [f[f"vision/{c}/colors"][i] for i in picks] for c in quality["cameras"]}
        for which, offset in enumerate(picks):
            frame = dataset[start + offset]
            for key, camera in export.CAMERAS.items():
                video = frame[f"observation.images.{key}"].numpy().transpose(1, 2, 0) * 255
                diff = float(np.abs(video - decode_image_bit(jpegs[camera][which])).mean())
                if diff > FRAME_TOLERANCE:
                    problems.append(f"{where} {key} frame {offset}: mean pixel difference {diff:.2f}")
                worst = max(worst, diff)
    print(f"verified {name} episodes {first}..{first + len(records) - 1}", flush=True)
    return worst, sums, problems


def verify(dataset_dir, name, records, workers=1):
    """Every episode against its HDF5, in `workers` processes; returns the verification summary and HDF5 sha256s."""
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing

    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    dataset = LeRobotDataset(name, root=dataset_dir)
    frames = sum(q["frames"] for _, q, _ in records)
    if (dataset.num_episodes, dataset.num_frames, dataset.fps) != (len(records), frames, records[0][1]["fps"]):
        raise ValueError(f"{name}: {dataset.num_episodes} episodes / {dataset.num_frames} frames, expected {frames}")
    size = -(-len(records) // workers)
    firsts = list(range(0, len(records), size))
    with ProcessPoolExecutor(len(firsts), mp_context=multiprocessing.get_context("spawn")) as pool:
        parts = [(dataset_dir, name, records[i : i + size], i) for i in firsts]
        results = list(pool.map(check_episodes, *zip(*parts, strict=True)))
    worst = max(r[0] for r in results)
    sums = [s for r in results for s in r[1]]
    problems = [p for r in results for p in r[2]]
    if problems:
        raise ValueError(f"{name}: {len(problems)} problems\n" + "\n".join(problems[:100]))
    summary = dict(
        status="verified",
        episodes=dataset.num_episodes,
        frames=dataset.num_frames,
        fps=dataset.fps,
        state_action="bit-identical to the HDF5 for every frame",
        video_frames=f"video frames of {len(export.CAMERAS)} cameras == rows == HDF5 length for every episode",
        images=f"frames 0, n/4, n/2, 3n/4, n-1 of {len(export.CAMERAS)} cameras decoded and compared with the HDF5",
        max_mean_pixel_difference=round(worst, 3),
        frame_tolerance=FRAME_TOLERANCE,
    )
    return summary, sums


def card(name, kind, records, verification, report, revision):
    tasks = {}
    for _, q, info in records:
        tasks.setdefault(q["task"], []).append(info["batch"])
    lines = "\n".join(f"| `{t}` | {len(b)} | {len(set(b))} |" for t, b in sorted(tasks.items()))
    versions = ", ".join(sorted({f"`{q['acceptance_version']}`" for _, q, _ in records}))
    audited = (
        f"Referee audit of round {report['round']}: accepted {report['accepted']}, {report['episodes']} episodes, "
        f"exploration share {report['exploration_share']:.3f}; copy in `rsi/audit.json`."
        if kind == "accepted"
        else f"Episodes the task acceptance ({versions}) rejected, and accepted ones the referee audit rejected as "
        "longer than 0.8 x the task's eval step limit (`referee_reject: too_long`); reasons in `rsi_episodes.json`. "
        "Not for training as demonstrations."
    )
    return f"""# {name}

RSI round {report["round"]} {kind} episodes: dual ARX X5 demonstrations generated in RoboDojo simulation by the
scripted experts, recorded in the XPolicyLab trajectory format and converted with XPolicyLab's official LeRobot v3.0
converter (AV1 video).

- Episodes / frames / fps: {verification["episodes"]} / {verification["frames"]} / {verification["fps"]}
- {audited}
- Acceptance: {versions}. Every episode is listed in `rsi_episodes.json` in dataset order (`episode_index`) with
  its batch, task, axis / level combo, batch seed, layout seed / id / file / sha256, collection env config, instruction,
  frames, source HDF5 path and sha256, and its full quality sidecar.
- Verification: {verification["state_action"]}; {verification["video_frames"]}; {verification["images"]}
  (largest mean pixel difference to the source JPEG {verification["max_mean_pixel_difference"]}). `sha256.json` covers
  every file.
- Code: release {revision}; collection commits in the quality sidecars.

| Task | Episodes | Batches |
| :-- | --: | --: |
{lines}

## Features

- `observation.state`, `action` (14): left arm joints 1-6 (rad), left gripper, right arm joints 1-6, right gripper
  (converter motor names `left_joint_0..6`, `right_joint_0..6`), the HDF5's `state/*_joint_states` and
  `action/*_joint_states` concatenated unchanged; arm actions are joint position targets.
- `observation.images.cam_high` (HDF5 `cam_head`), `cam_left_wrist`, `cam_right_wrist`: RGB video. The instruction is
  the LeRobot task of each episode.
"""


def stage(name, records):
    """data/<name>/rsi/arx_x5/data/episode_<i>.hdf5 links, the converter's input in dataset order."""
    inputs = ROOT / "data" / name / "rsi" / "arx_x5" / "data"
    inputs.mkdir(parents=True)
    for index, (path, _, _) in enumerate(records):
        (inputs / f"episode_{index:06d}.hdf5").symlink_to(path.resolve())
    return f"{name}.rsi.arx_x5"


def convert(name, records, output, shards):
    """The official converter, on `shards` contiguous slices in parallel joined by LeRobot's aggregate_datasets."""
    if shards == 1:
        export.convert(stage(name, records), name, len(records), output)
        shutil.rmtree(ROOT / "data" / name)
        return
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing

    work, size = output / f"{name}.shards", -(-len(records) // shards)
    parts = [records[i : i + size] for i in range(0, len(records), size)]
    names = [f"{name}_shard{k:03d}" for k in range(len(parts))]
    jobs = [(stage(n, part), n, len(part), work) for n, part in zip(names, parts, strict=True)]
    # Not multiprocessing.Pool: its daemonic workers cannot start LeRobot's image writer processes.
    with ProcessPoolExecutor(len(jobs), mp_context=multiprocessing.get_context("spawn")) as pool:
        list(pool.map(export.convert, *zip(*jobs, strict=True)))
    from lerobot.datasets.aggregate import aggregate_datasets

    aggregate_datasets(names, name, roots=[work / n for n in names], aggr_root=output / name)
    for n in names:
        shutil.rmtree(ROOT / "data" / n)
    shutil.rmtree(work)


def export_dataset(name, kind, records, output, report, revision, extra, attach, verify_only=False, shards=1):
    """Convert (verify_only: reuse an earlier conversion that failed verification), verify, write the release files."""
    dataset_dir, staging = output / name, ROOT / "data" / name
    mixed = [k for k in SAME if len({json.dumps(q[k]) for _, q, _ in records}) > 1]
    if mixed:
        raise SystemExit(f"{name}: episodes disagree on {mixed}")
    if not verify_only:
        if dataset_dir.exists() or staging.exists():
            raise SystemExit(f"{dataset_dir} or {staging} already exists")
        convert(name, records, output, shards)
    else:
        shutil.rmtree(dataset_dir / "rsi", ignore_errors=True)
    verification, sums = verify(dataset_dir, name, records, max(shards, 1))
    verification |= extra
    episodes = [
        dict(
            episode_index=index,
            **info,
            layout_seed=q.get("layout_seed"),
            layout_id=q.get("layout_id"),
            layout_file=q.get("layout_file"),
            layout_sha256=q.get("layout_sha256"),
            env_cfg=q["env_cfg"],
            instruction=q["instruction"],
            frames=q["frames"],
            accepted=q["accepted"],
            failure=q.get("failure"),
            source=str(path),
            hdf5_sha256=sha,
            quality=q,
        )
        for index, ((path, q, info), sha) in enumerate(zip(records, sums, strict=True))
    ]
    (dataset_dir / "rsi_episodes.json").write_text(json.dumps(episodes, indent=1) + "\n")
    (dataset_dir / "export_verification.json").write_text(json.dumps(verification, indent=2) + "\n")
    (dataset_dir / "README.md").write_text(card(name, kind, records, verification, report, revision))
    final = dict(
        status="validated",
        kind=kind,
        acceptance_version=", ".join(sorted({q["acceptance_version"] for _, q, _ in records})),
        export=verification,
        audit=dict(round=report["round"], referee_accepted=report["accepted"], referee_episodes=report["episodes"]),
        revision=revision,
        converter=dict(path=str(export.CONVERTER), sha256=audit.sha256(export.CONVERTER)),
    )
    (dataset_dir / "final_validation.json").write_text(json.dumps(final, indent=2) + "\n")
    (dataset_dir / "rsi").mkdir()
    for key, source in attach.items():
        shutil.copy2(source, dataset_dir / "rsi" / f"{key}.json")
    audit.write_checksums(dataset_dir)
    print(json.dumps(dict(name=name, **{k: v for k, v in verification.items() if not isinstance(v, list)})), flush=True)


def anonymous_status(repo):
    try:
        with urllib.request.urlopen(f"{MODELSCOPE}/api/v1/datasets/{repo}", timeout=60) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def upload(dataset_dir, name, verify_only=False, token_file=None):
    """upload.py check, upload, verify (verify_only: check, verify); returns the verify report."""
    report = {}
    for mode in ("check", "verify") if verify_only else ("check", "upload", "verify"):
        cmd = [sys.executable, str(ROOT / "scripts/datagen/upload.py"), "--dataset", str(dataset_dir), "--name", name]
        cmd += ["--token-file", str(token_file)] if token_file else []
        result = subprocess.run([*cmd, mode], capture_output=True, text=True)
        lines = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        print(*(json.dumps(line) for line in lines), sep="\n", flush=True)
        if result.returncode or not lines:
            raise SystemExit(f"upload.py {mode} failed for {name}:\n{result.stderr[-3000:]}")
        report |= lines[-1]
    return report


def release_record(dataset_dir, name, kind, run, host, remote, anonymous):
    final = json.loads((dataset_dir / "final_validation.json").read_text())
    episodes = json.loads((dataset_dir / "rsi_episodes.json").read_text())
    counts = {}
    for e in episodes:
        counts[e["task"]] = counts.get(e["task"], 0) + 1
    v = final["export"]
    size = sum(p.stat().st_size for p in local_files(dataset_dir).values())
    record = dict(
        name=name,
        status="released",
        created=date.today().isoformat(),
        task=f"RSI {run.name} round {final['audit']['round']} {kind}: "
        + ", ".join(f"{t} {c}" for t, c in sorted(counts.items())),
        scene="RoboDojo dual-X5 table scenes with the round's generalization batches (rsi_episodes.json: combo)",
        env_cfg=", ".join(sorted({e["env_cfg"] for e in episodes})),
        episodes=v["episodes"],
        frames=v["frames"],
        fps=v["fps"],
        format="LeRobot v3.0 from scripts/datagen/rsi_release.py (XPolicyLab converter, AV1); state/action 14 "
        "(X5 arm 6 + gripper per side); images cam_high / cam_left_wrist / cam_right_wrist",
        acceptance=f"{final['acceptance_version']}; "
        + (
            f"referee audit round {final['audit']['round']} passed ({final['audit']['referee_episodes']} episodes)"
            if kind == "accepted"
            else f"failed acceptance or too long for the eval step limit ({v.get('too_long', 0)} episodes); "
            f"{len(v.get('unrecorded', []))} rejected attempts without a recording and "
            f"{len(v.get('unconverted', []))} unreadable HDF5 not included"
        ),
        code=f"release {final['revision']}; collection "
        + ", ".join(sorted({e["quality"]["revision"]["commit"][:7] for e in episodes if e["quality"].get("revision")})),
        layouts="per episode in rsi_episodes.json (batch seeds "
        + ", ".join(str(s) for s in sorted({e["batch_seed"] for e in episodes}))
        + "), split=train",
        location=dict(host=host, run=str(run), path=str(dataset_dir.relative_to(run))),
        published=f"ModelScope dataset {remote['repo']} (private, anonymous API {anonymous}), "
        f"{remote['local_files']} files checked against local size and sha256",
        size_bytes=size,
        validation=f"{v['state_action']}; {v['video_frames']}; {v['images']}, largest mean pixel difference "
        f"{v['max_mean_pixel_difference']}; HDF5 sha256 per episode",
    )
    return record


def merge(registry, record):
    """Registry with `record` replacing the entry of the same name, or inserted first."""
    datasets = [d for d in registry["datasets"] if d["name"] != record["name"]]
    return dict(registry, datasets=[record, *datasets])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=Path, required=True, help="RSI run root (rsi-<name>/)")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--output", type=Path, help="default <run>/lerobot")
    parser.add_argument("mode", choices=("export", "upload", "registry", "delete"))
    parser.add_argument("--only", choices=("accepted", "rejected"), help="export or upload one of the two datasets")
    parser.add_argument("--limit", type=int, help="export only the first N episodes (dry runs into a scratch --output)")
    parser.add_argument("--shards", type=int, default=1, help="export: parallel converter processes")
    parser.add_argument("--audit", type=Path, help="referee audit.json (default <run>/referee/rounds/r<N>/audit.json)")
    parser.add_argument("--verify-only", action="store_true", help="re-verify (export) / only verify the repo (upload)")
    parser.add_argument("--revision", help="release code commit (default: git, else the REVISION file)")
    parser.add_argument("--host", default="5090-2", help="SSH alias recorded in the registry")
    parser.add_argument("--token-file", type=Path, help="upload: ModelScope token that can create the repos")
    parser.add_argument("--delete-hdf5", action="store_true")
    parser.add_argument("--confirm", help="the accepted repo name, required with --delete-hdf5")
    args = parser.parse_args()
    run = args.run.resolve()
    output = (args.output or run / "lerobot").resolve()
    round_dir = run / "data/rounds" / f"r{args.round}"
    names = dict(zip(("accepted", "rejected"), repo_names(run, args.round), strict=True))
    kinds = [args.only] if args.only else list(names)

    if args.mode == "export":
        # LeRobot's encoder writes each episode's video to the temp dir first; a full root disk silently drops episodes.
        os.environ.setdefault("TMPDIR", str(output / ".tmp"))
        Path(os.environ["TMPDIR"]).mkdir(parents=True, exist_ok=True)
        revision = args.revision or revision_of_checkout()
        submission = json.loads((round_dir / "submission.json").read_text())
        audit_path = args.audit or run / "referee/rounds" / f"r{args.round}" / "audit.json"
        report = json.loads(audit_path.read_text())
        good = accepted(submission)
        problems = check_audit(submission, report, good)
        if problems:
            raise SystemExit("Not releasing:\n" + "\n".join(problems))
        good, too_long = split_too_long(good, report)
        bad, unrecorded = rejected(round_dir, submission)
        unconverted = [(str(p), why) for p, q, _ in bad if (why := unreadable(p, q))]
        bad = [r for r in bad if str(r[0]) not in dict(unconverted)]
        broken = [(str(p), why) for p, q, _ in good + too_long if (why := unreadable(p, q))]
        bad += too_long
        if broken:
            raise SystemExit(f"Unreadable accepted episodes: {broken}")
        output.mkdir(parents=True, exist_ok=True)
        for kind in kinds:
            records = (good if kind == "accepted" else bad)[: args.limit]
            extra = {} if kind == "accepted" else dict(unrecorded=unrecorded, unconverted=unconverted)
            extra |= {} if kind == "accepted" else dict(too_long=len(too_long))
            attach = dict(submission=round_dir / "submission.json")
            if kind == "accepted":
                attach["audit"] = audit_path
            options = dict(verify_only=args.verify_only, shards=args.shards)
            export_dataset(names[kind], kind, records, output, report, revision, extra, attach, **options)
    elif args.mode == "upload":
        for kind in kinds:
            dataset_dir = output / names[kind]
            remote = upload(dataset_dir, names[kind], args.verify_only, args.token_file)
            anonymous = anonymous_status(remote["repo"])
            if anonymous != 404:
                raise SystemExit(f"{remote['repo']} answers {anonymous} without login; make it private")
            record = release_record(dataset_dir, names[kind], kind, run, args.host, remote, anonymous)
            (output / f"{names[kind]}.release.json").write_text(json.dumps(record, indent=2) + "\n")
            print(json.dumps(record), flush=True)
    elif args.mode == "registry":
        registry = json.loads(REGISTRY.read_text())
        for kind in kinds:
            registry = merge(registry, json.loads((output / f"{names[kind]}.release.json").read_text()))
        REGISTRY.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n")
    else:
        delete(output, names, round_dir, args.delete_hdf5 and args.confirm == names["accepted"])


def delete(output, names, round_dir, really):
    """The round's HDF5 once both datasets are released; lists them unless `really`."""
    paths = []
    for name in names.values():
        record = json.loads((output / f"{name}.release.json").read_text())
        if record["status"] != "released" or "anonymous API 404" not in record["published"]:
            raise SystemExit(f"{name} is not released")
        paths += [e["source"] for e in json.loads((output / name / "rsi_episodes.json").read_text())]
        verification = json.loads((output / name / "export_verification.json").read_text())
        paths += [p for p, _ in verification.get("unconverted", [])]
    paths = sorted({Path(p) for p in paths if Path(p).is_relative_to(round_dir) and Path(p).exists()})
    size = sum(p.stat().st_size for p in paths)
    print(f"{'Deleting' if really else 'Would delete'} {len(paths)} HDF5 files, {size / 1e9:.1f} GB under {round_dir}")
    if really:
        for path in paths:
            path.unlink()


def revision_of_checkout():
    result = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
    if result.returncode == 0:
        return result.stdout.strip()
    revision = ROOT / "REVISION"
    return revision.read_text().strip() if revision.exists() else "unknown"


if __name__ == "__main__":
    main()
