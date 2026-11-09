"""Datasets of the simulation platform: what is released for training, kept in the platform database (kind
"simdataset"), not in the repo.

A dataset is a set of parts, each the exported collected data of one task (采集数据: an entry of
scripts/datagen/registry.json, named by it), so one dataset spans several tasks. Versions are separate records
`<slug>@v<n>` (benchmarks.BENCH_ID): a published or deprecated version keeps its parts, a change is a new version
(benchmarks.fork). The page sums the parts' episodes and frames and their 数据质检 progress (a part's episodes carry
its name as their dataset, scripts/datagen/qc_publish.py).
"""

import json
from pathlib import Path

from benchmarks import BENCH_ID as DATASET_ID

STATUSES = ("draft", "published", "deprecated")
DEFAULTS = [
    {
        "slug": "blocks",
        "name": "积木",
        "status": "draft",
        "description": "办公室 G1-D 实木积木：照图搭积木（小房子 / 牌坊 / 拱桥）和按卡片分拣（颜色、形状），"
        "脚本专家采集。",
        "parts": [
            "g1d_office_build_block_pattern_100",
            "g1d_office_sort_blocks_by_color_100",
            "g1d_office_sort_blocks_by_shape_100",
        ],
    },
    {
        "slug": "beans",
        "name": "倒豆",
        "status": "draft",
        "description": "G1-D 倒红豆：深圳实验室杯 / 马克杯、上海实验室倒半杯（真机站位）、"
        "办公室量杯（固定朝向与随机左右手），脚本专家采集。",
        "parts": [
            "g1d_shenzhen_pour_beans_cup_or_mug_500",
            "g1d_lab_pour_half_cup_red_beans_eps380_100",
            "g1d_office_pour_all_red_beans_measuring_cups_100",
            "g1d_office_pour_beans_random_hand_yaw_100",
        ],
    },
    {
        "slug": "robodojo",
        "name": "RoboDojo 官方数据",
        "status": "published",
        "description": "上游 RoboDojo 官方训练数据：双臂 ARX X5，34 个基础任务加演示任务 dlc，每个任务 100 条，"
        "共 3500 条、185.6 万帧（25 Hz，约 20.6 小时）。LeRobot v3.0（另有带末端位姿的 v3.0、v2.1、HDF5），"
        "在 Hugging Face / ModelScope 的 RoboDojo-Benchmark/RoboDojo，只读。",
        "parts": [
            f"robodojo_official_{task}_100"
            for task in (
                "arrange_largest_number build_tower classify_objects cover_blocks deposit_coin dlc fasten_screws "
                "fill_egg_holder fill_pen_holder fold_clothes hang_mugs imitate_sorting_sequence insert_key "
                "insert_tubes make_kong make_toast match_and_pick_from_conveyor organize_table pack_objects_into_box "
                "play_Xylophone play_stacking_toy play_tic_tac_toe plug_in_charger pour_balls_into_vase "
                "pour_liquid_into_cup press_by_number push_T put_bottles_into_dustbin sort_nesting_dolls_by_size "
                "stack_blocks stack_bowls store_laptop_and_headphones swap_T swap_blocks sweep_blocks"
            ).split()
        ],
    },
]


def parts(registry):
    """The collected data a dataset can be made of: the entries of registry.json (`registry`, a path), newest first."""
    path = Path(registry)
    entries = json.loads(path.read_text(encoding="utf-8")).get("datasets", []) if path.is_file() else []
    out = []
    for e in entries:
        loc = e.get("location")
        if isinstance(loc, dict):
            loc = ":".join(filter(None, [loc.get("host"), "/".join(filter(None, [loc.get("run"), loc.get("path")]))]))
        out.append(
            {
                "name": e["name"],
                "task": e.get("task"),
                "status": e.get("status"),  # released | incomplete | superseded
                "created": e.get("created"),
                "episodes": e.get("episodes"),
                "frames": e.get("frames"),
                "fps": e.get("fps"),
                "env_cfg": e.get("env_cfg"),
                "location": loc,
                "published": e.get("published"),
                "expert": e.get("expert"),  # <task>@v<n> of scripts/datagen/experts.json
            }
        )
    return out


def experts(manifest):
    """{task: [version, ...]} of scripts/datagen/experts.json (`manifest`, a path), without the source hashes."""
    path = Path(manifest)
    data = json.loads(path.read_text(encoding="utf-8")).get("experts", {}) if path.is_file() else {}
    return {task: [{k: v for k, v in e.items() if k != "sources"} for e in entries] for task, entries in data.items()}


def error(doc, part_names):
    """Why a dataset record is malformed, or ""."""
    if not str(doc.get("name") or "").strip():
        return "名称必填"
    if doc.get("status") not in STATUSES:
        return "状态是 draft、published 或 deprecated"
    picked = doc.get("parts")
    if not isinstance(picked, list) or not picked:
        return "至少包含一份采集数据"
    if len(set(picked)) != len(picked):
        return "同一份采集数据不能重复"
    if unknown := [p for p in picked if p not in part_names]:
        return f"registry.json 里没有：{'、'.join(map(str, unknown))}"
    return ""


def seed_defaults(store):
    """Write the default v1 of each dataset that has no version yet; returns how many were added."""
    have = {m[1] for d in store.list("simdataset") if (m := DATASET_ID.fullmatch(d["id"]))}
    added = 0
    for doc in DEFAULTS:
        if doc["slug"] not in have:
            store.update("simdataset", f"{doc['slug']}@v1", {**doc, "version": 1}, by="平台默认")
            added += 1
    return added
