"""Independently check recorded native nesting evidence and complete video frames."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import numpy as np


def audit(run):
    result = json.loads((run / "result.json").read_text())
    trace = json.loads((run / "trace.json").read_text())
    binding = json.loads((run / "asset_binding.json").read_text())
    assert result["passed"], result.get("error")
    assert len(trace) == result["controls"]
    times = np.asarray([row["physics_time_s"] for row in trace])
    assert np.allclose(np.diff(np.r_[0.0, times]), 1.0 / 30, atol=1e-7, rtol=0), (
        "Native clock is not30Hz"
    )
    assert [row["step"] for row in trace] == list(range(1, len(trace) + 1))
    assert all(
        np.isfinite(row["q"]).all() and np.isfinite(row["target"]).all()
        for row in trace
    )
    expected = {
        "hover",
        "descend",
        "close",
        "lift",
        "transfer",
        "lower_above_rim",
        "release",
        "lift_clear",
        "withdraw",
        "settle_nested",
    }
    assert expected.issubset({row["phase"] for row in trace})
    held = [
        row
        for row in trace
        if row["blue_bottom"] > 0.78
        and row["force_grasp"]
        and min(row["pad_impulses_ns"]) > 0.01
    ]
    assert len(held) >= 15
    stable = 0
    for row in trace:
        okay = (
            row["held_lift_seen"]
            and row["released"]
            and row["cup_contact"]
            and row["support_contact_proven"]
            and row["support_last_impulse_ns"] > 0.0001
            and row["inserted_m"] > 0.051
            and row["lateral_m"] < 0.022
            and row["tilt_deg"] < 5
            and row["white_tilt_deg"] < 5
            and row["goal_slide_m"] < 0.01
            and np.linalg.norm(row["blue_velocity_m_s"]) < 0.01
        )
        stable = stable + 1 if okay else 0
    assert stable >= 30
    assert not result.get("forbidden_contacts", [])
    assert (
        binding["robot_asset"] in ["g1d", "g1d_aurora_lite_ws"]
        and not binding["attachment_constraints"]
    )
    assert binding["cup_geometry_and_physics_unchanged"]
    for name, checksum in binding["sha256"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == checksum, name
    video = run / "complete.mp4"
    stream = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=nb_read_frames,r_frame_rate,width,height",
                "-of",
                "json",
                str(video),
            ],
            text=True,
        )
    )["streams"][0]
    assert int(stream["nb_read_frames"]) == len(trace)
    assert stream["r_frame_rate"] == "30/1"
    output = {
        "passed": True,
        "controls": len(trace),
        "native_duration_seconds": float(times[-1]),
        "decoded_video_frames": int(stream["nb_read_frames"]),
        "native_force_held_lift_frames": len(held),
        "final_stable_frames": stable,
        "final_inserted_m": trace[-1]["inserted_m"],
        "final_tilt_deg": trace[-1]["tilt_deg"],
        "replay_max_joint_state_error": result.get("replay_max_joint_state_error"),
        "robot_asset": binding["robot_asset"],
        "source_asset_hashes_verified": len(binding["sha256"]),
        "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
        "scope": "native simulation task and source-bound action replay; no physical-robot or policy-training claim",
    }
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    report = audit(args.run)
    (args.run / "independent_audit.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report))
