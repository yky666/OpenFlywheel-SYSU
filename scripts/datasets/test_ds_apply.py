"""ds_apply.py: registered datasets become groups, GROUP@VERSION summaries fill their version.

Usage:
    python3 -m pytest scripts/datasets/test_ds_apply.py
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ds_apply


def version(name, **kw):
    return {
        "id": name,
        "name": name,
        "url": "",
        "source": "real",
        "episodes": None,
        "hours": None,
        "gb": None,
        "state": "已完备",
        "selectedEpisodes": None,
        "selectedHours": None,
        "note": "",
        "selectionNote": "",
        **kw,
    }


def test_registered_groups_and_version_summaries(tmp_path):
    inv = {
        "schemaVersion": 1,
        "date": "2026-10-31",
        "recordCount": 1,
        "method": "",
        "groups": [{"id": "robomind", "name": "RoboMIND (v1.0)", "versions": [version("RoboMIND (v1.0)", gb=10)]}],
    }
    (tmp_path / "inv.json").write_text(json.dumps(inv))
    incoming = tmp_path / "_incoming"
    incoming.mkdir()
    regs = {
        "robomind": {"id": "robomind", "name": "RoboMIND (v1.0)", "status": "ready", "existing": True},
        "feat": {"id": "feat", "name": "x_features_G", "status": "ignored"},
        "dl": {"id": "egoverse", "name": "EgoVerse", "status": "downloading"},
        "fineart": {
            "id": "fineart",
            "name": "FineART",
            "status": "ready",
            "source": "real",
            "url": "https://github.com/x/fineart",
        },
        "t1": {
            "id": "ewam-tac-bench2dex",
            "group_id": "ewam-tac",
            "name": "EWAM-Tac",
            "version": "Bench2Dex",
            "status": "ready",
            "source": "bogus",
        },
        "t2": {
            "id": "ewam-tac-dexwild",
            "group_id": "ewam-tac",
            "name": "EWAM-Tac",
            "version": "DexWild",
            "status": "ready",
            "url": "https://huggingface.co/datasets/x/dexwild",
        },
        "clash": {"id": "robomind", "name": "Another", "status": "ready"},
    }
    for k, r in regs.items():
        (incoming / f"{k}.json").write_text(json.dumps(r))
    sums = tmp_path / "_stats"
    (sums / "EWAM-Tac@DexWild").mkdir(parents=True)
    summary = {
        "name": "EWAM-Tac@DexWild",
        "complete": True,
        "episodes": 5,
        "frames": 300,
        "hours": 0.01,
        "hours_known_frames": 300,
        "how": ["parquet"],
        "units_done": 1,
        "fps": {},
        "errors": 0,
    }
    (sums / "EWAM-Tac@DexWild" / "summary.json").write_text(json.dumps(summary))

    ds_apply.main(tmp_path / "inv.json", sums, tmp_path / "out.json", incoming)
    out = json.loads((tmp_path / "out.json").read_text())

    groups = {g["name"]: g for g in out["groups"]}
    # existing, ignored, still downloading, id taken: no new group
    assert set(groups) == {"RoboMIND (v1.0)", "FineART", "EWAM-Tac"}
    assert out["recordCount"] == sum(len(g["versions"]) for g in out["groups"]) == 4
    fineart = groups["FineART"]["versions"][0]
    assert groups["FineART"]["id"] == "fineart" and fineart["url"] == "" and "github.com/x/fineart" in fineart["note"]
    ewam = groups["EWAM-Tac"]
    assert ewam["id"] == "ewam-tac" and [v["name"] for v in ewam["versions"]] == ["Bench2Dex", "DexWild"]
    bench, dexwild = ewam["versions"]
    assert bench["source"] == "unknown" and bench["episodes"] is None and bench["state"] == "已下载"
    assert dexwild["episodes"] == 5 and dexwild["selectedEpisodes"] is None  # source unknown: not counted in totals
    assert dexwild["url"].startswith("https://huggingface.co/")

    ds_apply.main(tmp_path / "out.json", sums, tmp_path / "again.json", incoming)
    assert json.loads((tmp_path / "again.json").read_text())["recordCount"] == 4  # a rerun adds nothing


def test_declared_from_registrations(tmp_path):
    dec = {"episodes": 6000, "hours": None, "url": "https://arxiv.org/abs/1", "quote": "6K+ trajectories"}
    inv = {"schemaVersion": 1, "date": "2026-10-31", "recordCount": 3, "method": "", "groups": [
        {"id": "rdt", "name": "RDT", "versions": [version("RDT")]},
        {"id": "kept", "name": "Kept", "versions": [version("Kept")], "declared": {**dec, "episodes": 1}},
        {"id": "bad", "name": "Bad", "versions": [version("Bad")]}]}  # fmt: skip
    (tmp_path / "inv.json").write_text(json.dumps(inv))
    incoming = tmp_path / "_incoming"
    incoming.mkdir()
    regs = {"rdt": {"id": "rdt", "name": "RDT", "existing": True, "declared": dec},
            "kept": {"id": "kept", "name": "Kept", "existing": True, "declared": dec},
            "bad": {"id": "bad", "name": "Bad", "declared": {**dec, "url": "http://x", "guess": "1"}}}  # fmt: skip
    for k, r in regs.items():
        (incoming / f"{k}.json").write_text(json.dumps(r))
    (tmp_path / "_stats").mkdir()

    ds_apply.main(tmp_path / "inv.json", tmp_path / "_stats", tmp_path / "out.json", incoming)
    groups = {g["name"]: g for g in json.loads((tmp_path / "out.json").read_text())["groups"]}
    assert groups["RDT"]["declared"] == dec
    assert groups["Kept"]["declared"]["episodes"] == 1  # an existing statement is never replaced
    assert "declared" not in groups["Bad"]
    assert not ds_apply.declared_ok({"hours": None, "url": "https://x"})
    assert not ds_apply.declared_ok({**dec, "hours": -1})
