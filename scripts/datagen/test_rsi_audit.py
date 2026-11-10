import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rsi_audit


def _layout(path, pos, ori=(1, 0, 0, 0), xlim=(-0.4, 0.4)):
    entry = {
        "label": "bowl_0",
        "default_pos": list(pos),
        "default_ori": list(ori),
        "xlim": list(xlim),
        "ylim": list(xlim),
    }
    pin = {"label": "base", "default_pos": [0.0, -0.3, 0.78], "default_ori": [1, 0, 0, 0], "xlim": None, "ylim": None}
    path.write_text(json.dumps({"Rigid": {"bowl": [entry], "base": [pin]}}))


def test_reuse_within_rule_two_and_pinned_fixtures(tmp_path):
    ref, gen = tmp_path / "ref", tmp_path / "gen"
    ref.mkdir()
    gen.mkdir()
    _layout(ref / "stack_bowls_random_0.json", (0.10, -0.20, 0.78))
    _layout(gen / "stack_bowls_0.json", (0.11, -0.20, 0.78))  # 1 cm, same yaw: reuse
    _layout(gen / "stack_bowls_1.json", (0.11, -0.20, 0.78), ori=(0.9962, 0, 0, 0.0872))  # 10 deg apart
    _layout(gen / "stack_bowls_2.json", (0.20, -0.20, 0.78))  # 10 cm apart
    idx = rsi_audit.reference_index([ref])
    hits, fixtures = rsi_audit.reuse(gen / "stack_bowls_0.json", idx)
    assert [h[0] for h in hits] == ["bowl_0"] and fixtures == ["base"]
    assert rsi_audit.reuse(gen / "stack_bowls_1.json", idx)[0] == []
    assert rsi_audit.reuse(gen / "stack_bowls_2.json", idx)[0] == []


def test_whole_layout_reuse_needs_every_movable_object(tmp_path):
    ref, gen = tmp_path / "ref", tmp_path / "gen"
    ref.mkdir()
    gen.mkdir()
    _layout(ref / "stack_bowls_0.json", (0.10, -0.20, 0.78))
    _layout(gen / "stack_bowls_0.json", (0.11, -0.20, 0.78))
    idx = rsi_audit.reference_index([ref])
    assert rsi_audit.reuse(gen / "stack_bowls_0.json", idx, whole_layout=True)[0]  # its only movable object matches
    data = json.loads((gen / "stack_bowls_0.json").read_text())
    data["Rigid"]["cup"] = [
        {"label": "cup_0", "default_pos": [0.3, -0.1, 0.78], "xlim": [-0.4, 0.4], "ylim": [-0.4, 0.4]}
    ]
    data["Rigid"]["cup"][0]["default_ori"] = [1, 0, 0, 0]
    (gen / "stack_bowls_1.json").write_text(json.dumps(data))
    ref_data = json.loads((ref / "stack_bowls_0.json").read_text())
    ref_data["Rigid"]["cup"] = [{"label": "cup_0", "default_pos": [-0.3, -0.1, 0.78], "default_ori": [1, 0, 0, 0]}]
    (ref / "stack_bowls_0.json").write_text(json.dumps(ref_data))
    idx = rsi_audit.reference_index([ref])
    assert rsi_audit.reuse(gen / "stack_bowls_1.json", idx, whole_layout=True)[0] == []  # the cup is elsewhere
    assert rsi_audit.reuse(gen / "stack_bowls_1.json", idx)[0]  # per object, the bowl alone collides


def test_cli_takes_whole_layout():
    import inspect

    assert "whole_layout" in inspect.signature(rsi_audit.audit_batch).parameters
    assert "--whole-layout" in inspect.getsource(rsi_audit.main)


def test_self_collision_exempts_cramped_tasks(tmp_path):
    sets = [tmp_path / s for s in ("0", "1")]
    for d in sets:
        d.mkdir()
    _layout(sets[0] / "pour_0.json", (0.10, -0.20, 0.78))
    _layout(sets[1] / "pour_0.json", (0.11, -0.20, 0.78))
    _layout(sets[0] / "stack_0.json", (0.10, -0.20, 0.78))
    _layout(sets[1] / "stack_0.json", (0.30, -0.10, 0.78))
    assert rsi_audit.self_collision(sets) == {"pour": 1.0, "stack": 0.0}


def test_step_limits_come_from_the_task_modules():
    limits = rsi_audit.step_limits()
    assert limits["stack_blocks"] == 550 and limits["arrange_largest_number"] == 1050
    assert limits["pour_liquid_into_cup"] == 400 and limits["stack_bowls_random"] == 800


def test_accepted_episodes_over_the_step_limit_are_rejected_alone(tmp_path, monkeypatch):
    import rsi_assets

    lay, ep = tmp_path / "layouts", tmp_path / "episodes"
    lay.mkdir()
    ep.mkdir()
    (lay / "split.json").write_text(json.dumps({"split": "train"}))
    _layout(lay / "stack_blocks_0.json", (0.10, -0.20, 0.78))
    for name, frames, accepted in (("e0", 300, True), ("e1", 441, True), ("e2", 500, False), ("e3", 440, True)):
        (ep / f"{name}.json").write_text(json.dumps({"accepted": accepted, "frames": frames}))
    monkeypatch.setattr(rsi_assets, "audit", lambda *args: [])
    b = dict(name="b", task="stack_blocks", layouts=str(lay), episode_dir=str(ep), seed=1400, accepted=3)
    b["episodes"] = ["e0.hdf5", "e1.hdf5", "e3.hdf5"]
    got = rsi_audit.audit_batch(b, None, {}, limits={"stack_blocks": 550})
    assert got["passed"] and got["episodes"] == 2
    assert got["too_long"] == [{"episode": "e1.hdf5", "frames": 441, "limit": 440.0}]
    b["episodes"].append("e2.hdf5")
    assert rsi_audit.episode_checks(b, 440.0)[0] == ["e2.hdf5"]
