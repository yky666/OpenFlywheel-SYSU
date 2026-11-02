"""Test benchmarks: what a model is evaluated on, kept in the platform database (kind "benchmark"), not in the repo.

A benchmark is a set of jobs (task x env config x layout seed); a model is scored on the whole set. Its
generalization (a level 0-3 per axis, with a note on what varies) is fixed when it is created: an evaluation picks a
benchmark, not a generalization. Versions are separate records `<slug>@v<n>`: a version in use (active or deprecated)
keeps its jobs and generalization, a change is a new version, so scores on one version stay comparable. Scores come
from each evaluation's result.json (one run per job), as the success rate weighted by episodes (layouts) and as the
macro mean over jobs; the page computes both.
"""

import re

SLUG = re.compile(r"[a-z][a-z0-9_]{0,47}")
BENCH_ID = re.compile(r"([a-z][a-z0-9_]{0,47})@v([1-9]\d{0,3})")
STATUSES = ("draft", "active", "deprecated")
TWIN_CHECKS = (
    "stand",
    "placement",
    "start_pose",
    "objects",
)  # L0 twin: robot stand, object placement, start pose, objects
GEN_AXES = ("spatial", "scene", "object", "camera", "language")  # the page's AXES, each at L0-L3

DEFAULTS = [
    {
        "slug": "pour_beans",
        "name": "倒豆",
        "status": "active",
        "level": "L0",
        "scene": "real_scene5_shenzhen_lab",
        "description": "高量杯里的红豆倒进矮量杯或白色马克杯（2–5 个干扰物）。"
        "与 EWAM、OpenWAM、π0.5 深圳倒豆评测（10-22）同一批布局，已有结果可直接比较。",
        "jobs": [
            {
                "task": "g1d_pour_beans_cup_or_mug",
                "env_cfg": "g1d_shenzhen_lab_beans_collect",
                "seed": 900,
                "layouts": 50,
                "notes": "训练数据用 seed 500–521，900 不在其中；"
                "布局在 5090-2 运行目录 sz-cupmug-eval-20261022 的 Assets，共享库里没有",
            }
        ],
        "generalization": {
            "spatial": 1,
            "scene": 0,
            "object": 0,
            "camera": 0,
            "language": 0,
            "notes": "杯位按训练的范围随机摆放（seed 900，训练用 500–521），桌上 2–5 个干扰物和训练一样；"
            "灯光、物体、相机、指令和训练一致。",
        },
        "twin": {k: False for k in TWIN_CHECKS},
        "twin_notes": "还不是 L0 孪生：深圳站位没实测（g1d_shenzhen_lab 根节点 y=-0.73 是估计），"
        "seed 900 是随机摆位加干扰物，起始姿态是仿真默认。要做到和真机一致：现场卷尺量桌沿到根节点、横向偏移，"
        "头部画面叠图；杯位和起始关节取真机回合首帧（做法同上海 eps380 对齐）；对齐后的布局作为新版本。",
    },
    {
        "slug": "blocks",
        "name": "积木",
        "status": "active",
        "level": "L0",
        "scene": "real_scene5_shenzhen_lab",
        "description": "试点：深圳实验室同一场景下叠积木和拾取两个任务，按基准整体打分。",
        "jobs": [
            {"task": "g1d_stack_blocks", "env_cfg": "g1d_shenzhen_lab", "seed": 0, "layouts": 55},
            {"task": "g1d_general_pickup", "env_cfg": "g1d_shenzhen_lab", "seed": 0, "layouts": 34},
        ],
        "generalization": {
            "spatial": 1,
            "scene": 0,
            "object": 0,
            "camera": 0,
            "language": 0,
            "notes": "物体位置按上游任务的随机范围换算；场景、物体、相机、指令不变。",
        },
        "twin": {k: False for k in TWIN_CHECKS},
        "twin_notes": "布局是 build_asset.py 从上游任务换算的，不是真机摆放；"
        "积木还是 RoboDojo 官方积木，不是积木库的实木积木。",
    },
]


def error(doc, tasks):
    """Why a benchmark record is malformed, or ""."""
    if not str(doc.get("name") or "").strip():
        return "名称必填"
    if doc.get("status") not in STATUSES:
        return "状态是 draft、active 或 deprecated"
    jobs = doc.get("jobs")
    if not isinstance(jobs, list) or not jobs:
        return "至少一个任务条目"
    seen = set()
    for i, job in enumerate(jobs, 1):
        if not isinstance(job, dict) or set(job) - {"task", "env_cfg", "seed", "layouts", "notes"}:
            return f"第 {i} 个条目只能有 task、env_cfg、seed、layouts、notes"
        if job.get("task") not in tasks:
            return f"第 {i} 个条目：没有任务 {job.get('task')}"
        if not re.fullmatch(r"[\w-]+", str(job.get("env_cfg") or "")):
            return f"第 {i} 个条目：env_cfg 必填"
        for key in ("seed", "layouts"):
            if not isinstance(job.get(key), int) or isinstance(job.get(key), bool) or job[key] < (key == "layouts"):
                return f"第 {i} 个条目：{key} 要是{'正' if key == 'layouts' else '非负'}整数"
        key = (job["task"], job["env_cfg"])
        if key in seen:
            return f"第 {i} 个条目和前面重复（同一任务、同一 env 配置）"
        seen.add(key)
    twin = doc.get("twin", {})
    if (
        not isinstance(twin, dict)
        or set(twin) - set(TWIN_CHECKS)
        or not all(isinstance(v, bool) for v in twin.values())
    ):
        return "孪生检查只有 stand、placement、start_pose、objects，取值 true / false"
    if "generalization" in doc:
        return generalization_error(doc["generalization"])
    return ""


def generalization_error(gen):
    """Why a benchmark's generalization is malformed, or "": every axis at an integer level 0-3, and a note."""
    if not isinstance(gen, dict) or set(gen) != {*GEN_AXES, "notes"}:
        return f"泛化要写全 {'、'.join(GEN_AXES)} 五个维度的档位和说明 notes"
    if not all(isinstance(gen[k], int) and not isinstance(gen[k], bool) and 0 <= gen[k] <= 3 for k in GEN_AXES):
        return "泛化每个维度的档位是 0–3 的整数（L0 不变 … L3 分布外）"
    if not isinstance(gen["notes"], str) or not gen["notes"].strip():
        return "泛化说明必填：这个基准的布局在哪些方面和训练不同、怎么生成的"
    return ""


def seed_defaults(store):
    """Write the default v1 of each benchmark that has no version yet; returns how many were added."""
    have = {BENCH_ID.fullmatch(d["id"])[1] for d in store.list("benchmark") if BENCH_ID.fullmatch(d["id"])}
    added = 0
    for doc in DEFAULTS:
        if doc["slug"] not in have:
            store.update("benchmark", f"{doc['slug']}@v1", {**doc, "version": 1}, by="平台默认")
            added += 1
    return added


def fork(store, source, by, kind="benchmark"):
    """A new draft version of `source` with the same content; the next free version number of its slug. Also for the
    datasets (kind "simdataset", sim_datasets.py), versioned the same way."""
    doc = store.get(kind, source)
    m = BENCH_ID.fullmatch(source)
    if not doc or not m:
        return None
    versions = [int(x[2]) for d in store.list(kind) if (x := BENCH_ID.fullmatch(d["id"])) and x[1] == m[1]]
    version = max(versions) + 1
    fields = {k: v for k, v in doc.items() if k not in ("id", "auto", "_by", "_at")}
    return store.update(
        kind, f"{m[1]}@v{version}", {**fields, "version": version, "status": "draft", "forked_from": source}, by
    )
