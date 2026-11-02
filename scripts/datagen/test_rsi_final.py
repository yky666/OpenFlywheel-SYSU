import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rsi_final


def _result(root, task, name, scores):
    d = root / "RoboDojo" / task / "OpenWAM" / "arx_x5" / "0_ckpt_name=x,action_type=ee" / name
    d.mkdir(parents=True)
    details = {str(i): {"layout_id": i, "score": s} for i, s in scores.items()}
    (d / "_result.json").write_text(json.dumps({"eval_time": len(scores), "details": details}))


def test_paired_bootstrap():
    tasks, seeds = ["a", "b"], [0, 1]
    new = {("a", s): {i: 100.0 for i in range(10)} for s in seeds}  # +100 on every pair of a
    new |= {("b", s): {i: float(i % 2) * 100 for i in range(10)} for s in seeds}
    base = {("a", s): {i: 0.0 for i in range(10)} for s in seeds}
    base |= {("b", s): {i: float((i + 1) % 2) * 100 for i in range(10)} for s in seeds}  # b: +-100, mean 0
    del base[("a", 1)][9]  # unpaired layout: left out
    r = rsi_final.paired(new, base, tasks, seeds, n=2000)
    a, b, o = r["tasks"]["a"], r["tasks"]["b"], r["overall"]
    assert a["n"] == 19 and a["diff"] == 100 and a["ci95"] == [100, 100] and a["sig"] == "gain"
    assert b["n"] == 20 and b["diff"] == 0 and b["ci95"][0] < 0 < b["ci95"][1] and b["sig"] == ""
    assert o["diff"] == 50 and o["gains"] == ["a"] and o["losses"] == []
    assert o["ci95"][0] < 50 < o["ci95"][1] and o["ci95"][0] >= 25  # half of b's spread, a has none
    assert r == rsi_final.paired(new, base, tasks, seeds, n=2000)  # seeded


def test_collect_runner_and_start_naming(tmp_path):
    _result(tmp_path, "fold_clothes", "final_m0_fold_clothes_arx_x5_env1_0", {0: 1.0, 1: 0.5})
    _result(tmp_path, "fold_clothes", "final_m0_fold_clothes_arx_x5_1", {0: 0.0})
    _result(tmp_path, "fold_clothes", "rsi_start_x_fold_clothes", {0: 0.2})
    _result(tmp_path, "push_T", "rsi_start_x_push_T", {3: 0.0})
    got = rsi_final.collect(tmp_path, "final_m0", ["fold_clothes", "push_T"], [0, 1])
    assert got == {("fold_clothes", 0): {0: 100.0, 1: 50.0}, ("fold_clothes", 1): {0: 0.0}}
    assert rsi_final.collect_start(tmp_path, "rsi_start_x", ["fold_clothes", "push_T"]) == {
        ("fold_clothes", 0): {0: 20.0},
        ("push_T", 0): {3: 0.0},
    }


def test_manifest_and_asset_paths():
    m = rsi_final.manifest(["a", "b"], [1, 2], extra=[("a", 0), ("a", 1)])
    assert [(j["task"], j["seed"]) for j in m["jobs"]] == [("a", 1), ("b", 1), ("a", 2), ("b", 2), ("a", 0)]
    assert m["jobs"][0]["planned"] == 10 and m["jobs"][0]["env_cfg"] == "arx_x5"
    assert rsi_final.asset_path("clutter:cup/3") == "Object/RoboDojo/Clutter/cup/00003"
    assert rsi_final.asset_path("Articulation:laptop/1") == "Object/RoboDojo/Articulation/laptop/00001"
    assert rsi_final.asset_path("room:Simple_Room_red") == "Room/Simple_Room_red"
    assert rsi_final.asset_path("hdr:x.hdr") == "Background/x.hdr"
