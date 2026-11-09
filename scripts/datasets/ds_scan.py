"""Count episodes, frames and hours of local datasets, inside archives too, without unpacking them to disk.

    ds_scan.py archive NAME FILE...   one unit per archive; split parts (*.tar.gz.NN, *.tar.gz.part-aa, ...) joined
    ds_scan.py dir NAME MODE ROOT     MODE: hdf5 | mcap | bag | mp4 | parquet; files found under ROOT
Sum the units with ds_report.py.

Archives are read as one stream (gzip / zstd decompressed in memory). Per member: name and size go to a listing;
parquet members give their row count and timestamp range; HDF5 members are written to a scratch file just long enough
to read their dataset shapes; a few MP4 per unit are probed for fps and frame count; LeRobot meta files are kept.
Results go to OUT/NAME/units/*.json (one per unit, so a rerun skips finished units). Nothing is written next to the
datasets themselves.

Stream mode stops at the first tar end marker and does not close the external pipe. The feeder is closed and reaped
within DS_SCAN_CLEANUP seconds so leftover decompressed bytes cannot block on a full pipe. A tar that reached its end
marker is kept; gzip exit 1 and a tar that ends early are not. Trailing output is not read into memory.

dir parquet on a LeRobot tree counts distinct episode_index values and data rows only (meta tables excluded). Other
parquet directories still count one file as one episode.
"""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import datetime
import glob
import gzip
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
import zipfile

OUT = os.environ.get("DS_SCAN_OUT", "/mnt/data/datasets/_stats")
SCRATCH = os.environ.get("DS_SCAN_TMP", "/root/scan_tmp")
WORKERS = int(os.environ.get("DS_SCAN_WORKERS", "12"))
MP4_PROBES = 3
STALL_S = int(os.environ.get("DS_SCAN_STALL", "1200"))  # an archive with no new member for this long is abandoned
CLEANUP_S = float(os.environ.get("DS_SCAN_CLEANUP", "15"))  # bound on reaping cat | gzip / zstd after the tar ends
# LeRobot v2 episode_*.parquet and v3 file-*.parquet. Other parquet trees stay one file = one episode.
_LEROBOT_DATA = re.compile(r"(^|/)data/chunk-\d+/(?:episode_\d+|file-\d+)\.parquet$")
_LEROBOT_META = re.compile(r"(^|/)meta(?:/|$)")
# one episode per group in multi-episode HDF5: robomimic data/demo_N, ManiSkill traj_N
EPISODE_GROUP = re.compile(r"^(data/demo_\d+|traj_\d+)/actions:")
KEEP_META = re.compile(
    r"(^|/)(meta/[^/]+\.(json|jsonl)|info\.json|dataset_info\.json|episodes\.jsonl|tasks\.jsonl|stats\.json)$"
)
SPLIT = re.compile(r"^(.*?)(\.tar\.gz\.(\d+|part-[a-z]{2})|\.tar\.part-\d+|\.tar-[a-z]{2}|\.tgz\.\d+|\.zip\.\d+)$")


def unit_name(path):
    return re.sub(r"[^\w.-]+", "_", path.strip("/"))[-180:]


def group_units(files):
    """Split parts of one archive become one unit, in order."""
    units = defaultdict(list)
    for f in sorted(files):
        m = SPLIT.match(f)
        units[m[1] + ".SPLIT" if m else f].append(f)
    return units


def opener(parts):
    """A byte stream of the archive's tar content, and the processes feeding it (killed when the read stalls)."""
    first = parts[0]
    gz = ".tar.gz" in first or first.endswith(".tgz") or re.search(r"\.tgz\.\d+$", first)
    zst = ".tar.zst" in first or first.endswith(".tzst")
    cat = subprocess.Popen(["cat", *parts], stdout=subprocess.PIPE, bufsize=1 << 20)
    if not (gz or zst):
        return cat.stdout, [cat]
    dec = subprocess.Popen(
        ["zstd", "-dcq"] if zst else ["gzip", "-dc"], stdin=cat.stdout, stdout=subprocess.PIPE, bufsize=1 << 20
    )
    cat.stdout.close()
    return dec.stdout, [cat, dec]


def _proc_name(pr):
    args = pr.args
    if isinstance(args, list | tuple) and args:
        return os.path.basename(str(args[0]))
    text = str(args).split()
    return os.path.basename(text[0]) if text else "proc"


def reap_pipeline(stream, procs, timeout=None):
    """Close the read end and reap feeders within `timeout` seconds.

    tarfile in mode ``r|`` stops at the end marker and, for an external fileobj, leaves that pipe open
    (`_Stream._extfileobj`). gzip/zstd may still be writing trailing padding or a later member; once the pipe
    buffer fills, the writer blocks in pipe_write and an unbounded wait() never returns. Closing the read end
    delivers EPIPE instead of reading the tail into memory. A writer that ignores SIGPIPE is killed when the
    timeout expires. Returns the processes this function killed.
    """
    if timeout is None:
        timeout = CLEANUP_S
    if stream is not None:
        try:
            stream.close()
        except Exception:
            pass
    killed = []
    deadline = time.monotonic() + max(0.0, float(timeout))
    for pr in procs:
        for pipe in (pr.stdin, pr.stdout, pr.stderr):
            if pipe is None or pipe is stream:
                continue
            try:
                pipe.close()
            except Exception:
                pass
        if pr.poll() is not None:
            continue
        remaining = deadline - time.monotonic()
        try:
            pr.wait(timeout=max(0.05, remaining))
        except subprocess.TimeoutExpired:
            try:
                pr.kill()
            except OSError:
                pass
            killed.append(pr)
            try:
                pr.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
    return killed


def pipeline_error(pr, tar_ok, killed):
    """A stream error string, or None when this exit still leaves a finished tar valid.

    SIGPIPE (and a kill issued here) means we discarded unread trailing output after the end marker.
    GNU gzip exits 2 for "decompression OK, trailing garbage ignored". Exit 1 is corrupt or truncated
    input and still fails the unit, as does any failure when the tar itself did not finish.
    """
    name = _proc_name(pr)
    code = pr.returncode
    if code == 0:
        return None
    if code is None:
        return f"stream: {name} still running"
    if tar_ok and (code == -signal.SIGPIPE or pr in killed):
        return None
    if tar_ok and name == "gzip" and code == 2:
        return None
    return f"stream: {name} exit {code}"


def h5_summary(path):
    import h5py

    lens, attrs = Counter(), {}
    with h5py.File(path, "r") as f:
        for k, v in f.attrs.items():
            attrs[k] = str(v)[:80]

        def visit(name, obj):
            if isinstance(obj, h5py.Dataset) and obj.shape:
                lens[f"{name}:{obj.shape[0]}"] += 1
            elif isinstance(obj, h5py.Group):
                for k in ("num_samples", "fps", "frequency", "control_freq"):
                    if k in obj.attrs:
                        attrs[f"{name}@{k}"] = str(obj.attrs[k])

        f.visititems(visit)
    # frames of one episode: the most common first-axis length among its datasets
    by_len = Counter()
    for key, n in lens.items():
        by_len[int(key.rsplit(":", 1)[1])] += n
    demos = sum(1 for k in lens if EPISODE_GROUP.match(k))
    frames = (
        sum(int(k.rsplit(":", 1)[1]) for k in lens if EPISODE_GROUP.match(k))
        if demos
        else (by_len.most_common(1)[0][0] if by_len else 0)
    )
    return {"frames": frames, "demos": demos, "keys": sorted(lens)[:40], "attrs": dict(list(attrs.items())[:20])}


def probe_mp4(path):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate,nb_frames:format=duration",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
        timeout=120,
    ).stdout
    try:
        j = json.loads(out)
        s = (j.get("streams") or [{}])[0]
        return {
            "rate": s.get("r_frame_rate"),
            "frames": s.get("nb_frames"),
            "duration": j.get("format", {}).get("duration"),
        }
    except ValueError:
        return {"error": out[:80]}


def parquet_summary(data):
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(io.BytesIO(data))
    rec = {"rows": pf.metadata.num_rows}
    if "timestamp" in pf.schema_arrow.names:
        t = pf.read(columns=["timestamp"])["timestamp"].to_pylist()
        if len(t) > 1:
            rec.update(t0=t[0], t1=t[-1], dt=round(t[1] - t[0], 6))
    return rec


def _json_time(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return float(value) if isinstance(value, float) else value
    if isinstance(value, datetime.datetime):
        return value.timestamp()
    return None


def _parse_lerobot_info(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    version = doc.get("codebase_version")
    if not (isinstance(version, str) or ("total_episodes" in doc and "data_path" in doc)):
        return None
    out = {}
    fps = doc.get("fps")
    finite = (
        isinstance(fps, int | float) and not isinstance(fps, bool) and fps > 0 and fps == fps and fps != float("inf")
    )
    if finite:
        out["fps"] = int(fps) if isinstance(fps, float) and fps.is_integer() else fps
    episodes = doc.get("total_episodes")
    if isinstance(episodes, int) and not isinstance(episodes, bool) and episodes >= 0:
        out["episodes"] = episodes
    frames = doc.get("total_frames")
    if isinstance(frames, int) and not isinstance(frames, bool) and frames >= 0:
        out["frames"] = frames
    return out


def _lerobot_info_near(path):
    cur = os.path.dirname(os.path.abspath(path))
    for _ in range(8):
        parsed = _parse_lerobot_info(os.path.join(cur, "meta", "info.json"))
        if parsed is not None:
            return parsed
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def _episode_ids(pf, rows):
    """Sorted distinct episode_index values, or None when the column is not a usable id."""
    found, seen = [], 0
    try:
        for batch in pf.iter_batches(columns=["episode_index"], batch_size=65536):
            for value in batch.column(0).to_pylist():
                seen += 1
                if isinstance(value, bool) or value is None:
                    return None
                if isinstance(value, int):
                    found.append(value)
                elif isinstance(value, float) and value.is_integer():
                    found.append(int(value))
                else:
                    return None
    except Exception:
        return None
    if seen != rows:
        return None
    return sorted(set(found))


def _frame_period(pf, with_episode):
    """Stable in-episode timestamp step, without treating an episode boundary as a frame gap.

    Returns ("ok", dt), ("unstable", None) or ("absent", None). A single step that does not
    repeat is not a measured rate. Unstable clocks are not replaced with a guessed fps here.
    """
    columns = ["timestamp", "episode_index"] if with_episode else ["timestamp"]
    last_t, last_ep, candidate, samples = None, None, None, 0
    try:
        for batch in pf.iter_batches(columns=columns, batch_size=65536):
            times = batch.column(0).to_pylist()
            episodes = batch.column(1).to_pylist() if with_episode else [None] * len(times)
            for raw, episode in zip(times, episodes, strict=True):
                current = _json_time(raw)
                if current is None:
                    return "unstable", None
                if last_t is not None and episode == last_ep:
                    delta = current - last_t
                    if delta <= 0:
                        return "unstable", None
                    if candidate is None:
                        candidate = delta
                    elif abs(delta - candidate) > max(1e-4, abs(candidate) * 0.02):
                        return "unstable", None
                    samples += 1
                last_t, last_ep = current, episode
    except Exception:
        return "unstable", None
    if candidate is None or samples < 1:
        return "absent", None
    return "ok", round(candidate, 6)


def _near_lerobot_data(path):
    """True when an ancestor has data/chunk-*, even if meta/info.json could not be parsed."""
    cur = os.path.dirname(os.path.abspath(path))
    for _ in range(6):
        data = os.path.join(cur, "data")
        if os.path.isdir(data):
            try:
                names = os.listdir(data)
            except OSError:
                names = []
            if any(re.fullmatch(r"chunk-\d+", name) for name in names):
                return True
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return False


def _plain_time(pf, rec):
    """Same dt as parquet_summary: the first timestamp step, not a whole-file check."""
    if "timestamp" not in pf.schema_arrow.names or rec["rows"] < 2:
        return
    try:
        column = pf.read(columns=["timestamp"])["timestamp"].to_pylist()
    except Exception as e:
        rec["error"] = f"timestamp: {type(e).__name__}: {str(e)[:120]}"
        return
    if len(column) < 2:
        return
    start, nxt = _json_time(column[0]), _json_time(column[1])
    if start is None or nxt is None:
        rec["error"] = "timestamp: unsupported"
        return
    rec["t0"], rec["dt"] = start, round(nxt - start, 6)
    end = _json_time(column[-1])
    if end is not None:
        rec["t1"] = end


def scan_parquet_path(path):
    """One loose parquet. LeRobot data/meta are marked; every other file keeps the old row/dt record."""
    norm = path.replace("\\", "/")
    info = _lerobot_info_near(path)
    in_meta = _LEROBOT_META.search(norm) is not None
    if in_meta and (info is not None or _near_lerobot_data(path)):
        role = "meta"
    elif _LEROBOT_DATA.search(norm) or (info is not None and "/data/" in f"/{norm}" and not in_meta):
        role = "data"
    else:
        role = "plain"
    try:
        import pyarrow.parquet as pq

        pf = pq.ParquetFile(path)
        rows = int(pf.metadata.num_rows) if pf.metadata is not None else 0
        names = list(pf.schema_arrow.names)
    except Exception as e:
        return {"name": path, "role": role, "error": f"{type(e).__name__}: {str(e)[:160]}"}
    rec = {"name": path, "rows": rows, "role": role}
    if role == "meta":
        return rec
    if role == "plain":
        _plain_time(pf, rec)
        return rec
    if info:
        rec["info"] = info
    if "episode_index" in names:
        ids = _episode_ids(pf, rows)
        if ids is None:
            rec["episodes_invalid"] = True
            rec["error"] = "episode_index: invalid"
        else:
            rec["episodes"] = ids
    if "timestamp" in names:
        status, dt = _frame_period(pf, "episode_index" in names)
        rec["dt_status"] = status
        if status == "ok":
            rec["dt"] = dt
    else:
        rec["dt_status"] = "absent"
    return rec


def new_unit():
    return {
        "kinds": Counter(),
        "bytes": Counter(),
        "parquet": [],
        "hdf5": [],
        "mp4": [],
        "npy": [],
        "meta": [],
        "errors": [],
    }


def take(rec, name, size, read, keep_dir, scratch):
    """Look at one member: `read()` returns its bytes (members are read in order, once)."""
    base = name.rsplit("/", 1)[-1].lower()
    ext = next(
        (e for e in (".parquet", ".hdf5", ".h5", ".mp4", ".npy", ".json", ".jsonl") if base.endswith(e)), "other"
    )
    rec["kinds"][ext] += 1
    rec["bytes"][ext] += size
    try:
        if ext == ".parquet" and size < (2 << 30) and "/.cache/" not in name:
            rec["parquet"].append({"name": name, **parquet_summary(read())})
        elif ext in (".hdf5", ".h5") and size < (40 << 30):
            tmp = os.path.join(scratch, f"{os.getpid()}.h5")
            with open(tmp, "wb") as f:
                f.write(read())
            rec["hdf5"].append({"name": name, **h5_summary(tmp)})
            os.unlink(tmp)
        elif ext == ".mp4" and len(rec["mp4"]) < MP4_PROBES and size < (4 << 30):
            tmp = os.path.join(scratch, f"{os.getpid()}.mp4")
            with open(tmp, "wb") as f:
                f.write(read())
            rec["mp4"].append({"name": name, **probe_mp4(tmp)})
            os.unlink(tmp)
        elif ext == ".npy" and len(rec["npy"]) < 5 and size < (64 << 20):
            import numpy as np

            a = np.load(io.BytesIO(read()), allow_pickle=True)
            rec["npy"].append(
                {
                    "name": name,
                    "shape": list(a.shape),
                    "dtype": str(a.dtype),
                    "sample": str(a.item() if a.shape == () else a[:2])[:400],
                }
            )
        elif KEEP_META.search(name) and size < (64 << 20) and "/.cache/" not in name:
            dest = os.path.join(keep_dir, name.strip("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(read())
            rec["meta"].append(name)
    except Exception as e:  # one bad member must not lose the rest of the archive
        rec["errors"].append(f"{name}: {type(e).__name__}: {str(e)[:120]}")


def scan_archive(name, key, parts):
    out_dir = os.path.join(OUT, name)
    done = os.path.join(out_dir, "units", unit_name(key) + ".json")
    failed = os.path.join(out_dir, "units", unit_name(key) + ".failed")
    if os.path.exists(done):
        return key, "skip"
    keep_dir = os.path.join(out_dir, "meta", unit_name(key))
    scratch = os.path.join(SCRATCH, f"{os.getpid()}")
    os.makedirs(scratch, exist_ok=True)
    os.makedirs(os.path.dirname(done), exist_ok=True)
    rec, t0 = new_unit(), time.time()
    listing = gzip.open(os.path.join(out_dir, "units", unit_name(key) + ".list.tsv.gz"), "wt")
    try:
        if parts[0].endswith(".zip"):
            with zipfile.ZipFile(parts[0]) as zf:
                for zi in zf.infolist():
                    if zi.is_dir():
                        continue
                    listing.write(f"{zi.filename}\t{zi.file_size}\n")
                    take(rec, zi.filename, zi.file_size, lambda zi=zi: zf.read(zi), keep_dir, scratch)
        else:
            stream, procs = opener(parts)
            last = [time.time()]
            stop = threading.Event()
            tar_ok = False

            def watchdog():  # a stalled read (seen on the OSS mount) would otherwise hang the unit forever
                interval = min(30, max(0.2, STALL_S))
                while not stop.wait(interval):
                    if time.time() - last[0] > STALL_S:
                        rec["errors"].append(f"stream: stalled {STALL_S}s, abandoned")
                        for pr in procs:
                            try:
                                pr.kill()
                            except OSError:
                                pass
                        return

            threading.Thread(target=watchdog, daemon=True).start()
            try:
                with tarfile.open(fileobj=stream, mode="r|") as tf:
                    for m in tf:
                        last[0] = time.time()
                        if not m.isfile():
                            continue
                        listing.write(f"{m.name}\t{m.size}\n")
                        take(rec, m.name, m.size, lambda m=m: tf.extractfile(m).read(), keep_dir, scratch)
                tar_ok = True
            finally:
                # Stop the watchdog before wait(). Otherwise a finished tar with unread trailing
                # bytes deadlocks: gzip blocks in pipe_write, and wait() never returns.
                stop.set()
                killed = reap_pipeline(stream, procs)
                stalled = any("stalled" in err for err in rec["errors"])
                for pr in procs:
                    err = pipeline_error(pr, tar_ok, killed)
                    # The watchdog already recorded why it killed the pipeline. A later SIGKILL
                    # line would push that reason out of the three errors kept on the .failed unit.
                    if err and not (stalled and pr.returncode is not None and pr.returncode < 0):
                        rec["errors"].append(err)
    except Exception as e:
        rec["errors"].append(f"stream: {type(e).__name__}: {str(e)[:200]}")
    listing.close()
    shutil.rmtree(scratch, ignore_errors=True)
    if any(e.startswith("stream:") for e in rec["errors"]):  # incomplete read: not a result, retried on the next pass
        with open(failed, "w") as f:
            json.dump({"unit": key, "errors": rec["errors"][-3:], "at": time.time()}, f)
        return key, f"FAILED {rec['errors'][-1][:120]}"
    if os.path.exists(failed):
        os.unlink(failed)
    rec.update(unit=key, parts=parts, seconds=round(time.time() - t0), in_bytes=sum(os.path.getsize(p) for p in parts))
    rec["kinds"], rec["bytes"] = dict(rec["kinds"]), dict(rec["bytes"])
    tmp = done + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rec, f, ensure_ascii=False)
    os.replace(tmp, done)
    return key, f"{rec['seconds']}s, {len(rec['errors'])} errors"


def scan_file(name, mode, path):
    """dir mode: one result per file, collected per parent directory into units of up to 500 files."""
    if mode == "hdf5":
        return {"name": path, **h5_summary(path)}
    if mode == "mp4":
        return {"name": path, **probe_mp4(path)}
    if mode == "parquet":
        row = scan_parquet_path(path)
        row.setdefault("name", path)
        return row
    if mode == "mcap":
        sys.path.insert(0, "/root/scanlib")
        from mcap.reader import make_reader

        with open(path, "rb") as f:
            st = make_reader(f).get_summary().statistics
        return {
            "name": path,
            "messages": st.message_count,
            "t0": st.message_start_time / 1e9,
            "t1": st.message_end_time / 1e9,
            "channels": dict(st.channel_message_counts),
        }
    if mode == "bag":
        sys.path.insert(0, "/root/scanlib")
        from rosbags.rosbag1 import Reader

        with Reader(path) as r:
            return {
                "name": path,
                "messages": r.message_count,
                "t0": r.start_time / 1e9,
                "t1": r.end_time / 1e9,
                "topics": {c.topic: c.msgcount for c in r.connections},
            }
    raise ValueError(mode)


def scan_dir_unit(name, mode, key, files):
    out_dir = os.path.join(OUT, name, "units")
    done = os.path.join(out_dir, unit_name(key) + ".json")
    if os.path.exists(done):
        return key, "skip"
    os.makedirs(out_dir, exist_ok=True)
    t0, rows, errors = time.time(), [], []
    for p in files:
        try:
            row = scan_file(name, mode, p)
        except Exception as e:
            errors.append(f"{p}: {type(e).__name__}: {str(e)[:120]}")
            continue
        # A plain parquet that cannot be read is omitted, as before. An invalid LeRobot data
        # file stays in the unit so the summary can refuse a partial episode count.
        if isinstance(row, dict) and row.get("error") and row.get("role") != "data":
            errors.append(f"{p}: {str(row['error'])[:160]}")
            continue
        rows.append(row)
        if isinstance(row, dict) and row.get("error"):
            errors.append(f"{p}: {str(row['error'])[:160]}")
    rec = {
        "unit": key,
        "mode": mode,
        "files": len(files),
        "rows": rows,
        "errors": errors,
        "seconds": round(time.time() - t0),
    }
    with open(done + ".tmp", "w") as f:
        json.dump(rec, f, ensure_ascii=False)
    os.replace(done + ".tmp", done)
    return key, f"{rec['seconds']}s, {len(errors)} errors"


def run(jobs):
    with ProcessPoolExecutor(WORKERS) as ex:
        futs = [ex.submit(*j) for j in jobs]
        for fu in as_completed(futs):
            try:
                key, msg = fu.result()
                print(time.strftime("%H:%M:%S"), key, msg, flush=True)
            except Exception as e:
                print(time.strftime("%H:%M:%S"), "FAILED", type(e).__name__, e, flush=True)


def main():
    cmd, name = sys.argv[1], sys.argv[2]
    if cmd == "archive":
        files = [f for pat in sys.argv[3:] for f in glob.glob(pat, recursive=True)]
        units = group_units(files)
        print(f"{name}: {len(units)} units from {len(files)} files", flush=True)
        run([(scan_archive, name, k, v) for k, v in sorted(units.items())])
    elif cmd == "dir":
        mode, root = sys.argv[3], sys.argv[4]
        suffix = {
            "hdf5": (".hdf5", ".h5"),
            "mp4": (".mp4",),
            "parquet": (".parquet",),
            "mcap": (".mcap",),
            "bag": (".bag",),
        }[mode]
        groups = defaultdict(list)
        for dp, ds, fs in os.walk(root):
            ds[:] = [d for d in ds if not d.startswith(".")]
            for f in fs:
                if f.lower().endswith(suffix):
                    groups[dp].append(os.path.join(dp, f))
        jobs = []
        for dp, fs in sorted(groups.items()):
            fs.sort()
            for i in range(0, len(fs), 500):
                jobs.append((scan_dir_unit, name, mode, f"{os.path.relpath(dp, root)}#{i // 500}", fs[i : i + 500]))
        print(f"{name}: {len(jobs)} units, {sum(len(v) for v in groups.values())} files", flush=True)
        run(jobs)


if __name__ == "__main__":
    main()
