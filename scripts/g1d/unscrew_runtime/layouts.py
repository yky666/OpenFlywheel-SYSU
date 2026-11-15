"""Small-range, disjoint layouts in each of the five original platform scenes."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from env.global_configs import object_dir

TASK = "g1d_bimanual_unscrew"


def prepare_instruction_names(assets):
    """Add both languages only to this private target asset; shared files are read-only."""
    from scripts.objects.object_names import apply, load

    assets = Path(assets).resolve()
    oid = "Geometry/rsr_target_mat/00000"
    directory = Path(object_dir(oid, assets)).resolve()
    if not directory.is_relative_to(assets):
        raise ValueError("Prepare a private target-mat copy before assigning instruction names")
    return apply(directory.parents[2], {oid: load()[oid]})


def build(assets, scene, *, split="eval", seed=0, count=50):
    assets = Path(assets)
    from scripts.g1d.five_scene_tasks import runtime_environment, scene_spec

    aliases = {"office": "g1d", "counter": "g1d_counter"}
    config = runtime_environment(aliases.get(scene, scene))
    spec = scene_spec(config)
    if split not in ("train", "eval"):
        raise ValueError("Unsupported task split")
    source = assets / "Object/Real2Sim/Articulation/plastic_bottle/00000"
    meta = json.loads((source / "metadata.json").read_text())
    if meta.get("runtime_adapter", {}).get("source_pitch_m") != 0.0027:
        raise ValueError("Prepare the read-only-source native runtime adapter first")
    mat_meta = json.loads((Path(object_dir("Geometry/rsr_target_mat/00000", assets)) / "metadata.json").read_text())
    room, shift, table = spec["room"], spec["room_pos"], spec["table_top_m"]
    out = assets / "Eval_Layout/RoboDojo" / config / str(seed)
    if out.exists():
        raise FileExistsError(out)
    out.mkdir(parents=True)
    rng = np.random.default_rng(
        8391 + seed * 19 + (100000 if split == "train" else 0) + (1 if scene == "counter" else 0)
    )
    rows = []
    for i in range(count):
        xyz = np.r_[rng.uniform([0.07, -0.53], [0.09, -0.51]) + spec["object_shift"], table + 0.001]
        yaw = float(rng.uniform(-3, 3))
        q = Rotation.from_euler("z", yaw, degrees=True).as_quat()[[3, 0, 1, 2]].tolist()

        def entry(cat, idx, label, pos, ori, physics):
            return dict(
                category=cat,
                category_idx=idx,
                label=label,
                default_pos=pos,
                default_ori=ori,
                scale=[1, 1, 1],
                relative_plane="Table",
                need_check_stable=False,
                physics=physics,
                visual={},
            )

        layout = dict(
            Room=dict(default=room, default_pos=shift, default_ori=[1, 0, 0, 0], scale=[1, 1, 1], table_height=table),
            Articulation={
                "plastic_bottle": [
                    entry(
                        "plastic_bottle",
                        0,
                        "bottle",
                        xyz.tolist(),
                        q,
                        dict(meta["physics"], type="articulation", collision=True),
                    )
                ]
            },
            Geometry={
                "rsr_target_mat": [
                    entry(
                        "rsr_target_mat",
                        0,
                        "cap_zone",
                        [0.24 + spec["object_shift"][0], -0.52 + spec["object_shift"][1], table + 0.001],
                        [1, 0, 0, 0],
                        dict(mat_meta["physics"], type="geometry", collision=True),
                    )
                ]
            },
        )
        payload = json.dumps(layout, sort_keys=True, indent=2) + "\n"
        name = f"{TASK}_{i}.json"
        (out / name).write_text(payload)
        rows.append(
            dict(
                id=i,
                file=name,
                sha256=hashlib.sha256(payload.encode()).hexdigest(),
                bottle_xy=xyz[:2].tolist(),
                bottle_yaw_deg=yaw,
            )
        )
    if len({x["sha256"] for x in rows}) != count:
        raise ValueError("Duplicate layout")
    manifest = dict(
        task=TASK,
        split=split,
        scene=spec["scene"],
        env_cfg=config,
        seed=seed,
        layouts=rows,
        scope="User-approved near-nominal XY +/-1cm and yaw +/-3deg; fixed desk/root/physics",
        diagnostic_layouts=0,
        diagnostic_reason="Other axes have no levels; spatial variation is this 50-layout set",
        expert_admitted=0,
        expert_success_rate=None,
        trial_repeats=3,
        native_validation_pending=True,
    )
    (out / "split.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
