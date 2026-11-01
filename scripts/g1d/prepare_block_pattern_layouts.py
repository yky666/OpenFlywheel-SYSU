"""More layouts of g1d_build_block_pattern (照图搭积木) than build_asset.py's eval seeds 0-2, from the same generator
(build_asset.PATTERN_TASKS: layout i shows pattern i mod 3, drawn from an RNG keyed by task, seed and i, so seeds never
share a layout). Into <assets>/Eval_Layout/RoboDojo/g1d/<seed>/g1d_build_block_pattern_<i>.json.

    python scripts/g1d/prepare_block_pattern_layouts.py --assets <run>/Assets --seed 900 --count 30          # benchmark
    python scripts/g1d/prepare_block_pattern_layouts.py --assets <run>/Assets --seed 600 --count 150 --train # round

--train marks the folder split=train: the eval client refuses it, run_batch.py collects from it.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_asset  # noqa: E402

TASK, CONFIG = "g1d_build_block_pattern", "g1d"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True, help="seed folder of the layouts")
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--train", action="store_true", help="mark the folder split=train")
    args = parser.parse_args()
    if args.seed in build_asset.PATTERN_SEEDS:
        parser.error(f"seeds {build_asset.PATTERN_SEEDS} are build_asset.py's eval layouts")
    folder = args.assets / "Eval_Layout" / "RoboDojo" / CONFIG / str(args.seed)
    if list(folder.glob(f"{TASK}_*.json")):
        parser.error(f"{folder} already has {TASK} layouts")
    build_asset.write_pattern_layouts(args.assets, CONFIG, TASK, folder, args.seed, args.count)
    if args.train:
        (folder / "split.json").write_text(json.dumps({"split": "train", "task": TASK}) + "\n")
    print(f"wrote {args.count} {TASK} layouts to {folder}{' (train)' if args.train else ''}")


if __name__ == "__main__":
    main()
