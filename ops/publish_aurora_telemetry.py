"""Publish measured dual-gripper telemetry for each currently selected Aurora replay."""

from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import math
import subprocess
import tempfile


CHANNELS = ("left_positive", "left_negative", "right_positive", "right_negative")


def norm(values):
    return math.sqrt(sum(float(value) ** 2 for value in values))


def convert(rows):
    samples = []
    for index, row in enumerate(rows):
        if row["frame_id"] != index:
            raise ValueError("Non-contiguous recorded frame ids")
        pads = row["pad_world"]
        gaps = {
            arm: round(1000 * norm([
                pads[arm + "_positive"][axis][3] - pads[arm + "_negative"][axis][3]
                for axis in range(3)
            ]), 5)
            for arm in ("left", "right")
        }
        forces = {
            channel: round(norm(row["native_contact_normal_force_w_n"][channel]), 6)
            for channel in CHANNELS
        }
        if not all(math.isfinite(value) for value in [*gaps.values(), *forces.values()]):
            raise ValueError("Non-finite recorded telemetry")
        samples.append(dict(gap_mm=gaps, force_n=forces))
    return samples



def attach_tactile(samples, directory):
    import numpy as np

    metrics = [json.loads(line) for line in (directory / "metrics.jsonl").read_text().splitlines()]
    if len(metrics) != len(samples):
        raise ValueError("Tactile metric frame count differs")
    for index, (sample, metric) in enumerate(zip(samples, metrics)):
        if metric["frame_id"] != index:
            raise ValueError("Tactile metrics are out of order")
        with np.load(directory / "packets" / f"{index:05d}.npz") as packet:
            if int(packet["frame_id"]) != index:
                raise ValueError("Tactile packet is out of order")
            depth = -packet["depth_mm"]
        if depth.shape != (4, 175, 100) or not np.isfinite(depth).all() or depth.max() > 1.00001:
            raise ValueError("Depth grid exceeds validated tactile dimensions/domain")
        pooled = depth.reshape(4, 35, 5, 20, 5).max(axis=(2, 4))
        sample["pads"] = {}
        for channel_index, channel in enumerate(CHANNELS):
            values = np.rint(pooled[channel_index].ravel() * 1000).astype(int)
            cells = np.flatnonzero(values > 0)
            row = metric["channels"][channel]
            sample["pads"][channel] = dict(
                max_depth_mm=round(-row["min_depth_mm"], 6),
                contact_area_percent=round(100 * row["contact_pixels"] / 17500, 3),
                depth_um=[[int(cell), int(values[cell])] for cell in cells],
            )
    return samples

def publish(base):
    run = base / "runs/aurora_bench_20261116"
    with (run / "publication.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        progress = json.loads((base / "platform/state/output/roborsr_aurora/progress.json").read_text())
        report = []
        with tempfile.TemporaryDirectory(prefix="telemetry-", dir=run) as temporary:
            stage = Path(temporary)
            for case in progress["cases"]:
                if not case.get("frames") or not case.get("attempt"):
                    continue
                source = run / "cases" / case["id"] / "attempts" / case["attempt"] / "recording/frames.jsonl"
                if not source.is_file():
                    report.append(dict(case=case["id"], status="recording_unavailable"))
                    continue
                content = source.read_bytes()
                digest = hashlib.sha256(content).hexdigest()
                touch = json.loads((source.parents[1] / "tactile/report.json").read_text())
                if touch.get("source_frames_sha256") != digest or touch.get("frames") != case["frames"]:
                    raise ValueError("Tactile and gripper telemetry originate from different recordings")
                rows = [json.loads(line) for line in content.splitlines()]
                if len(rows) != case["frames"]:
                    raise ValueError("Published replay and recording frame count differ")
                payload = dict(
                    schema="roborsr.aurora_telemetry.v1",
                    case=case["id"], attempt=case["attempt"], fps=30,
                    source_sha256=digest,
                    gap_source="Euclidean distance between recorded positive/negative pad centres",
                    force_source="Magnitude of recorded PhysX net normal contact force vector in world frame",
                    simulated=True, hardware_calibration_validated=False,
                    depth_grid=dict(rows=35, columns=20, max_mm=1, pooling="5x5 spatial maximum", units="micrometres"),
                    samples=attach_tactile(convert(rows), source.parents[1] / "tactile"),
                )
                target = stage / case["id"] / (case["attempt"] + ".json")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(payload, separators=(",", ":")))
                report.append(dict(case=case["id"], status="published", frames=len(rows)))
            subprocess.run([
                str(base / "migration-tools/r2s"), "publish", str(stage),
                "output/roborsr_aurora/telemetry",
            ], check=True)
        (run / "telemetry_publication_report.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=Path.home() / "BanzhiFlywheel-data")
    publish(parser.parse_args().base)
