"""Build isolated native rack layouts in the original registered rooms."""

import argparse
import json
from pathlib import Path

import numpy as np

from env.global_configs import ASSETS_PATH, object_dir
from scripts.g1d.five_scene_tasks import SCENES, scene_spec
from scripts.g1d.rack_native import TASK, rack_binding
from scripts.objects.file_rack_geometry import DEPTH, HEIGHT, WIDTH


def build(assets, env_cfg, seed=0, *, folder_xy=None, rack_xy=(0.38, -0.34)):
    assets = Path(assets)
    spec = scene_spec(env_cfg, assets=assets)
    if folder_xy is None:
        source = Path(__file__).resolve().parents[2] / "real2sim/scenes" / spec["scene"] / "usd/build_params.json"
        table = json.loads(source.read_text())["table"]
        front = float(table.get("front_y", -float(table["width"]) / 2)) + spec["room_pos"][1]
        # Keep the leading folder edge beyond the table so the lower jaw can
        # enter underneath. Account for each room's object-coordinate shift.
        folder_xy = (0.10, front + 0.12 - spec["object_shift"][1])
    positions = np.asarray([folder_xy, rack_xy], float)
    if positions.shape != (2, 2) or not np.isfinite(positions).all():
        raise ValueError("Two finite XY positions required")
    if np.all(np.abs(positions[0] - positions[1]) < [0.235 / 2 + WIDTH / 2 + 0.01, 0.32 / 2 + DEPTH / 2 + 0.01]):
        raise ValueError("Initial flat folder overlaps the rack footprint")
    positions += spec["object_shift"]
    folder = json.loads((Path(object_dir("Rigid/rsr_a4_folder/00000", assets)) / "metadata.json").read_text())
    rack = json.loads((Path(object_dir("Rigid/file_rack/00000", assets)) / "metadata.json").read_text())

    def entry(category, label, position, height, metadata):
        physics = dict(metadata["physics"], type="rigid", collision=True, contact_report=True)
        return dict(
            category=category,
            category_idx=0,
            label=label,
            default_pos=[*position, spec["table_top_m"] + height],
            default_ori=[1, 0, 0, 0],
            scale=[1, 1, 1],
            relative_plane="Table",
            need_check_stable=False,
            physics=physics,
            visual={},
        )

    layout = dict(
        Room=dict(
            default=spec["room"],
            default_pos=spec["room_pos"],
            default_ori=[1, 0, 0, 0],
            scale=[1, 1, 1],
            table_height=spec["table_top_m"],
        ),
        Rigid=dict(
            rsr_a4_folder=[entry("rsr_a4_folder", "folder", positions[0].tolist(), 0.008, folder)],
            file_rack=[entry("file_rack", "file_rack", positions[1].tolist(), HEIGHT / 2, rack)],
        ),
    )
    out = assets / "Eval_Layout/RoboDojo" / env_cfg / str(seed)
    out.mkdir(parents=True, exist_ok=True)
    target = out / (TASK + "_0.json")
    if target.exists():
        raise FileExistsError(target)
    target.write_text(json.dumps(layout, indent=2) + "\n")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path(ASSETS_PATH))
    parser.add_argument("--env-cfg", choices=SCENES, default="g1d_school")
    parser.add_argument("--seed", type=int, default=52000)
    args = parser.parse_args()
    rack_binding()
    print(build(args.assets, args.env_cfg, args.seed))


if __name__ == "__main__":
    main()
