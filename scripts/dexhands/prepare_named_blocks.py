"""Prepare reproducible independent Sharpa/Wuji named-block layouts without changing shared assets."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.g1d.build_asset import write_pattern_layouts  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int)
    parser.add_argument(
        "--cube-calibration", action="store_true", help="one frozen 20.1 g cube with two separated distractors"
    )
    args = parser.parse_args()
    args.count = args.count if args.count is not None else (1 if args.cube_calibration else 4)
    if args.cube_calibration and args.count != 1:
        parser.error("--cube-calibration requires --count 1")
    if args.count < 1:
        parser.error("--count must be positive")
    assets = args.assets.resolve()
    for short in ("sharpa", "wuji21", "wuji22"):
        task = f"g1d_{short}_pick_named_block"
        folder = assets / "Eval_Layout/RoboDojo" / task / str(args.seed)
        if folder.exists() and any(folder.iterdir()):
            raise FileExistsError(folder)
        if args.cube_calibration:
            folder.mkdir(parents=True, exist_ok=True)
            fixture = Path(__file__).with_name("fixtures") / "named_cube_calibration.json"
            (folder / "g1d_pick_named_block_0.json").write_bytes(fixture.read_bytes())
        else:
            write_pattern_layouts(assets, "g1d", "g1d_pick_named_block", folder, args.seed, args.count)
        hashes = {}
        for source in sorted(folder.glob("g1d_pick_named_block_*.json")):
            target = source.with_name(source.name.replace("g1d_pick_named_block", task))
            source.rename(target)
            hashes[target.name] = hashlib.sha256(target.read_bytes()).hexdigest()
        (folder / "dexhand_manifest.json").write_text(
            json.dumps(
                dict(
                    task=task,
                    seed=args.seed,
                    count=args.count,
                    mode="cube_calibration" if args.cube_calibration else "original",
                    sha256=hashes,
                ),
                indent=2,
            )
            + "\n"
        )


if __name__ == "__main__":
    main()
