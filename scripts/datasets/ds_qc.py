"""Bring a registered public dataset to LeRobot v3 and clean it: the data platform's quality checks (QC.md).

    ds_qc.py convert ID        LeRobot v3 as is (recorded, not copied); v2.1 converted into ROOT/ID/
    ds_qc.py clean ID          check every episode of the converted dataset, results into ROOT/_qc/ID/
    ds_qc.py run ID            both
    ds_qc.py next [--max N]    run the registrations QC.md says are due, oldest first
    ds_qc.py status            one line per registration

ID is a registration in STATS/_incoming/<ID>.json (PATROL.md). The source directory is only read. Progress and
results go to ROOT/_status/ID.json, which the data platform shows in 「数据平台 · 质检」. The checks are the generic
part of the H20 quality pipeline's rules (data_quality_check), with its issue codes; time thresholds scale with fps.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import datetime
import glob
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
import traceback

ROOT = Path(os.environ.get("DS_QC_ROOT", "/mnt/data/lerobot_v3"))
STATS = Path(os.environ.get("DS_STATS", "/mnt/data/datasets/_stats"))
SCRATCH = Path(os.environ.get("DS_QC_TMP", "/root/ds_qc_tmp"))
WORKERS = int(os.environ.get("DS_QC_WORKERS", "2"))  # OSS readers; QC.md caps them with ds_scan's
SCRATCH_LIMIT = 200e9  # a v2.1 conversion is written to local scratch first: larger sources wait for a bigger disk
VIDEO_AUTO_FRAMES = (
    50_000_000  # frames × cameras decoded in full by --video auto (~6 h at the measured ~2,200 frames/s)
)

REQUIRED = ("timestamp", "frame_index", "episode_index", "index")
THRESHOLDS = {
    "SAMPLING_TOLERANCE": (0.03, "正常采样间隔容差，帧间隔的比例（30 Hz 时约 1 ms）"),
    "SAMPLING_REJECT_BAND": ([1.5, 1.8], "不规则长间隔拒绝区间，帧间隔的倍数（30 Hz 时 50–60 ms）"),
    "SAMPLING_GAP_MAX": (2.1, "疑似单帧缺口上界，帧间隔的倍数（30 Hz 时 70 ms）；超过即长间隔"),
    "SAMPLING_ANOMALY_REJECT_RATIO": (0.01, "三类异常间隔总数 / 帧数，达到即拒绝"),
    "JUMP_FRAC": (0.02, "跳变门槛下限：关节二阶差分绝对值相对于该数据集 q1–q99 量程"),
    "JUMP_P99_MULT": (4.0, "跳变门槛另需超过该维度全数据集二阶差分 p99 的倍数（只抓本数据集里的离群）"),
    "MAX_JUMP_ROWS": (10, "区分短时与持续跳变的行数"),
    "EXTREME_ALPHA": (1.0, "极值范围：q1 − α·量程 到 q99 + α·量程"),
    "EXTREME_REJECT_ROW_RATIO": (0.01, "越界行数达到 max(最少行数, ceil(比例 × 帧数)) 即拒绝"),
    "EXTREME_REJECT_MIN_ROWS": (3, "越界拒绝的最少行数"),
    "BINARY_DIM_SHARE": (0.9, "某一维 90% 以上的值落在量程两端 2% 内视为开合类（夹爪），不查跳变"),
    "BLACK_LUMA": (32, "黑像素：亮度 Y ≤ 该值（有限范围 Y，约等于 RGB 各通道 ≤ 16）"),
    "BLACK_FRAME_SHARE": (0.98, "黑像素占比达到即算黑帧（每 8 个像素取 1 个判断）"),
    "BLACK_REJECT": ([3, 0.01], "连续黑帧数或黑帧占比达到即拒绝"),
}
T = {k: v[0] for k, v in THRESHOLDS.items()}
CODES = {  # the H20 pipeline's codes, kept so results of both read the same; reject: the episode is dropped
    10003: ("文件不可读", True, "数据或视频文件存在，但读不出来。"),
    10004: (
        "必需结构不符",
        True,
        "缺少 timestamp / frame_index / episode_index / index，或字段形状和 info.json 不符。",
    ),
    10005: ("时间或帧序不一致", True, "帧数和 episodes 元数据不符、frame_index 不连续、index 不连续或时间戳不递增。"),
    10006: ("媒体解码失败", True, "视频解码出错。"),
    10009: (
        "短时关节跳变",
        False,
        "跳变行（二阶差分超过门槛）不超过 MAX_JUMP_ROWS，只记录：公开遥操作数据普遍有零星卡顿追帧。",
    ),
    10010: ("持续关节跳变", True, "跳变行（二阶差分超过门槛）超过 MAX_JUMP_ROWS。"),
    10011: ("关节状态极值", True, "越界状态行达到轨迹级门槛。"),
    10013: ("非有限值", True, "数值字段含 NaN 或 Inf。"),
    10015: ("不规则采样间隔", True, "有落在拒绝区间（1.5–1.8 倍帧间隔）的间隔；其余超出容差的计入异常比例。"),
    10016: ("疑似单帧缺口", False, "间隔在 1.8–2.1 倍帧间隔，只记录，计入异常比例。"),
    10017: ("采样长间隔", True, "间隔超过 2.1 倍帧间隔。"),
    10018: ("异常采样比例超限", True, "三类异常间隔总数 / 帧数达到 1%。"),
    10019: ("视频帧数少于数据", True, "某个视角解码出的帧数少于这一条的数据行数。"),
    10020: ("视频帧数多于数据", False, "某个视角解码出的帧数多于数据行数，只记录。"),
    10022: ("黑帧", True, "连续黑帧达到 3 帧或黑帧占比达到 1%；低于门槛只记录在测量里。"),
}


def now():
    return datetime.datetime.now(datetime.UTC).astimezone().isoformat(timespec="seconds")


def write_json(path, data):
    """Readers see the old file or the new one, never half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.replace(tmp, path)


def registration(rid):
    path = STATS / "_incoming" / f"{rid}.json"
    if not path.is_file():
        sys.exit(f"ds_qc: no registration {path}")
    return json.loads(path.read_text())


def status_path(rid):
    return ROOT / "_status" / f"{rid}.json"


def load_status(rid):
    p = status_path(rid)
    return json.loads(p.read_text()) if p.is_file() else {}


def save_status(rid, reg, **stages):
    st = load_status(rid)
    st.update(id=rid, name=reg.get("name"), version=reg.get("version"), source=reg.get("path"), updated=now())
    for k, v in stages.items():
        st[k] = {**v, "pid": os.getpid()} if isinstance(v, dict) and v.get("state") == "running" else v
    write_json(status_path(rid), st)
    return st


def code_sha():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


# ---------- convert ----------


def subsets(src):
    """[(name, root)]: the dataset itself (name ""), or each LeRobot dataset one level down (one per task: AgiBot)."""
    if (src / "meta" / "info.json").is_file():
        return [("", src)]
    return [(p.parent.parent.name, p.parent.parent) for p in sorted(src.glob("*/meta/info.json"))]


def convert_v21(src, out):
    """lerobot's own v2.1 -> v3.0 steps, which read `src` and write only the new root (built in scratch, copied)."""
    from lerobot.datasets.v30 import convert_dataset_v21_to_v30 as cv

    size = sum(p.stat().st_size for p in src.rglob("*") if p.is_file())
    if size > SCRATCH_LIMIT:
        raise RuntimeError(f"{size / 1e9:.0f} GB 超过本地暂存上限 {SCRATCH_LIMIT / 1e9:.0f} GB")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="convert-", dir=SCRATCH))
    try:
        new = work / "v30"
        cv.convert_info(src, new, cv.DEFAULT_DATA_FILE_SIZE_IN_MB, cv.DEFAULT_VIDEO_FILE_SIZE_IN_MB)
        cv.convert_tasks(src, new)
        episodes = cv.convert_data(src, new, cv.DEFAULT_DATA_FILE_SIZE_IN_MB)
        videos = cv.convert_videos(src, new, cv.DEFAULT_VIDEO_FILE_SIZE_IN_MB)
        cv.convert_episodes_metadata(src, new, episodes, videos)
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(new, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def convert(rid):
    reg = registration(rid)
    src = Path(reg["path"])
    stage = {"started": now(), "tool": None}
    if reg.get("status") not in ("ready", None):
        return save_status(
            rid, reg, convert={**stage, "state": "waiting", "error": f"登记状态是 {reg.get('status')}，下载完再转"}
        )
    units = subsets(src)
    if not units:
        return save_status(
            rid,
            reg,
            convert={
                **stage,
                "state": "unsupported",
                "error": "不是 LeRobot 目录（本层和下一层都没有 meta/info.json），需要专用转换器",
            },
        )
    import lerobot

    tool = f"lerobot {lerobot.__version__}"
    save_status(rid, reg, convert={**stage, "state": "running", "tool": tool, "subsets": len(units)})
    done = []
    for name, root in units:
        info = json.loads((root / "meta" / "info.json").read_text())
        item = {
            "name": name,
            "from": info.get("codebase_version"),
            "fps": info.get("fps"),
            "episodes": info.get("total_episodes"),
            "frames": info.get("total_frames"),
        }
        if item["from"] == "v3.0":
            item.update(state="native", root=str(root))
        elif item["from"] == "v2.1":
            out = ROOT / rid / name if name else ROOT / rid
            try:
                convert_v21(root, out)
                info = json.loads((out / "meta" / "info.json").read_text())
                item.update(
                    state="converted",
                    root=str(out),
                    episodes=info.get("total_episodes"),
                    frames=info.get("total_frames"),
                )
            except Exception as error:
                item.update(state="failed", error=f"{type(error).__name__}: {error}"[:300])
        else:
            item.update(state="unsupported", error=f"codebase_version {item['from']}：只转 v2.1，其余要先升到 v2.1")
        done.append(item)
    states = {u["state"] for u in done}
    ok = [u for u in done if u["state"] in ("native", "converted")]
    state = (
        "failed"
        if "failed" in states
        else "unsupported"
        if not ok
        else "converted"
        if "converted" in states
        else "native"
    )
    fps = sorted({u["fps"] for u in ok})
    summary = {
        **stage,
        "state": state,
        "finished": now(),
        "from": "/".join(sorted({str(u["from"]) for u in done})),
        "tool": tool + (" convert_dataset_v21_to_v30" if "converted" in states else "，原生 v3.0 不复制"),
        "fps": fps[0] if len(fps) == 1 else fps,
        "episodes": sum(u["episodes"] or 0 for u in ok),
        "frames": sum(u["frames"] or 0 for u in ok),
        "error": next((u["error"] for u in done if u.get("error")), None),
    }
    if units[0][0]:
        summary["subsets"] = done
    else:
        summary["root"] = done[0].get("root")
    return save_status(rid, reg, convert=summary)


# ---------- clean ----------


def episodes_meta(root):
    import pyarrow.parquet as pq

    files = sorted(glob.glob(str(root / "meta" / "episodes" / "chunk-*" / "file-*.parquet")))
    files = files or sorted(glob.glob(str(root / "meta" / "episodes" / "chunk-*.parquet")))  # AtomBench writes it flat
    rows = []
    for f in files:
        rows += pq.read_table(f).to_pylist()
    return {int(r["episode_index"]): r for r in rows}


def profile(root, info, key):
    """Per dimension of `key`: q1, q99, p99 of the second difference and whether it is an open/close dimension.

    Whole episodes are sampled (every step-th file) so second differences never cross an episode boundary.
    """
    import numpy as np
    import pyarrow.parquet as pq

    files = sorted(glob.glob(str(root / "data" / "chunk-*" / "file-*.parquet")))
    total = sum(pq.ParquetFile(f).metadata.num_rows for f in files)
    step = max(1, math.ceil(total / 3_000_000))
    xs, d2s = [], []
    for f in files[::step]:
        t = pq.read_table(f, columns=["episode_index", key])
        ep = np.asarray(t.column(0).to_pylist())
        try:
            x = np.asarray(t.column(1).to_pylist(), dtype=np.float64).reshape(len(ep), -1)
        except ValueError:
            continue
        for e in np.unique(ep):
            v = x[ep == e]
            v = v[np.isfinite(v).all(axis=1)]
            xs.append(v)
            if len(v) > 2:
                d2s.append(np.abs(v[2:] - 2 * v[1:-1] + v[:-2]))
    if not xs or not sum(map(len, xs)):
        return None
    x = np.concatenate(xs)
    q1, q99 = np.quantile(x, 0.01, axis=0), np.quantile(x, 0.99, axis=0)
    rng = np.maximum(q99 - q1, 1e-9)
    near = (np.abs(x - q1) <= 0.02 * rng) | (np.abs(x - q99) <= 0.02 * rng)
    binary = (near.mean(axis=0) >= T["BINARY_DIM_SHARE"]) & (q99 - q1 > 0)
    d2_p99 = np.quantile(np.concatenate(d2s), 0.99, axis=0) if d2s else np.zeros_like(q1)
    return {
        "key": key,
        "q1": q1.tolist(),
        "q99": q99.tolist(),
        "d2_p99": d2_p99.tolist(),
        "binary": binary.tolist(),
        "rows": int(total),
        "sampled": int(len(x)),
    }


def check_rows(ep, n_meta, frame, prof, fps, vector_shapes, from_index):
    """Codes and measurements of one episode's rows (frame: column -> numpy array, sorted by frame_index)."""
    import numpy as np

    codes, m = set(), {"frames": int(len(frame["frame_index"]))}
    n = m["frames"]
    if n != n_meta:
        codes.add(10005)
        m["meta_length"] = n_meta
    if not np.array_equal(frame["frame_index"], np.arange(n)):
        codes.add(10005)
        m["frame_index_ok"] = False
    if from_index is not None and n and not np.array_equal(frame["index"], np.arange(from_index, from_index + n)):
        codes.add(10005)
        m["index_ok"] = False
    for key, shape in vector_shapes.items():
        if key not in frame:
            continue
        v = frame[key]
        if v.ndim != 2 or v.shape[1] != shape:
            codes.add(10004)
            m.setdefault("shape_errors", []).append(key)
        elif not np.isfinite(v).all():
            codes.add(10013)
            m.setdefault("non_finite", []).append(key)
    ts = frame["timestamp"].astype(np.float64)
    if n > 1:
        dt = np.diff(ts)
        if (dt <= 0).any():
            codes.add(10005)
            m["non_increasing_timestamps"] = int((dt <= 0).sum())
        period = 1.0 / fps
        r = dt / period
        irregular = np.abs(dt - period) > T["SAMPLING_TOLERANCE"] * period
        band = (r >= T["SAMPLING_REJECT_BAND"][0]) & (r <= T["SAMPLING_REJECT_BAND"][1])
        gap = (r > T["SAMPLING_REJECT_BAND"][1]) & (r <= T["SAMPLING_GAP_MAX"])
        long = r > T["SAMPLING_GAP_MAX"]
        anomalies = int(irregular.sum())
        m["sampling"] = {
            "anomalies": anomalies,
            "reject_band": int(band.sum()),
            "gaps": int(gap.sum()),
            "long": int(long.sum()),
            "max_interval_ms": round(float(dt.max()) * 1000, 3),
            "median_interval_ms": round(float(np.median(dt)) * 1000, 3),
        }
        if band.any():
            codes.add(10015)
        if gap.any():
            codes.add(10016)
        if long.any():
            codes.add(10017)
        if anomalies / n >= T["SAMPLING_ANOMALY_REJECT_RATIO"]:
            codes.add(10018)
    if (
        prof
        and prof["key"] in frame
        and frame[prof["key"]].ndim == 2
        and frame[prof["key"]].shape[1] == len(prof["q1"])
    ):
        q = frame[prof["key"]].astype(np.float64)
        q1, q99 = np.asarray(prof["q1"]), np.asarray(prof["q99"])
        rng = np.maximum(q99 - q1, 1e-9)
        if n > 2:
            limit = np.maximum(T["JUMP_FRAC"] * rng, T["JUMP_P99_MULT"] * np.asarray(prof["d2_p99"]))
            d2 = np.abs(q[2:] - 2 * q[1:-1] + q[:-2]) > limit
            d2[:, np.asarray(prof["binary"])] = False
            jump_rows = int(d2.any(axis=1).sum())
            m["jump_rows"] = jump_rows
            if jump_rows:
                codes.add(10009 if jump_rows <= T["MAX_JUMP_ROWS"] else 10010)
        a = T["EXTREME_ALPHA"]
        out = ((q < q1 - a * rng) | (q > q99 + a * rng)).any(axis=1)
        m["extreme_rows"] = int(out.sum())
        if out.sum() >= max(T["EXTREME_REJECT_MIN_ROWS"], math.ceil(T["EXTREME_REJECT_ROW_RATIO"] * n)):
            codes.add(10011)
    return codes, m


def check_data_file(args):
    """Every episode in one data parquet file: {episode: (codes, measurements)}."""
    import numpy as np
    import pyarrow.parquet as pq

    path, meta, prof, fps, vector_shapes = args
    try:
        table = pq.read_table(path)
    except Exception as error:
        return {"_error": f"{path}: {error}"[:300]}
    missing = [c for c in REQUIRED if c not in table.column_names]
    cols = [c for c in (*REQUIRED, *vector_shapes) if c in table.column_names]
    data = {}
    for c in cols:
        col = table.column(c).to_pylist()
        data[c] = np.asarray(col, dtype=np.float64 if c in vector_shapes or c == "timestamp" else None)
        if c in vector_shapes:
            try:
                data[c] = data[c].reshape(len(col), -1)
            except ValueError:
                pass
    out = {}
    if missing or "episode_index" not in data:
        for ep in sorted(set(data.get("episode_index", []).tolist())) or []:
            out[int(ep)] = ({10004}, {"missing_columns": missing})
        return out
    for ep in np.unique(data["episode_index"]):
        sel = data["episode_index"] == ep
        frame = {c: v[sel] for c, v in data.items()}
        order = np.argsort(frame["frame_index"], kind="stable")
        frame = {c: v[order] for c, v in frame.items()}
        em = meta.get(int(ep), {})
        out[int(ep)] = check_rows(
            int(ep), em.get("length", -1), frame, prof, fps, vector_shapes, em.get("dataset_from_index")
        )
    return out


def check_video_file(args):
    """Decode one camera's video file once; frames are assigned to its episodes by their timestamp ranges."""
    import av
    import numpy as np

    path, key, spans, black_check = args  # spans: [(episode, from_ts, to_ts, length)]; no black check on depth
    res = {ep: {"frames": 0, "black": 0, "run": 0, "max_run": 0} for ep, *_ in spans}
    spans = sorted(spans, key=lambda s: s[1])
    try:
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            stream.thread_type = "AUTO"
            i = 0
            for frame in container.decode(stream):
                t = float(frame.pts * stream.time_base) if frame.pts is not None else None
                if t is None:
                    continue
                while i < len(spans) and t >= spans[i][2] - 1e-6:
                    i += 1
                if i >= len(spans):
                    break
                ep, start = spans[i][0], spans[i][1]
                if t < start - 1e-6:
                    continue
                r = res[ep]
                r["frames"] += 1
                if not black_check:
                    continue
                name = frame.format.name
                if name.startswith(("yuv", "nv")) and not name.endswith(("le", "be")):  # 8-bit luma plane
                    plane = frame.planes[0]
                    y = np.frombuffer(plane, np.uint8).reshape(-1, plane.line_size)[: frame.height, : frame.width][
                        ::8, ::8
                    ]
                else:
                    y = frame.reformat(width=frame.width // 8, height=frame.height // 8, format="gray").to_ndarray()
                black = (y <= T["BLACK_LUMA"]).mean() >= T["BLACK_FRAME_SHARE"]
                r["black"] += int(black)
                r["run"] = r["run"] + 1 if black else 0
                r["max_run"] = max(r["max_run"], r["run"])
    except Exception as error:
        return {
            "_error": f"{path}: {type(error).__name__}: {error}"[:300],
            "_episodes": [s[0] for s in spans],
            "_key": key,
        }
    out = {}
    for ep, _, _, length in spans:
        r = res[ep]
        codes = set()
        if r["frames"] < length:
            codes.add(10019)
        elif r["frames"] > length:
            codes.add(10020)
        if r["frames"] and (r["max_run"] >= T["BLACK_REJECT"][0] or r["black"] / r["frames"] >= T["BLACK_REJECT"][1]):
            codes.add(10022)
        out[ep] = (
            codes,
            {"key": key, "frames": r["frames"], "black_frames": r["black"], "max_black_run": r["max_run"]}
            if black_check
            else {"key": key, "frames": r["frames"], "black_check": "深度，不查黑帧"},
        )
    return {"_key": key, "episodes": out}


def units_of(conv):
    """[(subset, root)] the convert stage left to clean."""
    if conv.get("subsets"):
        return [(u["name"], Path(u["root"])) for u in conv["subsets"] if u["state"] in ("native", "converted")]
    return [("", Path(conv["root"]))]


def check_subset(pool, root, video, progress):
    """{episode: (codes, measurements)}, the subset's state profile, its info.json, its episodes metadata, errors."""
    info = json.loads((root / "meta" / "info.json").read_text())
    fps = float(info["fps"])
    feats = info.get("features", {})
    vector_shapes = {
        k: int(math.prod(v.get("shape") or [1]))
        for k, v in feats.items()
        if v.get("dtype") in ("float32", "float64") and k not in REQUIRED
    }
    video_keys = [k for k, v in feats.items() if v.get("dtype") == "video"]
    meta = episodes_meta(root)
    key = (
        "observation.state"
        if "observation.state" in vector_shapes
        else ("action" if "action" in vector_shapes else None)
    )
    prof = profile(root, info, key) if key else None
    results = {ep: [set(), {"data": None, "videos": []}] for ep in meta}
    errors = []
    files = sorted(glob.glob(str(root / "data" / "chunk-*" / "file-*.parquet")))
    brief = {
        ep: {"length": em.get("length"), "dataset_from_index": em.get("dataset_from_index")} for ep, em in meta.items()
    }
    for done, out in enumerate(pool.map(check_data_file, [(f, brief, prof, fps, vector_shapes) for f in files]), 1):
        if "_error" in out:
            errors.append(out["_error"])
            continue
        for ep, (codes, m) in out.items():
            r = results.setdefault(ep, [set(), {"data": None, "videos": []}])
            r[0] |= codes
            r[1]["data"] = m
        progress(f"数据 {done}/{len(files)} 个文件")
    if video and video_keys:
        vjobs = []
        for vk in video_keys:
            by_file = {}
            for ep, em in meta.items():
                c, f = em.get(f"videos/{vk}/chunk_index"), em.get(f"videos/{vk}/file_index")
                if c is None or f is None:
                    continue
                path = root / info["video_path"].format(video_key=vk, chunk_index=c, file_index=f)
                by_file.setdefault(str(path), []).append(
                    (
                        ep,
                        float(em[f"videos/{vk}/from_timestamp"]),
                        float(em[f"videos/{vk}/to_timestamp"]),
                        int(em["length"]),
                    )
                )
            shape = feats[vk].get("shape") or []
            black_check = "depth" not in vk.lower() and 1 not in shape[-1:] + shape[:1]
            vjobs += [(p, vk, spans, black_check) for p, spans in by_file.items()]
        for done, out in enumerate(pool.map(check_video_file, vjobs), 1):
            if "_error" in out:
                errors.append(out["_error"])
                for ep in out["_episodes"]:
                    results[ep][0].add(10006)
                    results[ep][1]["videos"].append({"key": out["_key"], "error": out["_error"]})
                continue
            for ep, (codes, m) in out["episodes"].items():
                results[ep][0] |= codes
                results[ep][1]["videos"].append(m)
            progress(f"视频 {done}/{len(vjobs)} 个文件")
    for r in results.values():
        if r[1]["data"] is None:
            r[0].add(10003)
    return results, prof, info, meta, errors


def clean(rid, video="auto"):
    reg = registration(rid)
    conv = load_status(rid).get("convert") or {}
    if conv.get("state") not in ("native", "converted"):
        sys.exit(f"ds_qc: {rid} is not converted ({conv.get('state')}); run convert first")
    units = units_of(conv)
    if video == "auto":
        frames = 0
        for _, root in units:
            info = json.loads((root / "meta" / "info.json").read_text())
            frames += (info.get("total_frames") or 0) * sum(
                v.get("dtype") == "video" for v in info.get("features", {}).values()
            )
        video = "full" if frames <= VIDEO_AUTO_FRAMES else "off"
    stage = {
        "state": "running",
        "started": now(),
        "video": video,
        "code_sha256": code_sha(),
        "result": str(ROOT / "_qc" / rid),
    }
    save_status(rid, reg, clean=stage)
    last = [time.time()]

    def progress(text):
        if time.time() - last[0] > 60:
            save_status(rid, reg, clean={**stage, "progress": text})
            last[0] = time.time()

    rows, parts, errors = [], [], []
    try:
        with ProcessPoolExecutor(WORKERS) as pool:
            for i, (name, root) in enumerate(units, 1):
                prefix = f"子集 {i}/{len(units)} {name} · " if name else ""
                results, prof, info, meta, errs = check_subset(
                    pool, root, video == "full", lambda t, p=prefix: progress(p + t)
                )
                errors += errs
                counts, codes_n = Counter(), Counter()
                for ep in sorted(results):
                    codes, m = results[ep]
                    status = "reject" if any(CODES[c][1] for c in codes) else "pass"
                    counts[status] += 1
                    codes_n.update(codes)
                    rows.append(
                        (
                            name,
                            ep,
                            status,
                            sorted(codes),
                            (m["data"] or {}).get("frames"),
                            meta.get(ep, {}).get("tasks"),
                            m,
                        )
                    )
                parts.append(
                    {
                        "name": name,
                        "root": str(root),
                        "total": len(results),
                        "counts": dict(counts),
                        "codes": {str(c): n for c, n in sorted(codes_n.items())},
                        "profile": prof,
                        "info": {
                            k: info.get(k)
                            for k in ("codebase_version", "fps", "total_episodes", "total_frames", "robot_type")
                        },
                        "features": {
                            k: {"dtype": v.get("dtype"), "shape": v.get("shape")}
                            for k, v in info.get("features", {}).items()
                        },
                    }
                )
                progress(f"{prefix}完成")
        summary = write_results(rid, rows, parts, errors, video)
    except Exception as error:
        traceback.print_exc()
        return save_status(
            rid,
            reg,
            clean={**stage, "state": "failed", "finished": now(), "error": f"{type(error).__name__}: {error}"[:500]},
        )
    return save_status(
        rid,
        reg,
        clean={
            **stage,
            "state": "done",
            "finished": now(),
            "total": summary["total"],
            "counts": summary["counts"],
            "codes": summary["codes"],
            "errors": len(errors),
        },
    )


def write_results(rid, rows, parts, errors, video):
    """results.sqlite (one row per episode) and summary.json, built in scratch and then copied next to the status."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"{rid}-qc-", dir=SCRATCH))
    try:
        db = sqlite3.connect(work / "results.sqlite")
        db.execute(
            "CREATE TABLE episodes (subset TEXT NOT NULL, episode_index INTEGER NOT NULL, status TEXT NOT NULL,"
            " codes TEXT NOT NULL,"
            " frames INTEGER, task TEXT, metrics TEXT NOT NULL, PRIMARY KEY (subset, episode_index))"
        )
        counts, codes_n = Counter(), Counter()
        for name, ep, status, codes, frames, tasks, m in rows:
            counts[status] += 1
            codes_n.update(codes)
            db.execute(
                "INSERT INTO episodes VALUES (?,?,?,?,?,?,?)",
                (
                    name,
                    ep,
                    status,
                    json.dumps(codes),
                    frames,
                    json.dumps(tasks, ensure_ascii=False) if tasks is not None else None,
                    json.dumps(m, ensure_ascii=False),
                ),
            )
        db.execute("CREATE INDEX by_status ON episodes(status)")
        db.commit()
        db.close()
        single = len(parts) == 1 and not parts[0]["name"]
        summary = {
            "id": rid,
            "finished": now(),
            "total": len(rows),
            "counts": dict(counts),
            "codes": {str(c): n for c, n in sorted(codes_n.items())},
            "errors": errors[:200],
            "video": video,
            "code_sha256": code_sha(),
            **({k: parts[0][k] for k in ("root", "info", "features", "profile")} if single else {"subsets": parts}),
            "rules": {
                "thresholds": [{"key": k, "value": v, "description": d} for k, (v, d) in THRESHOLDS.items()],
                "codes": [
                    {"code": c, "label": lab, "reject": rej, "description": d} for c, (lab, rej, d) in CODES.items()
                ],
            },
        }
        write_json(work / "summary.json", summary)
        dest = ROOT / "_qc" / rid
        dest.mkdir(parents=True, exist_ok=True)
        for name in ("results.sqlite", "summary.json"):
            shutil.copyfile(work / name, dest / f".{name}.tmp")
            os.replace(dest / f".{name}.tmp", dest / name)
        return summary
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------- queue ----------


def registrations():
    out = []
    for f in sorted((STATS / "_incoming").glob("*.json")):
        try:
            out.append(json.loads(f.read_text()))
        except ValueError:
            continue
    return out


def source_stamp(reg):
    """Newest info.json time of the dataset or its subsets: a changed source is converted and cleaned again."""
    src = Path(reg["path"])
    times = [p.stat().st_mtime for p in [src / "meta" / "info.json", *src.glob("*/meta/info.json")] if p.is_file()]
    return int(max(times)) if times else None


def alive(stage):
    """A running stage whose process is gone was interrupted: killed, or the mount dropped before it could say so."""
    try:
        os.kill(stage["pid"], 0)
    except PermissionError:
        return True
    except (KeyError, TypeError, OSError):
        return False
    return True


def mounted():
    """ossfs2 dies when its container runs out of memory; then every path under /mnt/data raises ENOTCONN."""
    try:
        os.listdir(STATS)
        os.listdir(ROOT)
    except OSError:
        return False
    return True


def due(reg):
    """Never done, failed, interrupted, or its source changed since (QC.md)."""
    if reg.get("status") != "ready" or not reg.get("id"):
        return False
    st = load_status(reg["id"])
    conv, cl = st.get("convert") or {}, st.get("clean") or {}
    if any(x.get("state") == "running" and alive(x) for x in (conv, cl)):
        return False
    if conv.get("state") == "unsupported" or cl.get("state") == "done":
        return st.get("source_stamp") != source_stamp(reg)
    return True


def run(rid, video="auto"):
    reg = registration(rid)
    stamp = source_stamp(reg)
    st = load_status(rid)
    if not ((st.get("convert") or {}).get("state") in ("native", "converted") and st.get("source_stamp") == stamp):
        st = convert(rid)
    if (st.get("convert") or {}).get("state") in ("native", "converted"):
        st = clean(rid, video)
    return save_status(rid, reg, source_stamp=stamp)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("convert", "clean", "run", "next"):
        p = sub.add_parser(name)
        if name == "next":
            p.add_argument("--max", type=int, default=1)
        else:
            p.add_argument("id")
        if name != "convert":
            p.add_argument(
                "--video",
                choices=("auto", "full", "off"),
                default="auto",
                help="decode every frame of every camera; auto: only when that is at most VIDEO_AUTO_FRAMES frames",
            )
    sub.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "convert":
        print(json.dumps(convert(a.id).get("convert"), ensure_ascii=False))
    elif a.cmd == "clean":
        print(json.dumps(clean(a.id, a.video).get("clean"), ensure_ascii=False))
    elif a.cmd == "run":
        st = run(a.id, a.video)
        print(json.dumps({k: st.get(k) for k in ("convert", "clean")}, ensure_ascii=False)[:2000])
    elif a.cmd == "next":
        for r in [r for r in registrations() if due(r)][: a.max]:
            if not mounted():
                sys.exit(f"ds_qc: {ROOT} or {STATS} is not readable (OSS mount dropped); stopping the queue")
            print(r["id"], flush=True)
            try:
                run(r["id"], a.video)
            except OSError:
                if mounted():
                    raise
                traceback.print_exc()
                sys.exit("ds_qc: the OSS mount dropped during the run; stopping the queue")
    else:
        for r in registrations():
            st = load_status(r.get("id", ""))
            conv, cl = st.get("convert") or {}, st.get("clean") or {}
            print(f"{r.get('id', '?'):48} {conv.get('state', '-'):12} {cl.get('state', '-'):8} {cl.get('counts', {})}")


if __name__ == "__main__":
    main()
