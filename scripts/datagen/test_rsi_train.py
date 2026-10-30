import argparse
import json
from pathlib import Path
import sys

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
        extra=[],
    )
    ov = rsi_train.train_overrides(a, "/m/M_1", "/w/r02")
    assert "dataloader=rsi_mix" in ov and "training.finetune_ckpt_path=/m/M_1" in ov
    assert "dataloader.datasets.generated.dataset_dir=/d/rsi-x/generated" in ov
    assert "training.save_steps=0" in ov and "dataloader.datasets.generated.weight=0.5" in ov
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
