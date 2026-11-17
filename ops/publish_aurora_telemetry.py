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
                    samples=convert(rows),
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
