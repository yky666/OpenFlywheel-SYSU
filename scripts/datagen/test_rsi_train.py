import argparse
import json
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rsi_train


def _episode(d, i, task, accepted, h5=True):
    d.mkdir(parents=True, exist_ok=True)
    (d / f"episode_{i:06d}.json").write_text(json.dumps({"task": task, "accepted": accepted}))
    if h5:
        (d / f"episode_{i:06d}.hdf5").write_bytes(b"")


def test_stage_keeps_accepted_and_numbers_after_earlier_calls(tmp_path):
    batch = tmp_path / "batch"
    _episode(batch, 0, "stack_bowls", True)
    _episode(batch, 1, "stack_bowls", False)
    _episode(batch, 2, "hang_mugs", True)
    _episode(batch, 3, "hang_mugs", True, h5=False)
    episodes = rsi_train.accepted_episodes([batch])
    assert [h.name for h, _ in episodes] == ["episode_000000.hdf5", "episode_000002.hdf5"]

    generated = tmp_path / "generated"
    old = generated / "stack_bowls" / "arx_x5" / "data"
    old.mkdir(parents=True)
    (old / "episode_r01_000000.hdf5").write_bytes(b"")
    (old / "episode_r02_000000.hdf5").write_bytes(b"")
    plan = rsi_train.stage_plan(episodes, generated, 2)
    assert [(d.parent.parent.parent.name, d.name) for _, d, _ in plan] == [
        ("stack_bowls", "episode_r02_000001.hdf5"),
        ("hang_mugs", "episode_r02_000000.hdf5"),
    ]


def test_train_overrides_pin_init_stats_and_mix():
    a = argparse.Namespace(
        run_root="/d/rsi-x",
        official="/d/official",
        mix_official=0.5,
        steps=3000,
        save_steps=0,
        lr=2e-5,
        batch_size=8,
        grad_accum=1,
        grad_ckpt=True,
        warmup_ratio=0.05,
        lr_min_ratio=0.1,
        workers=8,
        round=2,
        generated="hdf5",
        extra=[],
    )
    ov = rsi_train.train_overrides(a, "/m/M_1", "/w/r02")
    assert "dataloader=rsi_mix" in ov and "training.finetune_ckpt_path=/m/M_1" in ov
    assert "dataloader.datasets.generated.dataset_dir=/d/rsi-x/generated" in ov
    assert "training.save_steps=3000" in ov and "dataloader.datasets.generated.weight=0.5" in ov
    stats = [o for o in ov if "normalization_stats_path" in o]
    assert len(stats) == 2 and all(o.endswith("=/m/M_1/normalization_stats.npy") for o in stats)
    assert (rsi_train.MIX_CONFIGS / "dataloader" / "rsi_mix.yaml").is_file()


def test_deploy_config_restores_the_robodojo_dataloader(tmp_path):
    init = {"model": {"a": 1}, "dataloader": {"type": "robodojo", "normalize_mode": "min-max", "action_mode": "eef"}}
    run = {"model": {"a": 1}, "dataloader": {"type": "mixture", "datasets": {}}, "training": {"max_steps": 10}}
    (tmp_path / "init.yaml").write_text(yaml.safe_dump(init))
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(run))
    cfg = yaml.safe_load(rsi_train.deploy_config(tmp_path / "run.yaml", tmp_path / "init.yaml"))
    assert cfg["dataloader"] == init["dataloader"] and cfg["rsi_train_dataloader"]["type"] == "mixture"
    assert cfg["training"]["max_steps"] == 10


def test_latest_checkpoint(tmp_path):
    for s in (200, 1000, 50):
        (tmp_path / f"checkpoint_step_{s}.safetensors").write_bytes(b"")
    step, path = rsi_train.latest_checkpoint(tmp_path)
    assert step == 1000 and path.name == "checkpoint_step_1000.safetensors"


def test_finalize_skips_the_dlc_log_dirs(tmp_path):
    for name in ("2026-10-30_09-00-00", "2026-10-31_15-20-25", "dlc-dlc49xk3vkbb29jt"):
        (tmp_path / name).mkdir()
    assert rsi_train.latest_run(tmp_path).name == "2026-10-31_15-20-25"


def _train_args(monkeypatch, *extra):
    argv = ["train", "--run-root", "/root/rsi-x", "--round", "2", "--init", "/mnt/data/m/M_1", "--steps", "3000"]
    seen = {}
    monkeypatch.setattr(rsi_train, "cmd_train_dlc", lambda a: seen.setdefault("a", a))
    rsi_train.main([*argv, "--backend", "dlc", *extra])
    return seen["a"]


def test_global_batch_splits_over_nodes():
    assert [rsi_train.per_gpu_batch(128, n) for n in (1, 2, 4, 8)] == [16, 8, 4, 2]
    with pytest.raises(SystemExit):
        rsi_train.per_gpu_batch(128, 3)


def test_dlc_job_spec(monkeypatch):
    a = _train_args(monkeypatch, "--nodes", "4")
    job = rsi_train.dlc_job("rsi-x-r02", "echo hi", 4, a)
    assert job["JobType"] == "PyTorchJob" and job["ResourceId"] == "quotajz7caynwy4i"
    assert job["DataSources"] == [
        {"DataSourceId": "d-88tn5egxf1zduc4xk1", "MountPath": "/mnt/data", "MountAccess": "RW"}
    ]
    (spec,) = job["JobSpecs"]
    assert spec["Type"] == "Worker" and spec["PodCount"] == 4 and spec["ResourceConfig"]["GPU"] == "8"
    assert job["Priority"] == 9
    assert spec["Image"].endswith("sglang:jepa-wam") and job["Settings"]["EnableRDMA"] is True
    assert json.loads(json.dumps(job)) == job


def test_worker_keeps_the_recipe_but_the_per_gpu_batch(monkeypatch):
    a = _train_args(monkeypatch, "--nodes", "2", "--save-steps", "1000", "--generated", "hdf5", "training.foo=1")
    argv = rsi_train.worker_argv(a, "/mnt/data/r/rsi-x", "/mnt/data/m/M_1", "/mnt/data/r/rsi-x/jobs/j", 8)
    got = {}
    monkeypatch.setattr(rsi_train, "cmd_dlc_worker", lambda w: got.setdefault("w", w))
    rsi_train.main(["dlc-worker", *argv])
    w = got["w"]
    assert (w.round, w.init, w.job_dir) == (2, "/mnt/data/m/M_1", "/mnt/data/r/rsi-x/jobs/j")
    a.run_root = w.run_root
    ov_dsw, ov_dlc = (rsi_train.train_overrides(x, "/i", "/o") for x in (a, w))
    assert [o for o in ov_dsw if o not in ov_dlc] == ["training.batch_size=16"]
    assert [o for o in ov_dlc if o not in ov_dsw] == ["training.batch_size=8"]
    assert "training.save_steps=1000" in ov_dlc and ov_dlc[-1] == "training.foo=1"


def test_steps_per_hour_from_tqdm():
    log = "boot\r  10/3000 [00:55<4:30:00, 5.5s/step]\r 20/3000 [01:50<4:29:00]\r1010/3000 [1:33:30<3:00:00]"
    steps, rate = rsi_train.steps_per_hour(log)
    assert steps == 1010 and rate == pytest.approx(1000 * 3600 / (5610 - 55))
    assert rsi_train.steps_per_hour("no progress") is None


def _stage_rows(run_root, *rows):
    (run_root / "lerobot").mkdir(parents=True, exist_ok=True)
    with open(run_root / "lerobot" / rsi_train.LEROBOT_INDEX, "a") as f:
        for rnd, name, tasks in rows:
            f.write(json.dumps({"round": rnd, "name": name, "tasks": tasks}) + "\n")


def test_lerobot_rounds_are_cumulative(tmp_path):
    _stage_rows(tmp_path, (2, "round02", {"stack_bowls": 3}), (1, "round01", {"hang_mugs": 1}))
    _stage_rows(tmp_path, (1, "round01", {"hang_mugs": 2}))
    assert rsi_train.lerobot_dirs(tmp_path, 1) == [tmp_path / "lerobot" / "round01"]
    assert [d.name for d in rsi_train.lerobot_dirs(tmp_path, 3)] == ["round01", "round02"]
    assert rsi_train.lerobot_rows(tmp_path)["round01"]["tasks"] == {"hang_mugs": 2}
    assert rsi_train.lerobot_dirs(tmp_path / "none", 3) == []


def test_lerobot_overrides_list_every_staged_round(tmp_path, monkeypatch):
    _stage_rows(tmp_path, (1, "round01", {}), (2, "round02", {}))
    a = _train_args(monkeypatch)
    a.run_root, a.round = str(tmp_path), 2
    ov = rsi_train.train_overrides(a, "/m/M_1", "/w/r02")
    lerobot = tmp_path / "lerobot"
    assert "dataloader=rsi_mix_lerobot" in ov and "dataloader=rsi_mix" not in ov
    assert f"dataloader.datasets.generated.dataset_dir=['{lerobot / 'round01'}','{lerobot / 'round02'}']" in ov
    stats = [o for o in ov if "normalization_stats_path" in o]
    assert stats == [
        f"++dataloader.datasets.{s}.normalization_stats_path=/m/M_1/normalization_stats.npy"
        for s in ("official", "generated")
    ]
    pod = rsi_train.train_overrides(a, "/i", "/o", [Path("/root/rsi-dlc/run/lerobot/round01")])
    assert "dataloader.datasets.generated.dataset_dir=['/root/rsi-dlc/run/lerobot/round01']" in pod
    a.round = 0
    with pytest.raises(SystemExit):
        rsi_train.train_overrides(a, "/i", "/o")
    mix = yaml.safe_load((rsi_train.MIX_CONFIGS / "dataloader" / "rsi_mix_lerobot.yaml").read_text())
    assert mix["defaults"][:2] == ["robodojo@datasets.official", "robodojo_lerobot@datasets.generated"]


def test_worker_argv_passes_the_generated_source(monkeypatch):
    a = _train_args(monkeypatch, "--nodes", "4")
    argv = rsi_train.worker_argv(a, "/mnt/data/r/rsi-x", "/mnt/data/m/M_1", "/mnt/data/r/rsi-x/jobs/j", 4)
    assert argv[argv.index("--generated") + 1] == "lerobot"


def test_stage_takes_lerobot_or_hdf5(tmp_path, monkeypatch):
    import numpy as np

    init = tmp_path / "M_0"
    init.mkdir()
    np.save(init / "normalization_stats.npy", {"eef": {"min": np.zeros(20), "max": np.ones(20)}})
    argv = ["stage", "--run-root", str(tmp_path), "--round", "1", "--init", str(init)]
    for extra in ([], ["--lerobot", "/x/round01", "/some/batch"]):
        with pytest.raises(SystemExit):
            rsi_train.main([*argv, *extra])
    seen = {}
    monkeypatch.setattr(rsi_train, "stage_lerobot", lambda a, run_root, lo, hi: seen.update(name=a.name, src=a.lerobot))
    rsi_train.main([*argv, "--lerobot", "modelscope:me/rsi_x_round01"])
    assert seen == {"name": None, "src": "modelscope:me/rsi_x_round01"}


def test_finalize_counts_the_generated_data_the_run_read(tmp_path):
    _stage_rows(tmp_path, (1, "round01", {"hang_mugs": 2, "stack_bowls": 1}), (2, "round02", {"stack_bowls": 4}))
    cfg = {"dataloader": {"datasets": {"generated": {"type": "robodojo_lerobot", "dataset_dir": ["/pod/round01"]}}}}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))
    got = rsi_train.generated_episodes(tmp_path, tmp_path / "config.yaml")
    assert got == {"generated_episodes": {"r01": {"hang_mugs": 2, "stack_bowls": 1}}, "generated_datasets": ["round01"]}
    cfg["dataloader"]["datasets"]["generated"] = {"type": "robodojo", "dataset_dir": str(tmp_path / "generated")}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "manifest.jsonl").write_text(json.dumps({"round": 1, "task": "stack_bowls"}) + "\n")
    got = rsi_train.generated_episodes(tmp_path, tmp_path / "config.yaml")
    assert got == {"generated_episodes": {"r01": {"stack_bowls": 1}}}
