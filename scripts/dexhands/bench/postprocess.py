"""Check recorded timing and render every completed attempt, including failures."""

import json
from pathlib import Path
import subprocess
import sys

import h5py
import numpy as np


def process(directory):
    directory = Path(directory)
    result = json.loads((directory / "result.json").read_text())
    checks = {}
    media = []
    with h5py.File(directory / "episode_000000.hdf5") as trajectory:
        frames = result["frames"]
        times = trajectory["privileged/time_s"][:]
        checks["timestamp_30_hz"] = len(times) > 1 and bool(np.allclose(np.diff(times), 1 / 30, atol=1e-5))
        checks["frame_count"] = len(times) == frames
        dimensions = []
        for key in trajectory["state"]:
            state = trajectory["state"][key][:]
            action = trajectory["action"][key][:]
            dimensions.append(state.shape[1])
            checks[key] = (
                state.shape == action.shape
                and state.shape[0] == frames
                and bool(np.isfinite(state).all() and np.isfinite(action).all())
            )
        checks["action_dimension"] = sum(dimensions) == result["action_dimension"]
        for camera in result["cameras"]:
            images = trajectory[f"vision/{camera}/colors"]
            checks[camera + "_frames"] = len(images) == frames
            destination = directory / (camera + ".mp4")
            temporary = directory / (camera + ".tmp.mp4")
            command = [
                "/usr/bin/ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-threads",
                "2",
                "-f",
                "image2pipe",
                "-framerate",
                "30",
                "-vcodec",
                "mjpeg",
                "-i",
                "pipe:0",
                "-an",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(temporary),
            ]
            with (directory / (camera + "_render.log")).open("w") as log:
                encoder = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log)
                try:
                    for frame in images:
                        encoder.stdin.write(bytes(frame))
                    encoder.stdin.close()
                    if encoder.wait(timeout=180) != 0:
                        raise RuntimeError("Video encoding failed for " + camera)
                finally:
                    if encoder.poll() is None:
                        encoder.terminate()
                        encoder.wait(timeout=10)
            probe = subprocess.check_output(
                [
                    "/usr/bin/ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_read_frames",
                    "-of",
                    "csv=p=0",
                    str(temporary),
                ],
                text=True,
            )
            checks[camera + "_video_frames"] = int(probe.strip()) == frames
            if not checks[camera + "_video_frames"]:
                raise RuntimeError("Rendered video length differs from the recorded trajectory")
            temporary.replace(destination)
            media.append({"camera": camera, "file": destination.name, "frames": frames, "fps": 30})
    report = {
        "recording_checks": checks,
        "recording_integrity_passed": all(checks.values()),
        "native_task_success": result["native_task_success"],
        "standard_qa_passed": False,
        "pending_qa": [
            "object-specific contact and collision audit",
            "native action replay",
            "official dataset export and independent dataset audit",
        ],
        "media": media,
    }
    temporary = directory / "qa.tmp.json"
    temporary.write_text(json.dumps(report, indent=2))
    temporary.replace(directory / "qa.json")
    return report


if __name__ == "__main__":
    process(sys.argv[1])
