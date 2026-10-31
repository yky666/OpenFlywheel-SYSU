"""rsi_sealed.py: the probe's design on the real rsi/subjects.yaml and task configs, its gate on synthetic seed
folders, and the scores of a synthetic run (no Isaac)."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rsi_round as R  # noqa: E402
import rsi_sealed as S  # noqa: E402

SUBJECTS = R.load_subjects()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def fake_probe(out, tasks):
    p = S.plan(SUBJECTS, tasks)
    for j in p["jobs"]:
        profile = {"camera": {"ori_deg": 5}} if j["axis"] in ("camera", "all") else {}
        write(out / j["profile"], profile)
        folder = out / "layouts" / R.env_cfg_of(j["task"], profile) / str(j["seed"])
        names = [f"{j['task']}_{i}.json" for i in range(j["episodes"])]
        for name in names:
            write(folder / name, {"Table": {"default": "material_0122"}})
        write(folder / f"report_{j['task']}.json", {"layouts": dict.fromkeys(names, {})})
        write(folder / "split.json", {"split": "val"})
    write(out / "plan.json", p)
    m = R.build_manifest(p, out)
    write(out / "manifest.json", m)
    return p, m


def test_plan():
    tasks = S.tasks_of_run()
    p = S.plan(SUBJECTS, tasks)
    assert sum(j["episodes"] for j in p["jobs"]) == 12 * S.PER_TASK == 120
    for task in tasks:
        n = {S.kind(j): j["episodes"] for j in p["jobs"] if j["task"] == task}
        assert sum(n.values()) == 10 and n["L0"] == 2
        assert n["all"] == 3 + (5 - len(n) + 2)  # an axis the task cannot show goes to the all-axes set
    moved = {(r["task"], r["axis"]) for r in p["moved_to_all"]}
    assert ("arrange_largest_number", "instances") in moved
    all_job = next(j for j in p["jobs"] if j["axis"] == "all")
    assert all_job["levels"] == dict.fromkeys(SUBJECTS["axes"], "L2") and all_job["seed"] == 9062
    seeds = {(S.kind(j)): j["seed"] for j in p["jobs"]}
    assert len(set(seeds.values())) == 7 and all(9000 <= s < 9100 for s in seeds.values())


def test_gate_and_hold(tmp_path):
    out, assets, results = tmp_path / "sealed", tmp_path / "Assets", tmp_path / "eval_result"
    _, m = fake_probe(out, ["stack_bowls", "arrange_largest_number"])
    assert {e["role"] for e in m["layouts"]} == {"sealed"} and len(m["layouts"]) == 20
    assert {e["env_cfg"] for e in m["layouts"] if e["axis"] == "all"} == {
        "arx_x5_rsi_stack_bowls_cam5",
        "arx_x5_rsi_arrange_largest_number_cam5",
    }
    assert S.gate(out / "manifest.json")["passed"]
    seed, index = R.hold_folder(out / "manifest.json", assets)
    assert seed == S.HOLD_SEED
    for task, entries in index.items():
        run = range(1, len(entries)) if task == "stack_bowls" else range(len(entries))  # stack_bowls_0 unstable
        details = {str(n): {"layout_id": k, "success": False, "score": 0.0} for n, k in enumerate(run)}
        write(results / f"RoboDojo/{task}/OpenWAM/arx_x5/{seed}_hold/t0/_result.json", {"details": details})
    report = S.gate(out / "manifest.json", results)
    assert not report["passed"] and report["gate"]["hold_ran"]
    assert report["hold"]["stack_bowls"]["unstable"] == [index["stack_bowls"][0]]


def _result(root, run_id, task, env_cfg, seed, scores):
    d = root / "RoboDojo" / task / "OpenWAM" / "arx_x5" / f"{seed}_x" / f"{run_id}_{task}_{env_cfg}_{seed}"
    details = {str(i): {"layout_id": i, "success": s == 1, "score": s} for i, s in enumerate(scores)}
    write(d / "_result.json", {"eval_time": len(scores), "details": details})


def test_score_and_regression(tmp_path):
    _, m = fake_probe(tmp_path / "sealed", ["stack_bowls", "hang_mugs"])
    for rid, base in (("m0", 0.5), ("m1", 0.1)):
        for j in m["jobs"]:
            _result(tmp_path / "eval", rid, j["task"], j["env_cfg"], j["seed"], [base] * j["episodes"])
    manifest = tmp_path / "sealed" / "manifest.json"
    eps, missing = S.episodes(manifest, tmp_path / "eval", ["m0"])
    assert not missing and len(eps) == 20 and {e["run_id"] for e in eps} == {"m0"}
    eps[0]["score"] = 100.0  # stack_bowls L0 layout 0
    m0 = S.score(eps)
    assert m0["overall"]["n"] == 20 and abs(m0["overall"]["score"] - (19 * 50 + 100) / 20) < 1e-9
    assert m0["kinds"]["L0"]["n"] == 4 and m0["kinds"]["all"]["n"] == 6 and m0["kinds"]["camera"]["n"] == 2
    lo, hi = m0["tasks"]["stack_bowls"]["ci95"]
    assert lo == 50.0 and 50.0 < hi < 100.0 and m0["tasks"]["hang_mugs"]["ci95"] == [50.0, 50.0]
    assert S.score(eps) == m0  # fixed bootstrap seed
    eps1, _ = S.episodes(manifest, tmp_path / "eval", ["m1"])
    vs = S.score(eps1, {"model": "M_0", "episodes": eps})["vs_best"]
    assert vs["n"] == 20 and vs["regressed"] and vs["ci95"][1] < 0
    assert not S.score(eps, {"model": "M_0", "episodes": eps})["vs_best"]["regressed"]


def test_rerun_of_regenerated_layouts(tmp_path):
    """A layout regenerated in place takes the fix run's score, and G4 pairs it only with a score of the same file."""
    _, m = fake_probe(tmp_path / "sealed", ["stack_bowls", "hang_mugs"])
    for j in m["jobs"]:
        _result(tmp_path / "eval", "m0", j["task"], j["env_cfg"], j["seed"], [0.5] * j["episodes"])
    manifest = tmp_path / "sealed" / "manifest.json"
    before, _ = S.episodes(manifest, tmp_path / "eval", ["m0"])
    for j in m["jobs"]:
        if j["task"] == "hang_mugs":
            folder = tmp_path / "sealed" / j["folder"]
            for i in range(j["episodes"]):
                write(folder / f"hang_mugs_{i}.json", {"Table": {"default": "material_0123"}})
            _result(tmp_path / "eval", "m0_fix", "hang_mugs", j["env_cfg"], j["seed"], [0.9] * j["episodes"])
    eps, missing = S.episodes(manifest, tmp_path / "eval", ["m0", "m0_fix"])
    assert not missing and len(eps) == 20
    assert {e["run_id"] for e in eps if e["task"] == "hang_mugs"} == {"m0_fix"}
    assert S.score(eps)["tasks"]["hang_mugs"]["score"] == 90.0 and S.score(eps)["tasks"]["stack_bowls"]["score"] == 50
    vs = S.score(eps, {"model": "M_0 v1", "episodes": before})["vs_best"]
    assert vs["n"] == 10 and vs["unpaired"] == 10 and vs["score"] == 0.0
    assert S.score(eps, {"model": "M_0", "episodes": eps})["vs_best"]["n"] == 20
