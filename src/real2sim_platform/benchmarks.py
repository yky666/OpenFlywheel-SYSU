"""Test benchmarks: what a model is evaluated on, kept in the platform database (kind "benchmark"), not in the repo.

A benchmark is a set of jobs (task x env config x layout seed); a model is scored on the whole set. Its
generalization (a level 0-3 per axis, with a note on what varies) is fixed when it is created: an evaluation picks a
benchmark, not a generalization. Each layout is repeated `repeats` times (default 3); `expert` says whether scripted
experts run on the same layouts as a control. Versions are `<slug>@v<n>`; in-use versions keep jobs and
generalization fixed (change = new version). Scores come
from each evaluation's result.json (one run per job), as the success rate weighted by episodes (layouts) and as the
macro mean over jobs; the page computes both. A benchmark may group its jobs into `subsets` (each job names its
`subset`): every subset is scored on its own, the headline only over those with `scored` true, and each may carry
its own generalization (the benchmark's is then the envelope).
"""

import re

SLUG = re.compile(r"[a-z][a-z0-9_]{0,47}")
BENCH_ID = re.compile(r"([a-z][a-z0-9_]{0,47})@v([1-9]\d{0,3})")
SUBSET = re.compile(r"[A-Za-z][\w-]{0,31}")
STATUSES = ("draft", "active", "deprecated")
TWIN_CHECKS = (
    "stand",
    "placement",
    "start_pose",
    "objects",
)  # L0 twin: robot stand, object placement, start pose, objects
GEN_AXES = ("spatial", "scene", "object", "camera", "language")  # the page's AXES, each at L0-L3
# the upstream benchmark (scripts/internal/task_inventory.py without the g1d_ tasks); eval_nums in _task.yml
ROBODOJO_TASKS = (
    "align_blocks arrange_largest_number arrange_largest_number_random build_tower classify_objects "
    "classify_objects_by_language cover_blocks deposit_coin fasten_screws fill_egg_holder fill_pen_holder "
    "fold_clothes fold_clothes_random general_pickup hang_mugs hang_mugs_random imitate_sorting_sequence insert_key "
    "insert_tubes make_kong make_toast make_toast_random match_and_pick_from_conveyor organize_table "
    "pack_objects_into_box pack_objects_into_box_random pick_from_conveyor_by_image play_Xylophone play_stacking_toy "
    "play_tic_tac_toe plug_in_charger pour_balls_into_vase pour_by_language pour_liquid_into_cup "
    "pour_liquid_into_cup_random press_by_number push_T push_T_random put_bottles_into_dustbin solve_equation "
    "sort_nesting_dolls_by_size sort_nesting_dolls_by_size_random stack_blocks stack_blocks_by_language "
    "stack_blocks_random stack_bowls stack_bowls_random store_laptop_and_headphones store_laptop_and_headphones_random "
    "store_tools_in_toolbox swap_T swap_blocks sweep_blocks sweep_blocks_random"
).split()
ROBODOJO_25 = {
    t
    for base in (
        "arrange_largest_number fold_clothes hang_mugs make_toast pack_objects_into_box pour_liquid_into_cup push_T "
        "sort_nesting_dolls_by_size stack_blocks stack_bowls store_laptop_and_headphones sweep_blocks"
    ).split()
    for t in (base, f"{base}_random")
}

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
        "repeats": 3,
        "expert": True,
    },
    {
        "slug": "blocks",
        "name": "积木",
        "status": "active",
        "level": "L0",
        "scene": "",
        "description": (
            "G1-D 积木相关任务：深圳实验室叠积木 / 拾取，办公室照图搭积木与按卡片分拣（颜色、形状）。"
            "按基准整体打分；训练数据见数据集「积木」。"
        ),
        "jobs": [
            {"task": "g1d_stack_blocks", "env_cfg": "g1d_shenzhen_lab", "seed": 0, "layouts": 55},
            {"task": "g1d_general_pickup", "env_cfg": "g1d_shenzhen_lab", "seed": 0, "layouts": 34},
            {
                "task": "g1d_build_block_pattern",
                "env_cfg": "g1d",
                "seed": 900,
                "layouts": 30,
                "notes": "seed 900，小房子 / 牌坊 / 拱桥各 10；含 0–2 块干扰积木。",
            },
            {
                "task": "g1d_sort_blocks_by_color",
                "env_cfg": "g1d",
                "seed": 900,
                "layouts": 30,
                "notes": "seed 900，从训练用的 5 种颜色里抽两类分拣。",
            },
            {
                "task": "g1d_sort_blocks_by_shape",
                "env_cfg": "g1d",
                "seed": 900,
                "layouts": 30,
                "notes": "seed 900，从训练用的 5 种形状里抽两类分拣。",
            },
        ],
        "generalization": {
            "spatial": 2,
            "scene": 1,
            "object": 2,
            "camera": 0,
            "language": 0,
            "notes": (
                "深圳叠积木 / 拾取：物体位置按上游 RoboDojo 任务范围换算到深圳实验室，站位与训练一致。"
                "照图搭积木：双手可达带内随机摆位与 ±20° 朝向，0–2 块干扰积木，造型为最早 3 个图案轮流出现。"
                "按卡片分拣：每布局从训练的 5 种颜色或 5 种形状抽两类，每类两块随机摆放；托盘与卡片位置不变。"
                "相机、指令、灯光不变。"
            ),
        },
        "twin": {k: False for k in TWIN_CHECKS},
        "twin_notes": "深圳两项布局从上游换算，积木为 RoboDojo 官方积木；办公室三项用积木库与共享库 seed 900 布局。",
        "repeats": 3,
        "expert": True,
    },
    {
        "slug": "robodojo",
        "name": "RoboDojo 官方测评",
        "status": "active",
        "level": "G3",
        "scene": "robodojo_default",
        "description": "上游 RoboDojo 基准的全部 54 个任务（42 个基础任务 + 12 个 _random 泛化变体），双臂 ARX X5，"
        "arx_x5 配置、seed 0，每个任务按 _task.yml 的原生回合数（eval_nums 25 或 50，共 2100 回合），"
        "即 robodojo.sh benchmark --eval-num native。官方训练数据（数据集 robodojo@v1）只有其中 34 个基础任务。",
        "jobs": [
            {"task": task, "env_cfg": "arx_x5", "seed": 0, "layouts": 25 if task in ROBODOJO_25 else 50}
            for task in ROBODOJO_TASKS
        ],
        "generalization": {
            "spatial": 1,
            "scene": 3,
            "object": 3,
            "camera": 0,
            "language": 3,
            "notes": "按各任务配置的 xlim / ylim / rotate 随机摆放，和官方训练数据同一范围；相机不变。"
            "34 个基础任务和训练同分布；12 个 _random 变体换成训练没用过的物体实例（配置里另一组 index），"
            "并加两片区域各 10 个 Clutter 干扰物；8 个 open 任务（按语言 / 图片 / 算式选目标等）没有训练数据。"
            "档位取各任务里最高的一档。",
        },
        "twin": {k: False for k in TWIN_CHECKS},
        "twin_notes": "上游仿真基准，没有对应的真机工位，不做孪生。",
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
    subsets = doc.get("subsets")
    if subsets is not None and (err := subsets_error(subsets)):
        return err
    names = {s["id"] for s in subsets or []}
    seen = set()
    for i, job in enumerate(jobs, 1):
        if not isinstance(job, dict) or set(job) - {"task", "env_cfg", "seed", "layouts", "notes", "subset"}:
            return f"第 {i} 个条目只能有 task、env_cfg、seed、layouts、notes、subset"
        if job.get("task") not in tasks:
            return f"第 {i} 个条目：没有任务 {job.get('task')}"
        if not re.fullmatch(r"[\w-]+", str(job.get("env_cfg") or "")):
            return f"第 {i} 个条目：env_cfg 必填"
        for key in ("seed", "layouts"):
            if not isinstance(job.get(key), int) or isinstance(job.get(key), bool) or job[key] < (key == "layouts"):
                return f"第 {i} 个条目：{key} 要是{'正' if key == 'layouts' else '非负'}整数"
        if subsets is not None and job.get("subset") not in names:
            return f"第 {i} 个条目：subset 要是 subsets 里的一个编号"
        if subsets is None and "subset" in job:
            return f"第 {i} 个条目：基准没有定义 subsets，条目不能写 subset"
        key = (job["task"], job["env_cfg"], job["seed"])
        if key in seen:
            return f"第 {i} 个条目和前面重复（同一任务、env 配置和布局 seed）"
        seen.add(key)
    if subsets is not None and (empty := names - {j["subset"] for j in jobs}):
        return f"子集 {'、'.join(sorted(empty))} 没有条目"
    repeats = doc.get("repeats", 3)
    if not isinstance(repeats, int) or isinstance(repeats, bool) or repeats < 1:
        return "每个布局重复次数要是正整数"
    expert = doc.get("expert", True)
    if not isinstance(expert, bool):
        return "脚本专家对照要是 true 或 false"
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


def subsets_error(subsets):
    """Why a benchmark's subsets are malformed, or "": [{id, name, scored, generalization?}], at least one scored;
    the headline score counts the scored subsets only (e.g. the G0-G3 grades, not the single-axis diagnostics)."""
    if not isinstance(subsets, list) or not subsets:
        return "subsets 要是非空列表"
    ids = set()
    for i, s in enumerate(subsets, 1):
        if not isinstance(s, dict) or set(s) - {"id", "name", "scored", "generalization"}:
            return f"第 {i} 个子集只能有 id、name、scored、generalization"
        if not SUBSET.fullmatch(str(s.get("id") or "")) or s["id"] in ids:
            return f"第 {i} 个子集：id 必填、不重复（字母开头，字母、数字、_、-）"
        ids.add(s["id"])
        if not str(s.get("name") or "").strip():
            return f"第 {i} 个子集：名称必填"
        if not isinstance(s.get("scored"), bool):
            return f"第 {i} 个子集：scored（是否计入总分）要是 true 或 false"
        if "generalization" in s and (err := generalization_error(s["generalization"])):
            return f"第 {i} 个子集：{err}"
    if not any(s["scored"] for s in subsets):
        return "至少一个子集计入总分"
    return ""


def _merge_jobs(*docs):
    jobs, seen = [], set()
    for doc in docs:
        for job in doc.get("jobs") or []:
            key = (job["task"], job["env_cfg"])
            if key not in seen:
                seen.add(key)
                jobs.append(job)
    return jobs


def _merge_gen(*gens):
    gens = [g for g in gens if isinstance(g, dict)]
    if not gens:
        return None
    out = {k: max(g[k] for g in gens) for k in GEN_AXES}
    out["notes"] = "\n\n".join(g["notes"].strip() for g in gens if str(g.get("notes") or "").strip())
    return out


def consolidate_block_benchmarks(store):
    """One-time: fold block_pattern@v1 and block_sort@v1 into blocks@v2; deprecate the standalone slugs."""
    if store.get("benchmark", "blocks@v2"):
        return False
    base = store.get("benchmark", "blocks@v1")
    pattern = store.get("benchmark", "block_pattern@v1")
    sort = store.get("benchmark", "block_sort@v1")
    if not base or not pattern or not sort:
        return False
    if pattern.get("status") == "deprecated" and sort.get("status") == "deprecated":
        return False
    jobs = _merge_jobs(base, pattern, sort)
    gen = _merge_gen(base.get("generalization"), pattern.get("generalization"), sort.get("generalization"))
    fields = {
        k: v for k, v in base.items() if k not in ("id", "auto", "_by", "_at", "version", "status", "forked_from")
    }
    blocks_def = next(d for d in DEFAULTS if d["slug"] == "blocks")
    fields.update(
        {
            "version": 2,
            "status": "active",
            "scene": "",
            "description": blocks_def["description"],
            "jobs": jobs,
            "generalization": gen or blocks_def["generalization"],
            "twin_notes": blocks_def["twin_notes"],
            "forked_from": "blocks@v1",
            "merged_from": ["block_pattern@v1", "block_sort@v1"],
        }
    )
    store.update("benchmark", "blocks@v2", fields, by="平台默认")
    for bid, status in (
        ("blocks@v1", "deprecated"),
        ("block_pattern@v1", "deprecated"),
        ("block_sort@v1", "deprecated"),
    ):
        doc = store.get("benchmark", bid)
        if doc and doc.get("status") != status:
            store.update("benchmark", bid, {"status": status}, by="平台默认")
    return True


def seed_defaults(store):
    """Write the default v1 of each benchmark that has no version yet; returns how many were added."""
    have = {BENCH_ID.fullmatch(d["id"])[1] for d in store.list("benchmark") if BENCH_ID.fullmatch(d["id"])}
    added = 0
    for doc in DEFAULTS:
        if doc["slug"] not in have:
            store.update("benchmark", f"{doc['slug']}@v1", {**doc, "version": 1}, by="平台默认")
            added += 1
    consolidate_block_benchmarks(store)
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
