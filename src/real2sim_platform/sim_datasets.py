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
                "env_cfg": e.get("env_cfg"),
                "location": loc,
                "published": e.get("published"),
            }
        )
    return out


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
