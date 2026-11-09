"""ds_qc.py's per-episode checks on synthetic rows (no dataset, lerobot or video needed)."""

from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ds_qc

FPS = 30.0
PROFILE = {
    "key": "observation.state",
    "q1": [0.0, 0.0],
    "q99": [1.0, 1.0],
    "d2_p99": [0.001, 0.001],
    "binary": [False, True],
}


def episode(n=300):
    t = np.arange(n) / FPS
    state = np.stack([0.5 + 0.2 * np.sin(t), np.where(t > 3, 1.0, 0.0)], axis=1)  # a smooth joint and a gripper
    return {
        "timestamp": t,
        "frame_index": np.arange(n),
        "episode_index": np.zeros(n),
        "index": np.arange(n) + 1000,
        "observation.state": state,
    }


def check(frame, n_meta=None):
    n = len(frame["frame_index"])
    codes, m = ds_qc.check_rows(0, n if n_meta is None else n_meta, frame, PROFILE, FPS, {"observation.state": 2}, 1000)
    return codes, m


def test_clean_episode_passes_and_gripper_steps_are_not_jumps():
    codes, m = check(episode())
    assert codes == set() and m["jump_rows"] == 0 and m["sampling"]["anomalies"] == 0


def test_sampling_gaps_scale_with_fps():
    f = episode()
    f["timestamp"] = f["timestamp"].copy()
    f["timestamp"][100:] += 0.65 / FPS  # one 1.65-period interval: in the reject band
    assert 10015 in check(f)[0]
    f = episode()
    f["timestamp"] = f["timestamp"].copy()
    f["timestamp"][100:] += 1.0 / FPS  # one missing frame: recorded only
    codes, _ = check(f)
    assert 10016 in codes and not any(ds_qc.CODES[c][1] for c in codes)
    f["timestamp"][200:] += 5.0 / FPS
    assert 10017 in check(f)[0]


def test_jumps_extremes_and_structure():
    f = episode()
    f["observation.state"] = f["observation.state"].copy()
    f["observation.state"][150, 0] += 0.2  # one spike: short jump, recorded
    codes, m = check(f)
    assert 10009 in codes and not ds_qc.CODES[10009][1]
    f["observation.state"][160:200:2, 0] += 0.2  # a sawtooth: persistent
    assert 10010 in check(f)[0]
    f = episode()
    f["observation.state"] = f["observation.state"].copy()
    f["observation.state"][50:60, 0] = 5.0  # beyond q99 + range for 10 rows
    assert 10011 in check(f)[0]
    f["observation.state"][5, 0] = np.nan
    assert 10013 in check(f)[0]
    assert 10005 in check(episode(), n_meta=299)[0]
    f = episode()
    f["frame_index"] = f["frame_index"].copy()
    f["frame_index"][10] = 11
    assert 10005 in check(f)[0]
