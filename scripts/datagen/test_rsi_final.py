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


def test_score_drops_refill_layouts(tmp_path):
    tasks = tmp_path / "tasks.txt"
    tasks.write_text("make_toast\n")
    _result(tmp_path, "make_toast", "final_m4_make_toast_arx_x5_1", {0: 1.0, 2: 1.0, 3: 1.0})  # 1 abandoned, 3 refills
    _result(tmp_path, "make_toast", "final_m0_make_toast_arx_x5_1", {0: 0.0, 1: 0.5, 2: 0.0})
    _result(tmp_path, "make_toast", "start_make_toast", {0: 0.0, 1: 0.0, 2: 0.0})
    _result(tmp_path, "make_toast", "final_m4_make_toast_arx_x5_0", {0: 1.0, 1: 1.0, 2: 1.0})
    out = tmp_path / "final.json"
    argv = ["score", "--tasks-file", str(tasks), "--seeds", "0,1", "--episodes", "3", "--eval-root", str(tmp_path),
            "--new", "final_m4", "--base", "final_m0", "--base-fallback", f"{tmp_path}:start",
            "--out", str(out)]  # fmt: skip
    assert rsi_final.main(argv) == 0
    r = json.loads(out.read_text())
    assert r["refill"] == {"new:make_toast:1": [3]} and r["unscored"] == {"new:make_toast:1": [1]}
    assert r["base_source"] == {"make_toast:0": "start", "make_toast:1": "final_m0"}
    assert r["paired"]["tasks"]["make_toast"]["n"] == 5 and r["paired"]["tasks"]["make_toast"]["diff"] == 100


def test_score_takes_random_tasks_from_the_official_runs(tmp_path):
    tasks = tmp_path / "tasks.txt"
    tasks.write_text("push_T\npush_T_random\n")
    ref, off = tmp_path / "ref", tmp_path / "off"
    for t in ("push_T", "push_T_random"):
        _result(ref, t, f"final_m4_{t}_arx_x5_0", {0: 1.0})
        _result(ref, t, f"final_m0_{t}_arx_x5_0", {0: 0.0})
    _result(off, "push_T_random", "final_m4_off_push_T_random_arx_x5_0", {0: 0.0})
    _result(off, "push_T_random", "final_m0_off_push_T_random_arx_x5_0", {0: 0.5})
    out = tmp_path / "final.json"
    argv = ["score", "--tasks-file", str(tasks), "--seeds", "0", "--episodes", "1", "--eval-root", str(ref),
            "--new", "final_m4", "--base", "final_m0", "--random-from", f"{off}:final_m4_off:final_m0_off",
            "--out", str(out)]  # fmt: skip
    assert rsi_final.main(argv) == 0
    r = json.loads(out.read_text())
    assert r["paired"]["tasks"]["push_T"]["diff"] == 100 and r["paired"]["tasks"]["push_T_random"]["diff"] == -50
    assert r["base_source"] == {"push_T:0": "final_m0", "push_T_random:0": "final_m0_off"}


def test_manifest_and_asset_paths():
    m = rsi_final.manifest(["a", "b"], [1, 2], extra=[("a", 0), ("a", 1)])
    assert [(j["task"], j["seed"]) for j in m["jobs"]] == [("a", 1), ("b", 1), ("a", 2), ("b", 2), ("a", 0)]
    assert m["jobs"][0]["planned"] == 10 and m["jobs"][0]["env_cfg"] == "arx_x5"
    assert rsi_final.asset_path("clutter:cup/3") == "Object/RoboDojo/Clutter/cup/00003"
    assert rsi_final.asset_path("Articulation:laptop/1") == "Object/RoboDojo/Articulation/laptop/00001"
    assert rsi_final.asset_path("room:Simple_Room_red") == "Room/Simple_Room_red"
    assert rsi_final.asset_path("hdr:x.hdr") == "Background/x.hdr"
