"""Check that OpenWAM's `robodojo_lerobot` reader yields the samples of its `robodojo` HDF5 reader on a released round.

Reads a LeRobot v3 dataset written by rsi_release.py (or export.py) and the HDF5 episodes its rsi_episodes.json
(collection_quality.json) lists as sources, builds both OpenWAM readers over the same episodes and compares:
- window index (episode, start) of every sample: identical;
- EEF20 of every frame (raw and normalized with --stats): within --atol;
- full samples (action, proprio, masks, prompt, frame range) of --windows windows per episode, first and last
  (padded) included;
- the rendered model views of those samples and the native camera frames behind them: mean absolute difference
  (0-255) and PSNR of decoded video against the HDF5 JPEG.
Run where the HDF5 still exists, in an env with h5py, torch, PyAV and pyarrow (e.g. robodojo-lerobot on 5090-2):
    python scripts/datagen/rsi_lerobot_check.py --dataset <run>/lerobot/rsi_<name>_round01 \
        --stats <M_0>/normalization_stats.npy --out <dataset>_reader_check.json
Exits non-zero if anything but the images differs.
"""

import argparse
import json
import math
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OPENWAM = ROOT / "XPolicyLab" / "policy" / "OpenWAM" / "OpenWAM"


def sources(dataset):
    """[(episode_index, task, hdf5)] of a release, from its sidecar."""
    rsi = dataset / "rsi_episodes.json"
    if rsi.is_file():
        rows = json.loads(rsi.read_text())
        return [(int(r["episode_index"]), r["task"], Path(r["source"])) for r in rows]
    rows = json.loads((dataset / "collection_quality.json").read_text())
    return [(i, r["task"], Path(r["raw"])) for i, r in enumerate(rows)]


def formal_layout(rows, root):
    """Symlink the sources as <root>/<task>/arx_x5/data/episode_<index>.hdf5: the HDF5 reader's layout and order."""
    for index, task, h5 in rows:
        d = root / task / "arx_x5" / "data"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"episode_{index:06d}.hdf5").symlink_to(h5)
    return root


def image_metrics(a, b):
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    mse = float(((a - b) ** 2).mean())
    return float(np.abs(a - b).mean()), (math.inf if mse == 0 else 10 * math.log10(255.0**2 / mse))


def summary(values):
    v = np.asarray(values, dtype=np.float64)
    return dict(mean=round(float(v.mean()), 3), min=round(float(v.min()), 3), max=round(float(v.max()), 3), n=len(v))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", type=Path, required=True, help="LeRobot v3 dataset dir")
    ap.add_argument("--stats", type=Path, required=True, help="robodojo normalization_stats.npy (e.g. M_0's)")
    ap.add_argument("--openwam", type=Path, default=OPENWAM, help="OpenWAM checkout with robodojo_lerobot")
    ap.add_argument("--windows", type=int, default=4, help="full samples compared per episode")
    ap.add_argument("--atol", type=float, default=1e-5, help="EEF20 tolerance, metres / rot6d units / gripper")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    sys.path.insert(0, str(a.openwam))
    import h5py
    from openwam.dataloader.robodojo import MultiTaskRoboDojoDataset, read_calibrated_eef20
    from openwam.dataloader.robodojo_lerobot import (
        LEROBOT_CAMERAS,
        MultiTaskRoboDojoLeRobotDataset,
        lerobot_state_to_eef20,
        load_lerobot_episodes,
    )
    from openwam.dataloader.utils.video_io import decode_video_frames

    from XPolicyLab.utils.process_data import decode_image_bit

    t0 = time.time()
    rows = sources(a.dataset)
    episodes = {e.episode_index: e for e in load_lerobot_episodes(a.dataset)}
    common = dict(normalization_stats_path=str(a.stats), unify_action_map=["0-9", "34-43"], split="val")
    with tempfile.TemporaryDirectory() as tmp:
        h5_reader = MultiTaskRoboDojoDataset(formal_layout(rows, Path(tmp)), **common)
        lr_reader = MultiTaskRoboDojoLeRobotDataset(a.dataset, **common)
        problems, report = [], dict(dataset=str(a.dataset), episodes=len(rows), stats=str(a.stats))
        report["tasks"] = {t: sum(1 for _, task, _ in rows if task == t) for t in sorted({r[1] for r in rows})}
        if h5_reader.tasks != lr_reader.tasks or len(h5_reader) != len(lr_reader):
            problems.append(
                f"tasks/len: hdf5 {h5_reader.tasks} {len(h5_reader)}, lerobot {lr_reader.tasks} {len(lr_reader)}"
            )
        windows = [w for d in h5_reader._sub_datasets for w in d._window_index]
        if windows != [w for d in lr_reader._sub_datasets for w in d._window_index]:
            problems.append("window index differs")
        report["windows"] = len(windows)

        normalizer = h5_reader._sub_datasets[0]._normalizer
        raw_err, norm_err, frames = np.zeros(20), np.zeros(20), 0
        for index, task, h5 in rows:
            want = read_calibrated_eef20(h5, h5_reader.calibration)
            got = lerobot_state_to_eef20(episodes[index].state, lr_reader.calibration)
            if want.shape != got.shape:
                problems.append(f"episode {index}: EEF20 {got.shape} vs HDF5 {want.shape}")
                continue
            raw_err = np.maximum(raw_err, np.abs(got - want).max(0))
            norm_err = np.maximum(norm_err, np.abs(normalizer.normalize(got) - normalizer.normalize(want)).max(0))
            frames += len(want)
        report["eef20_frames"] = frames
        report["eef20_max_abs_raw"] = dict(
            xyz=float(raw_err[[0, 1, 2, 10, 11, 12]].max()),
            rot6d=float(raw_err[[*range(3, 9), *range(13, 19)]].max()),
            gripper=float(raw_err[[9, 19]].max()),
        )
        report["eef20_max_abs_normalized"] = float(norm_err.max())
        if raw_err.max() > a.atol:
            problems.append(f"EEF20 differs by up to {raw_err.max():.2e} > {a.atol}")

        sample_err, view, native, checked = 0.0, [], {c: [] for c in LEROBOT_CAMERAS}, 0
        for d_h5, d_lr in zip(h5_reader._sub_datasets, lr_reader._sub_datasets):
            starts = {}
            for i, (e, s) in enumerate(d_h5._window_index):
                starts.setdefault(e, []).append(i)
            for e, ids in starts.items():
                pick = sorted({ids[0], ids[-1], *ids[:: max(1, len(ids) // max(1, a.windows - 1))][: a.windows]})
                for i in pick:
                    x, y = d_h5[i], d_lr[i]
                    for key in ("action_mask", "video_mask", "proprio_mask"):
                        if not bool((x[key] == y[key]).all()):
                            problems.append(f"{d_h5.task_name} window {i}: {key} differs")
                    for key in ("prompt", "start_frame", "end_frame", "episode_length", "task_name"):
                        if x[key] != y[key]:
                            problems.append(f"{d_h5.task_name} window {i}: {key} {x[key]!r} vs {y[key]!r}")
                    for key in ("action", "proprio"):
                        sample_err = max(sample_err, float((x[key] - y[key]).abs().max()))
                    view += [image_metrics(p, q) for p, q in zip(x["video"], y["video"])]
                    checked += 1
                episode = d_lr._lerobot_episodes[e]
                last = len(episode.state) - 1
                with h5py.File(d_h5._episode_files[e], "r") as f:
                    for camera, key in LEROBOT_CAMERAS.items():
                        jpegs = f[f"vision/{camera}/colors"]
                        path, first = episode.videos[camera]
                        h, w = episode.frame_size[camera]
                        idx = sorted({0, last // 2, last})
                        decoded = decode_video_frames(path, [first + j for j in idx], h, w)
                        native[camera] += [image_metrics(decode_image_bit(jpegs[j]), v) for j, v in zip(idx, decoded)]
        report["samples_checked"] = checked
        report["sample_max_abs_action_proprio_normalized"] = sample_err
        if sample_err > max(a.atol, report["eef20_max_abs_normalized"]) * 10:
            problems.append(f"sample action/proprio differ by {sample_err:.2e}")
        report["rendered_view"] = dict(
            mean_abs_diff=summary([m for m, _ in view]), psnr_db=summary([p for _, p in view if p != math.inf])
        )
        report["native_frames"] = {
            c: dict(mean_abs_diff=summary([m for m, _ in v]), psnr_db=summary([p for _, p in v if p != math.inf]))
            for c, v in native.items()
        }
    report["problems"] = problems
    report["seconds"] = round(time.time() - t0, 1)
    text = json.dumps(report, indent=2)
    print(text)
    if a.out:
        a.out.write_text(text + "\n")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
