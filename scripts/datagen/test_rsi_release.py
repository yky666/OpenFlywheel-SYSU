import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rsi_release


def _round(tmp_path):
    """Run dir with one batch of two accepted episodes and a rejected dir with one recording and one bare sidecar."""
    run = tmp_path / "rsi-openwam-x5-r6"
    round_dir = run / "data/rounds/r1"
    episodes, rejected = round_dir / "episodes/stack_bowls-L0", round_dir / "rejected/stack_bowls-L0"
    episodes.mkdir(parents=True)
    rejected.mkdir(parents=True)
    quality = dict(task="stack_bowls", frames=10, accepted=True, layout_seed=1111, layout_id=0)
    for i in range(2):
        (episodes / f"episode_00000{i}.json").write_text(json.dumps(quality))
    (rejected / "episode_000002.json").write_text(json.dumps(dict(quality, accepted=False)))
    (rejected / "episode_000002.hdf5").write_bytes(b"")
    (rejected / "episode_000003.json").write_text(json.dumps(dict(quality, accepted=False, frames=0)))
    batch = dict(
        name="stack_bowls-L0",
        task="stack_bowls",
        combo="L0",
        levels={},
        explores=False,
        seed=1111,
        env_cfg="arx_x5",
        episode_dir=str(episodes),
        episodes=["episode_000000.hdf5", "episode_000001.hdf5"],
    )
    submission = dict(round=1, accepted=2, accepted_frames=20, batches=[batch])
    report = dict(
        round=1,
        accepted=True,
        episodes=2,
        rejected_batches=[],
        detail=[dict(batch="stack_bowls-L0", episodes=2, passed=True)],
    )
    return run, round_dir, submission, report


def test_repo_names():
    assert rsi_release.repo_names(Path("/x/rsi-openwam-x5-r6"), 1) == (
        "rsi_openwam_x5_r6_round01",
        "rsi_openwam_x5_r6_round01_rejected",
    )


def test_accepted_rejected_and_audit_match(tmp_path):
    _, round_dir, submission, report = _round(tmp_path)
    good = rsi_release.accepted(submission)
    assert [p.name for p, _, _ in good] == ["episode_000000.hdf5", "episode_000001.hdf5"]
    assert good[0][2] == dict(
        batch="stack_bowls-L0",
        task="stack_bowls",
        combo="L0",
        levels={},
        explores=False,
        batch_seed=1111,
        batch_env_cfg="arx_x5",
    )
    bad, unrecorded = rsi_release.rejected(round_dir, submission)
    assert [p.name for p, _, _ in bad] == ["episode_000002.hdf5"]
    assert unrecorded == ["rejected/stack_bowls-L0/episode_000003.json"]
    assert rsi_release.check_audit(submission, report, good) == []


def test_audit_mismatch_blocks_release(tmp_path):
    _, _, submission, report = _round(tmp_path)
    good = rsi_release.accepted(submission)
    report["detail"][0]["episodes"] = 1
    assert len(rsi_release.check_audit(submission, report, good)) == 1
    report = dict(report, accepted=False, episodes=3)
    assert len(rsi_release.check_audit(submission, report, good)) == 3
    submission["accepted_frames"] = 21
    assert any("frames" in p for p in rsi_release.check_audit(submission, report, good))


def test_unaccepted_sidecar_in_submission_fails(tmp_path):
    _, _, submission, _ = _round(tmp_path)
    path = Path(submission["batches"][0]["episode_dir"]) / "episode_000001.json"
    path.write_text(json.dumps(dict(task="stack_bowls", frames=10, accepted=False)))
    with pytest.raises(ValueError):
        rsi_release.accepted(submission)


def test_merge_replaces_same_name_first():
    registry = dict(about="x", datasets=[dict(name="a", v=1), dict(name="b")])
    merged = rsi_release.merge(registry, dict(name="a", v=2))
    assert merged == dict(about="x", datasets=[dict(name="a", v=2), dict(name="b")])
    assert [d["name"] for d in rsi_release.merge(registry, dict(name="c"))["datasets"]] == ["c", "a", "b"]


def test_delete_is_gated(tmp_path):
    run, round_dir, _, _ = _round(tmp_path)
    output = run / "lerobot"
    names = dict(zip(("accepted", "rejected"), rsi_release.repo_names(run, 1), strict=True))
    hdf5 = round_dir / "episodes/stack_bowls-L0/episode_000000.hdf5"
    hdf5.write_bytes(b"x")
    outside = tmp_path / "elsewhere.hdf5"
    outside.write_bytes(b"x")
    for name in names.values():
        (output / name).mkdir(parents=True)
        episodes = [dict(source=str(hdf5)), dict(source=str(outside))]
        (output / name / "rsi_episodes.json").write_text(json.dumps(episodes))
        (output / name / "export_verification.json").write_text(json.dumps(dict(unconverted=[])))
        record = dict(status="released", published="ModelScope dataset u/n (private, anonymous API 404), 3 files")
        (output / f"{name}.release.json").write_text(json.dumps(record))
    rsi_release.delete(output, names, round_dir, really=False)
    assert hdf5.exists()
    rsi_release.delete(output, names, round_dir, really=True)
    assert not hdf5.exists() and outside.exists()
    (output / f"{names['rejected']}.release.json").write_text(json.dumps(dict(status="incomplete", published="no")))
    with pytest.raises(SystemExit):
        rsi_release.delete(output, names, round_dir, really=True)


def test_too_long_episodes_move_to_the_rejected_release(tmp_path):
    _, _, submission, report = _round(tmp_path)
    good = rsi_release.accepted(submission)
    report |= dict(episodes=1, max_len_ratio=0.8)
    report["detail"][0] |= dict(episodes=1, too_long=[dict(episode="episode_000001.hdf5", frames=10, limit=8.0)])
    assert rsi_release.check_audit(submission, report, good) == []
    kept, moved = rsi_release.split_too_long(good, report)
    assert [p.name for p, _, _ in kept] == ["episode_000000.hdf5"] and [p.name for p, _, _ in moved] == [
        "episode_000001.hdf5"
    ]
    info = moved[0][2]
    assert info["referee_reject"] == "too_long" and info["reject_reason"] == "10 frames > 8 (0.8 x the task's step_lim)"
    assert info["batch"] == "stack_bowls-L0" and "referee_reject" not in kept[0][2]
    report["detail"][0]["episodes"] = 2  # an audit that still counts the too-long episode does not match
    assert len(rsi_release.check_audit(submission, report, good)) == 1
