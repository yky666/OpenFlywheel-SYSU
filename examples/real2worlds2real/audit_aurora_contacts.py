"""Inspect actual Aurora gel grip, shell clearance, cup-mouth contacts and tactile records."""

import argparse
import json
from pathlib import Path
import numpy as np


def audit(run):
    result = json.loads((run / "result.json").read_text())
    binding = json.loads((run / "asset_binding.json").read_text())
    trace = json.loads((run / "trace.json").read_text())
    samples = json.loads((run / "contact_samples.json").read_text())
    assert result["passed"], result.get("error")
    assert binding["robot_asset"] in ["g1d", "g1d_aurora_lite_ws"]
    aurora = binding["robot_asset"] == "g1d_aurora_lite_ws"
    assert binding["gripper"] == ("Aurora Lite V7" if aurora else "Dex1-1")
    assert not result["forbidden_contacts"]
    pad_names = binding["contact_pad_links"]
    pad_samples = [
        [r for r in samples if "blue_cup" in r["a"] + r["b"] and pad in r["a"] + r["b"]]
        for pad in pad_names
    ]
    assert all(any(r["impulse_ns"] > 0.0001 for r in rows) for rows in pad_samples)
    pad_penetration = max(
        0.0, -min(r["separation_m"] for rows in pad_samples for r in rows)
    )
    # Same0.25mm numerical overlap budget as upstream native_nesting assay.
    assert pad_penetration <= 0.00025, ("Gel penetration", pad_penetration)
    shells = [
        r
        for r in samples
        if "blue_cup" in r["a"] + r["b"]
        and "/Robot/" in r["a"] + r["b"]
        and not any(pad in r["a"] + r["b"] for pad in pad_names)
    ]
    shell_hits = [
        r
        for r in shells
        if r["separation_m"] < -0.00025
        or (r["separation_m"] < 0.0001 and r["impulse_ns"] > 0.0001)
    ]
    assert not shell_hits, (
        "Non-gel robot part collided with target cup",
        shell_hits[:2],
    )
    receiving = [
        r
        for r in samples
        if "white_cup" in r["a"] + r["b"] and "/Robot/" in r["a"] + r["b"]
    ]
    mouth_hits = [
        r
        for r in receiving
        if r["separation_m"] < -0.00025
        or (r["separation_m"] < 0.003 and r["impulse_ns"] > 0.0001)
    ]
    assert not mouth_hits, ("Robot contacted receiving cup", mouth_hits[:2])
    cup_samples = [
        r
        for r in samples
        if "blue_cup" in r["a"] + r["b"] and "white_cup" in r["a"] + r["b"]
    ]
    assert cup_samples
    cup_penetration = max(0.0, -min(r["separation_m"] for r in cup_samples))
    assert cup_penetration <= 0.00025, ("Cup-cup penetration", cup_penetration)
    tactile = []
    if aurora:
        tactile = [
            json.loads(line)
            for line in (run / "tactile_contacts.jsonl").read_text().splitlines()
        ]
        assert len(tactile) == len(trace)
        for row, sensor in zip(trace, tactile):
            assert (
                row["step"] == sensor["frame_id"]
                and row["physics_time_s"] == sensor["time_s"]
            )
            assert len(sensor["channels"]) == 4
            assert np.allclose(
                sensor["impulse_ns"], row["tactile_impulses_ns"], atol=0, rtol=0
            )
    return dict(
        passed=True,
        robot=binding["robot_asset"],
        gel_max_penetration_m=pad_penetration,
        cup_cup_max_penetration_m=cup_penetration,
        non_gel_target_collision_count=len(shell_hits),
        receiving_cup_collision_count=len(mouth_hits),
        minimum_reported_shell_gap_m=min(
            (r["separation_m"] for r in shells), default=None
        ),
        tactile_frames=len(tactile),
        tactile_channels=4 if aurora else 0,
        tactile_mode="Native rigid-gel contacts, not calibrated optical tactile images",
        expected_cup_support_contact=True,
        attachment_constraints=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    report = audit(args.run)
    (args.run / "contact_quality.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
