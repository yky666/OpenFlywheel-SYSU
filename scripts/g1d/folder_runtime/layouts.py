"""Nominal original-pose folder layouts, using the actual original-room model."""

import json
import math
from pathlib import Path

from env.global_configs import object_dir
from scripts.g1d.five_scene_tasks import SCENES, scene_spec


def build(assets, env_cfg, seed=0, *, staging_offset_xy=(0.0, 0.0)):
    if len(staging_offset_xy) != 2 or not all(math.isfinite(float(v)) for v in staging_offset_xy):
        raise ValueError("Finite XY staging offset required")
    offset = [float(v) for v in staging_offset_xy]
    proposal_offset = list(offset)
    if math.hypot(*offset) > 0.1500001:
        raise ValueError("Staging proposal exceeds bounded15cm search")
    assets = Path(assets)
    spec = scene_spec(env_cfg, assets=assets)
    folder = json.loads((Path(object_dir("Rigid/rsr_a4_folder/00000", assets)) / "metadata.json").read_text())
    home = json.loads((Path(object_dir("Geometry/rsr_folder_home/00000", assets)) / "metadata.json").read_text())
    top = spec["table_top_m"]
    prior = json.loads(Path(__file__).with_name("layout_prior.json").read_text())
    offset = [a + b for a, b in zip(offset, spec["object_shift"])]

    def entry(category, label, z, meta, kind):
        return dict(
            category=category,
            category_idx=0,
            label=label,
            default_pos=[
                *[a + b for a, b in zip(prior["folder_xy"] if label == "folder" else prior["home_xy"], offset)],
                z,
            ],
            default_ori=[1, 0, 0, 0],
            scale=[1, 1, 1],
            relative_plane="Table",
            need_check_stable=False,
            physics=dict(prior["physics"][category]),
            visual={},
        )

    layout = dict(
        Room=dict(
            default=spec["room"],
            default_pos=spec["room_pos"],
            default_ori=[1, 0, 0, 0],
            scale=[1, 1, 1],
            table_height=top,
        ),
        Rigid=dict(rsr_a4_folder=[entry("rsr_a4_folder", "folder", top + 0.0015 + 0.008, folder, "rigid")]),
        Geometry=dict(rsr_folder_home=[entry("rsr_folder_home", "folder_home", top + 0.00075, home, "geometry")]),
    )
    out = assets / "Eval_Layout/RoboDojo" / env_cfg / str(seed)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "g1d_folder_return_0.json"
    if path.exists():
        raise FileExistsError(path)
    path.write_text(json.dumps(layout, indent=2) + "\n")
    if any(proposal_offset):
        (out / "folder_staging_proposal.json").write_text(
            json.dumps(
                dict(
                    source_layout_sha256=prior["source_sha256"],
                    offset_xy_m=proposal_offset,
                    canonical_scene_object_shift_xy_m=spec["object_shift"],
                    scope="isolated nominal staging proposal; original scene and physical assets unchanged",
                    formal_twin_g0_admitted=False,
                    native_validated=False,
                ),
                indent=2,
            )
            + "\n"
        )
    return path


def build_all(assets, seed=0):
    return [build(assets, env_cfg, seed) for env_cfg in SCENES]
