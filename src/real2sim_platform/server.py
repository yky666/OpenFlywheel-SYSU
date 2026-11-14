"""Real2Sim data-collection platform: scene reconstruction, object assets, task collection and data QA in one web page.

Stdlib only (any python3 >= 3.10, no Isaac). On start, and on "从项目同步" in the page, it scans:
    real2sim/scenes/<dir>/                reference photos, camera fit, USD, check_report.json, previews, render, GLB
    env_cfg/scene/<name>.yml              the benchmark's own scenes (robodojo_<name>) and the tasks that load them
    task/RoboDojo/config/<task>.yml       tasks (scripts/internal/task_inventory.py), objects of the G1-D tasks
    <assets>/Object/<library>/<id>/       metadata.json / description.json of those objects; Real2Sim twins built here
                                          in Object/Real2Sim/, block sets in Object/Blocks/, the FMB benchmark's in
                                          Object/FMB/, the benchmark's own in Object/RoboDojo/
    <assets>/Eval_Layout/RoboDojo/<cfg>/  eval layouts per task and env config
    <eval-root>/**/_result.json           collected episodes and their camera videos (src/eval_client/eval_env.py)
Scan results go to each record's "auto"; what is entered in the page (measurements, check verdicts, QA) sits next to it
and survives rescans. A registered real object (twin) is also written to real2sim/objects/<id>/spec.json, next to its
photos, as the input for modeling it; the built asset reports its size per measured dimension (by name) in
metadata.json "measurements_mm", which the page checks against the measured values. A registered scene is written the
same way to real2sim/scenes/<scene>/registration.json, next to its reference/ photos, and a registered task definition
(goal, success check, object roles; locked once entered) to real2sim/tasks/<task>/registration.json; a registered task
shows in the task list before it is implemented. Data is collected in rounds per task
(real2sim/collections/<task>-r<n>/, each round with its own objects, scenes and generalization), models are registered
with their versions (models.py) and scored on test benchmarks (benchmarks.py). Records live in one SQLite file
(--db), together with the accounts: everyone signs in, and every change is stamped with the signed-in account's name.
System admins manage accounts in the page (成员管理) and give each account a role per product: on the simulation
platform admin, member or guest (read-only), on the datasets admin or viewer. The first system admin is created on the
server with --add-user NAME --admin. Each account can make API keys in the page for scripts (core.py: read or write,
never delete, and changes only to its own records). The datasets product is datasets.py.

Alone, this server is the whole platform. With --gateway-secret it is the simulation backend behind gateway.py
(BanzhiFlywheelWeb/SPLIT.md): the gateway serves the page and holds the accounts and keys, and this server only answers
requests whose identity the gateway signed. GET /api/sim/status reports this machine's GPUs and the runs on them.

Usage:
    python3 src/real2sim_platform/server.py --add-user alice --name 张三 --admin   # asks for the password
    python3 src/real2sim_platform/server.py         # http://127.0.0.1:8765
    python3 src/real2sim_platform/server.py --assets /path/to/shared/Assets \
        --eval-root eval_result --eval-root /data/robodojo-runs
"""

import argparse
from collections import Counter
import getpass
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sqlite3  # noqa: F401  (tests build old databases through server.sqlite3)
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

from scan_jobs import ScanJobs

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WEB = ROOT / "BanzhiFlywheelWeb"  # submodule: the page, core (accounts, signatures) and datasets
sys.path[:0] = [str(HERE), str(WEB)] + [str(ROOT / "scripts" / s) for s in ("internal", "g1d", "scenes", "datagen")]
sys.path.append(str(ROOT))
import appearance  # a scene's surface materials and desk height -> layouts
import benchmarks
import build_asset  # SCENES: env config -> real2sim scene
import catalog_policy
import core
from core import COOKIE, USERNAME, Store, hash_password  # noqa: F401  (ops.sh and the tests use server.Store, ...)
import datasets
import deformables
import models
import object_registration
import rsi_profile  # an upstream task's randomization profile -> scripts/datagen/x5_layouts.py
import sim_datasets
import task_inventory

from env.global_configs import OBJECT_LIBRARIES, object_dir

KINDS = (
    "scene",
    "object",
    "task",
    "episode",
    "embodiment",
    "evaluation",
    "prototype",
    "library",
    "dataset",
    "benchmark",
    "collection",
    "simdataset",
    "model",
)
LIBRARY_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")  # an admin-added public object library, e.g. objaverse
BUILTIN_LIBRARIES = ("real2sim", "robodojo")  # objects default to these by origin; not docs, cannot be removed
PROTOTYPES_DIR = ROOT / "real2sim" / "prototypes"
OBJECT_ID = re.compile(r"\w+/\w[\w-]*/\d+")  # <type>/<category>/<index>, e.g. Rigid/measuring_cup/00001
EXPECTED_CAMERAS = {"head", "left_wrist", "right_wrist"}  # same acceptance as scripts/internal/summarize_result.py
VIDEO_RE = re.compile(r"episode_(\d+)_cam_(.+)_(success|fail)\.mp4")
SKIP_DIRS = {".git", "_stream", "Assets", "third_party", "XPolicyLab", "__pycache__"}
OBJECTS_DIR = ROOT / "real2sim" / "objects"  # <id>/reference/: real-object photos (git LFS); <id>/preview/: renders
SCENE_ID = re.compile(r"real_scene\d+_[a-z0-9_]+")  # directory under real2sim/scenes/, e.g. real_scene5_kitchen
SCENE_CFG_DIR = ROOT / "env_cfg" / "scene"  # the benchmark's own scenes, shown as robodojo_<name>
BENCH_SCENES_DIR = ROOT / "real2sim" / "benchmark_scenes"  # <name>/preview/render/: their card renders
BENCH_SCENE_NAMES = {"default": "RoboDojo 默认桌面", "conveyor": "RoboDojo 传送带"}
# open-source scene libraries (scripts/scenes/open_scenes.py): <lib>/library.json, <lib>/scenes.json and
# <lib>/preview/<scene>/ renders; the scenes themselves stay on dsw-1's NAS, not on this machine
SCENE_LIBS_DIR = ROOT / "real2sim" / "scene_libraries"
TASKS_DIR = ROOT / "real2sim" / "tasks"  # <task>/registration.json: a task registered on the platform
TASK_ID = re.compile(r"[A-Za-z]\w*")  # task module name
EMBODIMENTS_DIR = ROOT / "real2sim" / "embodiments"  # <id>/registration.json and reference/ photos of a robot body
EMBODIMENT_ID = re.compile(r"[a-z][a-z0-9_]*")  # robot_name, e.g. g1d, g1d_mobile, x5
EVALS_DIR = ROOT / "real2sim" / "evals"  # <id>/request.json from the platform, <id>/result.json from the coding agent
COLLECTIONS_DIR = ROOT / "real2sim" / "collections"  # <task>-r<n>/: request.json or round.json, and result.json
ROUND_ID = re.compile(r"([A-Za-z]\w*)-r([1-9]\d{0,3})")  # collection round <n> of a task, e.g. g1d_stack_blocks-r2
EVAL_ID = re.compile(r"[a-z0-9][a-z0-9_-]*")  # also the policy name in eval_result/, e.g. openwam-step1000-20261021
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
SERVED_SUFFIXES = IMAGE_SUFFIXES | {".mp4", ".webm", ".mov", ".md", ".json", ".glb"}
MAX_UPLOAD = 25 << 20
# a scene's scan or CAD, optional next to its photos: one self-contained file each (a .gltf with side files goes
# in a .zip, as does an .obj with its .mtl and textures)
MESH_SUFFIXES = {".glb", ".usdz", ".usd", ".usdc", ".usda", ".obj", ".fbx", ".ply", ".stl", ".e57", ".zip"}
MAX_MESH = 2 << 30
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv"}  # a task's real-robot example videos, <task>/videos/
MAX_VIDEO = 2 << 30
# photos and videos: fresh for a minute, then shown from cache at once while the ETag is rechecked in the background;
# private, because they are only served to signed-in users
FILE_CACHE = "private, max-age=60, stale-while-revalidate=604800"
# renders and 3D models that get rebuilt in place (preview/, .glb): rechecked on every view (a 304 when unchanged), so a
# rebuilt scene shows at once instead of after one stale visit
PREVIEW_CACHE = "private, no-cache"
# the public entry is a tunnel of well under 1 Mbps: text goes out gzipped, cards load small WebP copies of images
GZIP_SUFFIXES = {".html", ".json", ".md"}
THUMB_WIDTHS = (320, 640, 1280)
THUMBS_DIR = ROOT / ".cache" / "thumbs"
_gzipped = {}  # path -> (etag, gzip bytes) of the last version served
mimetypes.add_type("image/webp", ".webp")  # missing from Python 3.10's table
GPU_SECONDS = 10  # nvidia-smi answers are reused this long


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def images(folder):
    return sorted(str(p) for p in Path(folder).glob("*") if p.suffix.lower() in IMAGE_SUFFIXES)


RELEASE_MARKER = ".r2s_release.json"  # in a mirror's Assets/: the asset library release it holds (asset_client.py)
_release = {}  # marker path -> (mtime_ns, doc)


def library_release(assets):
    """The release of the long-term asset library (ASSET_STORE.md) that the mirror at `assets` holds, or None for a
    library that is not a mirror (a local checkout), where everything on disk counts."""
    path = Path(assets) / RELEASE_MARKER
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return None
    if _release.get(path, (None,))[0] != mtime:
        _release[path] = (mtime, load_json(path) or {"release": None, "files": {}, "links": {}})
    return _release[path][1]


_hashes = {}  # real path -> (mtime_ns, size, sha256): a rescan hashes only what changed
_release_dirs = {}  # id(release doc) -> (doc, the folders holding its files)


def file_sha256(path):
    st = path.stat()
    hit = _hashes.get(path)
    if hit is None or hit[:2] != (st.st_mtime_ns, st.st_size):
        h = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        hit = _hashes[path] = (st.st_mtime_ns, st.st_size, h.hexdigest())
    return hit[2]


def published(path, assets, release):
    """Whether `path` is in the mirror's release: a file unchanged since, or a folder holding some of its files. A file
    made or edited on this machine, not submitted to the library, is not."""
    if release is None:
        return True
    real = Path(os.path.realpath(path))
    try:
        rel = real.relative_to(Path(assets).resolve().parent).as_posix()
    except ValueError:
        return False
    if real.is_dir():
        if _release_dirs.get(id(release), (None,))[0] is not release:
            dirs = {p.rsplit("/", n)[0] for p in release["files"] for n in range(1, p.count("/") + 1)}
            _release_dirs.clear()
            _release_dirs[id(release)] = (release, dirs)
        return rel in _release_dirs[id(release)][1]
    sha = release["files"].get(rel)
    try:
        return sha is not None and file_sha256(real) == sha
    except OSError:
        return False


def shown(assets):
    """The check for what of `assets` the platform shows: on a mirror, only what the asset library published."""
    release = library_release(assets)
    return lambda path: published(path, assets, release)


def scan_scenes():
    configs = {}
    for config, (scene_dir, *_) in build_asset.SCENES.items():
        configs.setdefault(scene_dir, []).append(config)
    found = {}
    for d in sorted(p for p in build_asset.SCENES_DIR.iterdir() if p.is_dir()):
        imported = load_json(d / "platform.json") or {}
        if imported.get("source") == "imported_simulation":
            entry = Path(imported.get("entry_path") or "")
            evidence = [str(p) for p in sorted((d / "evidence").glob("*.json")) if p.is_file()]
            found[d.name] = {
                **{
                    k: imported.get(k)
                    for k in (
                        "name",
                        "engine",
                        "status",
                        "summary",
                        "limits",
                        "entry_path",
                        "launch_command",
                        "validation",
                        "includes_robot",
                        "attribution",
                        "source_scene",
                    )
                },
                "source": "imported_simulation",
                "path": str(d),
                "configs": [],
                "rooms": [],
                "built": entry.is_file(),
                "model_version": file_version(entry) if entry.is_file() else None,
                "registered": True,
                "scripts": [],
                "docs": sorted(str(p) for p in d.glob("*.md")),
                "photos": [],
                "previews": [],
                "renders": images(d / "preview" / "render"),
                "model": None,
                "top_z": None,
                "size": [],
                "parts": None,
                "checks_total": 0,
                "checks_failed": [],
                "fit_views": 0,
                "fit_max_px": None,
                "evidence": evidence,
            }
            continue
        table = (load_json(d / "usd" / "build_params.json") or {}).get("table", {})
        checks = (load_json(d / "check_report.json") or {}).get("checks", [])
        views = [v for v in (load_json(d / "fit_photo.json") or {}).values() if isinstance(v, dict) and "point_px" in v]
        residuals = [px for v in views for key in ("point_px", "line_px") for px in v.get(key, {}).values()]
        rooms = sorted(p.name for p in d.glob("*.usd"))
        found[d.name] = {
            "name": (load_json(d / "scene_spec.json") or {}).get("name"),  # Chinese display name
            "path": str(d),
            "configs": configs.get(d.name, []),
            "rooms": rooms,
            "built": bool(rooms) and (d / "usd" / "scene.usda").exists(),
            "model_version": scene_model_version(d / "usd" / "scene.usda") if rooms else None,
            "scripts": sorted(p.name for p in d.glob("*.py")),
            "docs": sorted(str(p) for p in d.glob("*.md")),
            "photos": images(d / "reference"),
            "meshes": [
                {"path": str(p), "size": p.stat().st_size}
                for p in sorted((d / "mesh").glob("*"))
                if p.is_file() and p.suffix.lower() in MESH_SUFFIXES
            ],
            "registered": (d / "registration.json").is_file(),
            "previews": sorted(str(p) for p in (d / "preview").glob("*.jpg")),
            "renders": images(d / "preview" / "render"),  # scripts/scenes/render_scenes.py
            "model": str(d / "preview" / "scene.glb") if (d / "preview" / "scene.glb").is_file() else None,
            "top_z": table.get("top_z"),
            "size": [table.get("length"), table.get("width")],
            "checks_total": len(checks),
            "checks_failed": [c.get("name") for c in checks if not c.get("ok")],
            # real_scene1 has SfM cameras from a video instead of a photo fit
            "fit_views": len(views) or len(load_json(d / "reference" / "cameras_scene.json") or {}),
            "fit_max_px": max(residuals) if residuals else None,
            "parts": parts_summary(load_json(d / "usd" / "parts.json")),  # scripts/scenes/scene_parts.py
            "appearance": load_json(d / "appearance.json"),
        }
    return found


def parts_summary(parts):
    """What the platform uses of usd/parts.json: per role its meshes (path, uv_m) and materials, and the desk's lift;
    the 3D preview swaps materials and moves the desk on the same meshes."""
    if not parts:
        return None
    return {k: parts.get(k) for k in ("top_z", "roles", "lift", "fixed_reason")}


def material_library():
    """real2sim/materials/library.json with each entry's thumbnail (preview/<id>.jpg, not in git), if made."""
    entries = load_json(appearance.LIBRARY) or []
    for e in entries:
        thumb = appearance.LIBRARY.parent / "preview" / f"{e['id'].replace('/', '__')}.jpg"
        e["thumb"] = str(thumb) if thumb.is_file() else None
        e["roles"] = [role for role in appearance.ROLES if appearance.fits(e, role)]
        e["scene_roles"] = {
            scene: [role for role in appearance.ROLES if appearance.fits(e, role, scene)]
            for scene in appearance.SURFACE_POOLS["scenes"]
        }
    return entries


def write_appearance(scene, settings):
    """Check the platform's appearance settings against the scene's parts and the library, then write
    real2sim/scenes/<scene>/appearance.json (removed when nothing is set); returns an error message or None."""
    scene_dir = build_asset.SCENES_DIR / scene
    if not (scene_dir / "usd" / "parts.json").is_file():
        return "这个场景还没有 usd/parts.json：先跑 scripts/scenes/scene_parts.py"
    parts, _, library = appearance.load(scene_dir)
    fixed, pools = settings.get("fixed") or {}, settings.get("random") or {}
    ids = [fixed.get(r) for r in appearance.ROLES] + [m for r in appearance.ROLES for m in pools.get(r) or []]
    unknown = [m for m in ids if m and m != appearance.ORIGINAL and m not in library]
    if unknown:
        return f"材质库里没有 {'、'.join(unknown)}"
    picked = [(r, fixed.get(r)) for r in appearance.ROLES] + [
        (r, m) for r in appearance.ROLES for m in pools.get(r) or []
    ]
    unfit = [
        f"{m}（{r}）" for r, m in picked if m and m != appearance.ORIGINAL and not appearance.fits(library[m], r, scene)
    ]
    if unfit:
        return f"材质不适合这类表面：{'、'.join(unfit)}"
    span = pools.get("table_top_z") or []
    heights = [z for z in [fixed.get("table_top_z"), *span] if z is not None]
    if not all(isinstance(z, int | float) for z in heights):
        return "桌高要填数字（米）"
    if span and (len(span) != 2 or None in span or span[0] > span[1]):
        return "随机桌高范围要填最低和最高两个值"
    lift = parts.get("lift")
    if heights and not lift:
        return f"这个场景的桌子不能升降：{parts.get('fixed_reason') or '没有升降结构'}"
    if heights and not all(lift["range"][0] <= z <= lift["range"][1] for z in heights):
        return f"桌高要在升降行程 {lift['range'][0]}–{lift['range'][1]} m 内"
    body = compact({"fixed": fixed, "random": {k: v for k, v in pools.items() if v}})
    path = scene_dir / "appearance.json"
    if body:
        path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        path.unlink(missing_ok=True)
    return None


def yml_sections(path):
    """{section: {key: value}} of a flat two-level yml such as env_cfg/scene/default.yml; deeper keys are skipped."""
    # ponytail: line reader (PyYAML only exists in the sim env); yaml.safe_load if scene configs grow nesting
    sections, current = {}, None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#")[0].rstrip()
        if m := re.fullmatch(r"(\w+):", line):
            current = sections.setdefault(m[1], {})
        elif (m := re.fullmatch(r"  (\w+):\s*(.+)", line)) and current is not None:
            try:
                current[m[1]] = json.loads(m[2].lower() if m[2].lower() in ("true", "false") else m[2])
            except ValueError:
                current[m[1]] = m[2].strip("'\"")
    return sections


def scan_benchmark_scenes(tasks):
    """The benchmark's scenes (env_cfg/scene/*.yml) and the upstream tasks that load each, per _task.yml."""
    index = ROOT / "task" / "RoboDojo" / "config" / "_task.yml"
    default = yml_sections(index).get("common", {}).get("scene_config", "default")
    picked, task = {}, None  # tasks: <task>: scene_config: <name>, as utils/pipeline_utils.process_config reads it
    for raw in index.read_text(encoding="utf-8").splitlines():
        if m := re.fullmatch(r"  (\w+):\s*", raw.split("#")[0]):
            task = m[1]
        elif (m := re.fullmatch(r"    scene_config:\s*['\"]?(\w+)['\"]?\s*", raw.split("#")[0])) and task:
            picked[task] = m[1]
    found = {}
    for path in sorted(SCENE_CFG_DIR.glob("*.yml")):
        cfg, name = yml_sections(path), path.stem
        room, table, background = cfg.get("Room", {}), cfg.get("Table"), cfg.get("Background", {})
        scale, pos = (table or {}).get("scale") or [None] * 3, (table or {}).get("default_pos") or [None] * 3
        upstream = (t for t, info in tasks.items() if info["dimension"] != "custom")
        users = sorted(t for t in upstream if picked.get(t, default) == name)
        found[f"robodojo_{name}"] = {
            "source": "robodojo",
            "name": BENCH_SCENE_NAMES.get(name, f"RoboDojo {name}"),
            "path": str(path),
            "room": room.get("default"),
            "room_random": bool(room.get("random")),
            "table_material": (table or {}).get("default"),
            "background": background.get("default"),
            "top_z": round(pos[2] + scale[2] / 2, 3) if table and None not in (pos[2], scale[2]) else None,
            "size": scale[:2] if table else [None, None],
            "tasks": users,
            "renders": images(BENCH_SCENES_DIR / name / "preview" / "render"),
        }
    return found


def scene_libraries():
    """library.json of each open-source scene library, with its scene count."""
    libs = []
    for path in sorted(SCENE_LIBS_DIR.glob("*/library.json")):
        meta = load_json(path) or {}
        libs.append({**meta, "id": path.parent.name, "scenes": len(load_json(path.parent / "scenes.json") or [])})
    return libs


def scan_library_scenes():
    """The scenes of the open-source scene libraries as <lib>/<scene>: not twins, never reviewed or built here."""
    found = {}
    for path in sorted(SCENE_LIBS_DIR.glob("*/scenes.json")):
        lib = path.parent
        if not (lib / "library.json").is_file():
            continue
        for scene in load_json(path) or []:
            sid = str(scene.get("id", ""))
            if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", sid):
                continue
            found[f"{lib.name}/{sid}"] = {
                **{k: v for k, v in scene.items() if k != "id"},
                "source": "library",
                "library": lib.name,
                "scene": sid,
                "renders": images(lib / "preview" / sid),
            }
    return found


def config_objects(path, sections=("Rigid", "Fluid", "Garment", "Articulation", "Dynamic")):
    """{asset id: labels} of a task yml's object groups, e.g. {"Rigid/plastic_cup/00000": ["source_cup"]}."""
    # ponytail: line reader for the flat task-config layout (PyYAML only exists in the sim env); yaml.safe_load if
    # configs ever use nested flow lists or anchors
    objects, section, group, category = {}, None, [], None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#")[0].rstrip()
        if m := re.match(r"(\w+):", line):
            section = m[1]
        elif section not in sections:
            continue
        elif re.match(r"\s{2}-", line):
            group = []
        elif m := re.search(r"\bname:\s*\"?([\w-]+)", line):
            category = m[1]
        elif m := re.search(r"\bindex:\s*\[(.*)\]", line):
            for index in re.findall(r"\d+", m[1]):
                group.append(f"{section}/{category}/{int(index):05d}")
                objects.setdefault(group[-1], [])
        elif m := re.search(r"\blabel:\s*\[(.*)\]", line):
            for oid in group:
                objects[oid] += [label for label in re.findall(r"[\w-]+", m[1]) if label not in objects[oid]]
    return objects


RSI_SECTIONS = ("Rigid", "Geometry", "Articulation", "Garment")  # the sections x5_layouts.py swaps instances in


def instance_pools(task):
    """Training and held-out instances of an upstream task: its base task's config, and what only the _random variant
    adds (the benchmark's unseen instances), as {category: [index]}."""
    base, variant = rsi_profile.holdout_split(task)

    def by_category(name):
        path = ROOT / "task" / "RoboDojo" / "config" / f"{name}.yml"
        found = {}
        for oid in config_objects(path, RSI_SECTIONS) if path.is_file() else {}:
            _, category, index = oid.split("/")
            found.setdefault(category, set()).add(int(index))
        return found

    train, seen = by_category(base), by_category(variant) if variant else {}
    held = {c: sorted(i - train.get(c, set())) for c, i in seen.items() if i - train.get(c, set())}
    new = {"train": {}, "exam": {}}  # instances no official layout uses (rsi/assets/pools.json), per pool
    tiers = load_json(rsi_profile.rsi_assets.POOLS) or {"pools": {}}
    for pool, found in new.items():
        for asset_id in tiers["pools"].get(pool, {}).get("instances", []):
            category, index = asset_id.partition(":")[2].split("/")
            if category in train:
                found.setdefault(category, []).append(int(index))
    pools = {c: sorted(i) for c, i in train.items()}
    return {"base": base, "variant": variant, "train": pools, "holdout": held, "new": new}


def write_randomization(task, profile, assets, pools=None):
    """Check a profile from the task drawer and write real2sim/benchmark_tasks/<task>/randomization.json (removed when
    it is null); returns an error message or None."""
    path = rsi_profile.PROFILES_DIR / task / "randomization.json"
    if profile is None:
        path.unlink(missing_ok=True)
        return None
    pool = profile.get("pool", "train") if isinstance(profile, dict) else "train"
    if pool not in ("train", "exam"):
        return "pool 只能是 train（数据方）或 exam（评测方）"
    if error := rsi_profile.check(profile, rsi_profile.options(assets, pool, pools, shown(assets))):
        return error
    library = {entry["id"]: entry for entry in material_library()}
    for key, role in (("tables", "tabletop"), ("grounds", "floor"), ("walls", "wall")):
        for mid in profile.get(key) or []:
            entry = library.get(f"mdl/{mid}")
            if not entry or not appearance.fits(entry, role):
                return f"材质不适合这类表面：{mid}（{role}）"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return None


def scan_tasks(assets):
    layout_root = assets / "Eval_Layout" / "RoboDojo"
    layouts, keep = Counter(), shown(assets)
    for f in layout_root.glob("*/**/*.json"):
        if (m := re.fullmatch(r"(.+)_\d+", f.stem)) and keep(f):
            layouts[m[1], f.relative_to(layout_root).parts[0]] += 1
    found = {}
    for t in task_inventory.build_inventory()["tasks"]:
        step = re.search(r"self\.step_lim\s*=\s*(\d+)", (ROOT / t["module"]).read_text(encoding="utf-8"))
        upstream = t["dimension"] != "custom"
        found[t["name"]] = {
            # what a generated layout of the task varies (task drawer, scripts/datagen/x5_layouts.py)
            "randomization": load_json(rsi_profile.PROFILES_DIR / t["name"] / "randomization.json")
            if upstream
            else None,
            "pools": instance_pools(t["name"]) if upstream else None,
            "dimension": t["dimension"],
            "runnable": t["runnable"],
            "module": t["module"],
            "config": t["config"],
            "step_lim": int(step[1]) if step else None,
            "objects": config_objects(ROOT / t["config"]) if t["config"] and t["dimension"] == "custom" else {},
            "layouts": {cfg: n for (task, cfg), n in sorted(layouts.items()) if task == t["name"]},
            "registered": (TASKS_DIR / t["name"] / "registration.json").is_file(),
            **task_files(t["name"]),
        }
    for path in sorted(TASKS_DIR.glob("*/registration.json")):  # registered on the platform, not implemented yet
        found.setdefault(
            path.parent.name,
            {"dimension": "custom", "runnable": False, "module": None, "config": None, "step_lim": None}
            | {"objects": {}, "layouts": {}, "registered": True}
            | task_files(path.parent.name),
        )
    return found


def task_files(task):
    """What sits next to a task's registration: the instructions and the draft definition the coding agent wrote, and
    the real-robot example videos uploaded with it."""
    d = TASKS_DIR / task
    return {
        "instructions": load_json(d / "instructions.json"),
        "definition_draft": load_json(d / "definition.json"),  # drafted from the videos, confirmed when locking
        "videos": sorted(str(v) for v in (d / "videos").glob("*") if v.suffix.lower() in VIDEO_SUFFIXES),
    }


def scan_objects(assets, tasks, keep):
    """Objects used by `tasks` plus the ids in `keep` (registered by hand)."""
    used = {}
    for name, task in tasks.items():
        for oid, labels in task["objects"].items():
            entry = used.setdefault(oid, {"tasks": [], "labels": []})
            entry["tasks"].append(name)
            entry["labels"] += [label for label in labels if label not in entry["labels"]]
    generators = {p: p.read_text(encoding="utf-8") for p in sorted((ROOT / "scripts" / "objects").glob("make_*.py"))}
    # an object not in the asset library yet (registered, failed validation) has no description.json to carry them
    table = load_json(ROOT / "scripts" / "objects" / "object_names.json") or {}
    found, ok = {}, shown(assets)
    for oid in sorted(set(used) | {k for k in keep if OBJECT_ID.fullmatch(k)}):
        kind, category, index = oid.split("/")
        d = Path(object_dir(oid, assets))
        meta = load_json(d / "metadata.json")
        # on a mirror, only what the asset library published shows: a copy put or edited here is ignored
        unpublished = meta is not None and not ok(d / "metadata.json")
        if unpublished:
            meta = None
        physics = (meta or {}).get("physics", {})
        registration = load_json(OBJECTS_DIR / oid / "spec.json") or {}
        # check_object.py --image-dir result, synced with the renders: a built asset, maybe not installed yet
        check = load_json(OBJECTS_DIR / oid / "preview" / "check.json") or {}
        flexible_check = load_json(OBJECTS_DIR / oid / "preview" / "deformable_check.json") or {}
        object_spec = load_json(OBJECTS_DIR / oid / "spec.json") or {}
        flexible_profile = object_spec.get("deformable")
        description = (load_json(d / "description.json") if ok(d / "description.json") else None) or {}
        names = (description.get("caption") or {}).get("name") or [None]
        # Real2Sim, Blocks, FMB, RoboDojo, or None: not built yet, or not in the asset library yet
        library = d.parent.parent.parent.name if d.exists() and not unpublished else None
        pattern = re.compile(rf"Rigid/{category}\b|\"{category}\"")
        # the benchmark's own objects have no generator here, however loosely a script names their category
        generator = next((p for p, text in generators.items() if pattern.search(text)), None)
        generator = None if library == "RoboDojo" else generator
        found[oid] = {
            "physical_source": registration.get("twin") is True
            or registration.get("asset_origin") == "physical_object",
            "photo_reference": registration.get("photo_reference"),
            "type": kind,
            "category": category,
            "index": index,
            "dir": str(d),
            "library": library,
            **used.get(oid, {"tasks": [], "labels": []}),
            "generator": generator.relative_to(ROOT).as_posix() if generator else None,
            "in_library": meta is not None,
            "unpublished": unpublished,  # on disk here, but not (or not this version) in the asset library
            "name": names[0],
            # instruction names: category + three brief to detailed per language (scripts/objects/object_names.py)
            "names": description.get("names") or table.get(oid) or {},
            "built": meta is not None or bool(check),
            "check": check,
            "deformable_check": flexible_check,
            "deformable_acceptance": deformables.acceptance(
                flexible_profile,
                flexible_check,
                ((meta or {}).get("deformable") or {}).get("mesh_sha256"),
                object_spec.get("mass_g"),
                object_spec.get("dimensions_mm"),
            ),
            "deformable_mesh_sha256": ((meta or {}).get("deformable") or {}).get("mesh_sha256"),
            # set only by the flexible-item generators (FEM, particle cloth, D6 rod); rigid assets leave it out
            "sim_backend": (meta or {}).get("backend") or physics.get("backend"),
            "mass": physics.get("mass", check.get("mass_kg")),
            "size": physics.get("size")
            or ((meta or {}).get("geometry", {}).get("aligned_bbox") or {}).get("extents")
            or check.get("size_m"),
            "static_friction": physics.get("static_friction"),
            "dynamic_friction": physics.get("dynamic_friction"),
            # model size per registered dimension name
            "measurements": (meta or {}).get("measurements_mm") or check.get("measurements_mm") or {},
            # a generalization variant of another object (metadata.json "variant_of"), shown on that object's card
            "variant_of": (meta or {}).get("variant_of") or check.get("variant_of"),
            "photos": images(OBJECTS_DIR / oid / "reference"),
            "renders": images(OBJECTS_DIR / oid / "preview") + [p for p in images(d) if ok(p)],
        }
    return found


def model_signature(auto):
    """Which built model a review verdict is about: a rebuild asks for a new review. Scenes carry the scan's
    model_version; objects the time of their check.json (or the shared library)."""
    if auto.get("model_version"):
        return auto["model_version"]
    return (auto.get("check") or {}).get("checked_at") or ("library" if auto.get("in_library") else "")


def scene_model_version(usd):
    """Content hash of a twin's scene.usda: a stash/pop on the deploy checkout rewrites mtimes, not content."""
    return "sha1:" + hashlib.sha1(usd.read_bytes()).hexdigest()[:16] if usd.is_file() else None


def file_version(path):
    """Size and mtime of an imported scene's entry file (often a large .usdc kept outside the repo)."""
    try:
        st = Path(path).stat()
    except (OSError, TypeError):
        return None
    return f"{st.st_size:x}-{st.st_mtime_ns:x}"


def review_state(doc):
    """rebuild (no model yet, or an admin sent it back) -> review (built, awaiting an admin) -> done (approved)."""
    auto, review = doc.get("auto") or {}, doc.get("review") or {}
    if not auto.get("built"):
        return "rebuild"
    if review.get("model") != model_signature(auto):
        return "review"
    return {"approved": "done", "rejected": "rebuild"}.get(review.get("state"), "review")


def ordered_photos(doc):
    """auto.photos in the order dragged on the page (photo_order: file names); the first is the cover, photos not in
    the list (new uploads) keep their place at the end."""
    rank = {name: i for i, name in enumerate(doc.get("photo_order") or [])}
    photos = (doc.get("auto") or {}).get("photos") or []
    return sorted(photos, key=lambda p: rank.get(Path(p).name, len(rank)))


def variant_base(doc, find):
    """The base object a generalization variant belongs to (`find(id)` looks it up), or None."""
    base_id = (doc.get("auto") or {}).get("variant_of")
    return find(base_id) if base_id and base_id != doc.get("id") else None


def scene_source(doc, find):
    """The scene a variant (e.g. a benchmark tabletop setup) belongs to (`find(id)` looks it up), or None."""
    source_id = (doc.get("auto") or {}).get("source_scene")
    return find(source_id) if source_id and source_id != doc.get("id") else None


def public_scene(doc, source=None):
    """A scene variant is not reviewed on its own: it carries its source scene's review state."""
    return {**doc, "review_state": review_state(source or doc)}


def public_object(doc, base=None):
    """A variant is not reviewed on its own: it carries its base's review state."""
    public = object_registration.public_object(doc)
    public["auto"] = {**public.get("auto", {}), "photos": ordered_photos(doc)}
    return {**public, "review_state": review_state(base or doc)}


def delete_blocker(kind, doc, user):
    """(status, why) when `user` may not delete `doc` of this kind from the platform, else None.
    Registrations of things that already live in code stay out of reach; what has no delete button is admins only."""
    auto = (doc or {}).get("auto") or {}
    if kind == "embodiment" and auto.get("in_code"):
        return 409, "已接入仿真的本体由代码管理（env/robot_manager、env_cfg/robot），请在仓库里改"
    if kind == "task" and auto.get("module"):
        return 409, "任务已在代码里实现，在仓库里删除；平台里只能撤销登记"
    if kind == "evaluation" and not (user["sim_admin"] or (doc or {}).get("submitter") == user["username"]):
        return 403, "只有仿真平台管理员或提交人可以删除评测"
    if kind == "model" and not (user["sim_admin"] or (doc or {}).get("owner") == user["username"]):
        return 403, "只有仿真平台管理员或登记人可以删除模型"
    if kind == "collection" and auto.get("round"):
        return 409, "这一轮是 coding agent 同步来的（round.json），在仓库里删"
    if kind == "collection" and not (user["sim_admin"] or (doc or {}).get("submitter") == user["username"]):
        return 403, "只有仿真平台管理员或提交人可以删除采集轮次"
    if kind == "task" and (doc or {}).get("locked") and not user["sim_admin"]:
        return 403, "任务定义已锁定，只有仿真平台管理员可以删除登记"
    if kind in ("episode", "prototype", "library", "benchmark", "simdataset") and not user["sim_admin"]:
        return 403, "只有仿真平台管理员可以删除这类记录"
    return None


def object_delete_blocker(oid, docs):
    """Why `oid` cannot be deleted from the platform, or "": objects a task, a generator, the asset library or a variant
    depends on live in code and the shared library, so they are removed in the repo."""
    auto = next((d["auto"] for d in docs if d["id"] == oid), None) or {}
    if auto.get("tasks"):
        return f"任务 {'、'.join(auto['tasks'])} 在用这个物体，先在任务配置里换掉"
    variants = [d["id"] for d in docs if d["id"] != oid and (d.get("auto") or {}).get("variant_of") == oid]
    if variants:
        return f"它有泛化变体 {'、'.join(variants)}，先删变体"
    if auto.get("generator") or auto.get("in_library"):
        return "已建模的物体由代码和共享资产库管理（scripts/objects 的生成脚本、Assets/Object），请在仓库里删除"
    return ""


def clutter_categories(assets):
    """{category: instances} of the Clutter library (Object/RoboDojo/Clutter/, indexed by its clutter.yml), the pool a
    task config's Clutter section draws distractors from."""
    root, keep = assets / "Object" / "RoboDojo" / "Clutter", shown(assets)
    counts = Counter(p.parent.parent.name for p in root.glob("*/*/metadata.json") if keep(p))
    return dict(sorted(counts.items()))


def object_indices(assets, store):
    """{"Rigid/cup": [0, 1, ...]}: indices taken per <type>/<category> in any library, real2sim/objects or the store."""
    roots = (*(assets / "Object" / lib for lib in OBJECT_LIBRARIES), OBJECTS_DIR)
    ids = [p.relative_to(root).as_posix() for root in roots for p in root.glob("*/*/*") if p.is_dir()]
    taken = {}
    for oid in ids + [d["id"] for d in store.list("object")]:
        if OBJECT_ID.fullmatch(oid):
            group, index = oid.rsplit("/", 1)
            taken.setdefault(group, set()).add(int(index))
    return {group: sorted(indices) for group, indices in sorted(taken.items())}


def write_spec(doc):
    """A twin's registration as real2sim/objects/<id>/spec.json, next to its photos: the input for modeling it."""
    path = OBJECTS_DIR / doc["id"] / "spec.json"
    if not object_registration.physical_origin(doc):
        # a generator's hand-written spec.json (no "twin": true) is input the scan reads, not ours to remove
        if (load_json(path) or {}).get("twin") is True:
            path.unlink()
        return None
    spec = {
        "id": doc["id"],
        "twin": True,
        "asset_origin": doc.get("asset_origin") or "physical_object",
        "photo_reference": doc.get("photo_reference") or doc.get("auto", {}).get("photo_reference"),
        "name": doc.get("name") or doc["auto"].get("name"),
        "name_en": doc.get("name_en"),
        "tasks": doc["auto"].get("tasks"),  # from the task configs
        "material": doc.get("material"),
        "color": doc.get("color"),
        "mass_g": doc.get("real_mass"),
        "static_friction": doc.get("real_friction"),
        "dimensions_mm": doc.get("dimensions"),  # free text, e.g. "开口直径 82，底部直径 64，高 135"
        "features": doc.get("features"),
        "requirements": doc.get("requirements"),
        "notes": doc.get("notes"),
        "deformable": doc.get("deformable"),
        # randomized per layout, no new asset: "rt_color" (bool), "rt_scale" (+-percent); variant assets to build next
        # to the twin: {"count", "color"/"material"/"size"/"shape": may vary, "requirements"}
        "generalization": {k: v for k, v in (doc.get("gen") or {}).items() if v not in (None, "", False, 0)},
        "updated_by": doc.get("_by"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(doc["_at"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    spec = {**(load_json(path) or {}), **spec}
    for key in ("reference_source", "dimension_policy", "mass_policy", "physics_requirements", "modeling_confirmation"):
        spec[key] = doc.get(key)
    review = object_registration.state(doc)
    prompt_path = path.with_name("modeling_prompt.md")
    if review["confirmed"]:
        prompt_path.write_text(review["prompt"] + "\n", encoding="utf-8")
    else:
        prompt_path.unlink(missing_ok=True)
    text = json.dumps({k: v for k, v in spec.items() if v not in (None, "", [], {})}, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def compact(value):
    """Drop empty fields, recursively; what is left is what was entered."""
    if isinstance(value, list):
        return [compact(v) for v in value]
    if isinstance(value, dict):
        pairs = ((k, compact(v)) for k, v in value.items())
        value = {k: v for k, v in pairs if v is not None and v is not False and v not in ("", [], {})}
    return value


def write_registration(doc):
    """A registered scene as real2sim/scenes/<scene>/registration.json, next to its photos: the input for modeling it.

    Tape measurements use the scene_spec.json format and keys (scripts/scenes/acceptance.py), entered in cm."""
    path = build_asset.SCENES_DIR / doc["id"] / "registration.json"
    if not doc.get("registered"):
        return path.unlink(missing_ok=True)
    r = doc.get("reg") or {}
    day = r.get("measured_on") or time.strftime("%Y-%m-%d", time.localtime(doc["_at"]))
    tape = {
        key: {"value_m": round(float(r[cm]) / 100, 4), "tool": "卷尺", "date": day}
        for key, cm in (
            ("table_top_z", "top_z_cm"),
            ("table_length", "length_cm"),
            ("table_width", "width_cm"),
            ("table_edge_from_robot_root", "edge_cm"),
            ("table_centre_x_from_robot_root", "offset_cm"),
        )
        if isinstance(r.get(cm), int | float)
    }
    reg = {
        "scene": doc["id"],
        "name": r.get("name"),
        "name_en": r.get("name_en"),
        "scene_type": r.get("scene_type"),
        "location": r.get("location"),
        "purpose": r.get("purpose"),  # twin | train | holdout: real-robot twin, training variant, scene-axis L3
        "measurements": tape,
        "table": {
            "thickness_cm": r.get("thickness_cm"),
            "support": r.get("support"),
            "surface": r.get("surface"),
            "edge_shape": r.get("edge_shape"),
        },
        "robot": {"yaw_deg": r.get("robot_yaw_deg"), "lift": r.get("lift"), "camera_frames": r.get("robot_frames")},
        "charuco": r.get("charuco")
        and {
            "square_mm": r.get("square_mm"),
            "board_from_left_cm": r.get("board_left_cm"),
            "board_from_front_cm": r.get("board_front_cm"),
        },
        "surroundings": {
            "floor": r.get("floor"),
            "walls": r.get("walls"),
            "back_clearance_cm": r.get("back_cm"),
            "fixtures": r.get("fixtures"),
        },
        "lighting": {
            "sources": r.get("light_sources"),
            "color_temp_k": r.get("color_temp_k"),
            "lux": r.get("lux"),
            "daylight": r.get("daylight"),
        },
        "tasks": r.get("tasks"),
        "requirements": r.get("requirements"),
        "notes": r.get("notes"),
        "updated_by": doc.get("_by"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(doc["_at"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(compact(reg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_task_registration(doc, names=None):
    """A registered task as real2sim/tasks/<task>/registration.json: the input for implementing it.

    Scenes are listed with the env configs that load them (build_asset.SCENES); not built yet means no config.
    The owner is an account (doc["owner"], picked in the page), written with `names` {username: display name}."""
    path = TASKS_DIR / doc["id"] / "registration.json"
    if not doc.get("registered"):
        return path.unlink(missing_ok=True)
    r = doc.get("reg") or {}
    configs = {}
    for config, (scene, *_) in build_asset.SCENES.items():
        configs.setdefault(scene, []).append(config)
    scenes = {
        use: [{"scene": s, "env_cfg": configs.get(s, [])} for s, u in (r.get("scenes") or {}).items() if u == use]
        for use in ("train", "holdout")
    }
    reg = {
        "task": doc["id"],
        "existing": r.get("existing"),  # registers a generalization plan for a task already in task/RoboDojo
        "implementation": doc.get("implementation"),  # independent-engine implementation, not a native task module
        "name": r.get("name"),
        "name_en": r.get("name_en"),
        "definition": r.get("definition"),  # in Chinese; the coding agent writes the instructions from it
        "instructions": r.get("instructions"),  # {"count": N per language, "languages": ["zh", "en"]}
        "success": r.get("success"),
        "hand": r.get("hand"),
        "horizon_s": r.get("horizon_s"),
        "target_episodes": r.get("target"),
        "owner": doc.get("owner") and {"username": doc["owner"], "name": (names or {}).get(doc["owner"], doc["owner"])},
        "objects": r.get("roles"),  # [{label, candidates, holdout, count}]; holdout = only in object-axis L3 layouts
        "object_hints": r.get("objects"),  # objects the user picked without roles; the coding agent assigns them
        # {count, candidates, holdout, clutter_library, clutter_categories: [] = the whole Clutter library}
        "distractors": r.get("distractors"),
        "scenes": scenes,
        # {axis: {"max": 0-3, "ranges": {"L1": "...", ...}}} for spatial, scene, object, camera, language; training
        # layouts go up to min(max, L2), L3 is held out for evaluation
        "generalization": r.get("generalization"),
        "grades": r.get("grades"),  # {"G0": 25, ...}: eval layouts per grade, Gk = every axis at min(k, its max)
        "diagnostic": r.get("diagnostic"),  # eval layouts per axis and level, the other axes at L0
        "extra_generalization": r.get("extra"),
        "expert": r.get("expert"),
        "requirements": r.get("requirements"),
        "notes": r.get("notes"),
        "locked": doc.get("locked"),  # a confirmed definition; changes only after an admin unlocks it (lock_history)
        "lock_history": doc.get("lock_history"),
        "updated_by": doc.get("_by"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(doc["_at"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(compact(reg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scan_episodes(roots):
    found = {}
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [n for n in dirnames if n not in SKIP_DIRS]
            if "_result.json" not in filenames:
                continue
            run = Path(dirpath)
            result = load_json(run / "_result.json") or {}
            videos = {}
            for name in sorted(filenames):
                if m := VIDEO_RE.fullmatch(name):
                    videos.setdefault(int(m[1]), {})[m[2]] = (str(run / name), m[3])
            # eval_result/<benchmark>/<task>/<policy>/<config>/<seed>_<info>/<run_id>/ (src/eval_client/eval_env.py)
            parts = run.relative_to(root).parts
            task, policy, config, seed_info, run_id = parts[-5:] if len(parts) >= 5 else ("", "", "", "", run.name)
            seed = re.match(r"(\d+)_", seed_info)
            for key, detail in (result.get("details") or {}).items():
                if not str(key).isdigit():
                    continue
                cams = videos.get(int(key), {})
                found[f"{run}#{int(key)}"] = {
                    "run": str(run),
                    "index": int(key),
                    "task": task,
                    "policy": policy,
                    "config": config,
                    "seed": int(seed[1]) if seed else None,
                    "run_id": run_id,
                    # an exported dataset's episodes (scripts/datagen/qc_publish.py): its name and collection round
                    "dataset": result.get("dataset"),
                    "round": result.get("round"),
                    "layout_id": detail.get("layout_id"),
                    "instruction": detail.get("instruction"),  # what the policy was told; older results lack it
                    "success": bool(detail.get("success")),
                    "score": detail.get("score"),
                    "eval_time": result.get("eval_time"),
                    "videos": {cam: path for cam, (path, _) in cams.items()},
                    "video_tags": sorted({tag for _, tag in cams.values()}),
                    "missing_cameras": sorted(EXPECTED_CAMERAS - set(cams)),
                    "mtime": (run / "_result.json").stat().st_mtime,
                }
    return found


def scan_embodiments():
    """Robot bodies: each robot_name with a config in env/robot_manager/robot_config/, plus bodies registered on the
    platform. Per body, the robot setups (env_cfg/robot/*.yml: stand pose, arm / gripper dims) and the env configs
    and scenes that load them."""
    info = load_json(ROOT / "env_cfg" / "robot" / "_robot_info.json") or {}
    env_cfgs = {}
    for path in sorted((ROOT / "env_cfg").glob("*.yml")):
        if m := re.search(r"^\s+robot:\s*(\w+)", path.read_text(encoding="utf-8"), re.M):
            env_cfgs.setdefault(m[1], []).append(path.stem)
    setups = {}
    for path in sorted((ROOT / "env_cfg" / "robot").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        root = re.search(r"default_root_pos:\s*\[([^\]]*)\]", text)
        for name, n in Counter(re.findall(r"robot_name:\s*(\w+)", text)).items():
            setups.setdefault(name, []).append(
                {
                    "robot_cfg": path.stem,
                    "count": n,  # bodies of this kind in the setup, e.g. 2 in dual_x5
                    "env_cfgs": env_cfgs.get(path.stem, []),
                    "scenes": sorted(
                        {build_asset.SCENES[c][0] for c in env_cfgs.get(path.stem, []) if c in build_asset.SCENES}
                    ),
                    "arm_dim": (info.get(path.stem) or {}).get("arm_dim"),
                    "ee_dim": (info.get(path.stem) or {}).get("ee_dim"),
                    "root_pos": [float(v) for v in root[1].split(",")] if root else None,
                }
            )
    configs = ROOT / "env" / "robot_manager" / "robot_config"
    ids = {p.stem for p in configs.glob("*.py") if not p.stem.startswith("_")}
    ids |= {p.parent.name for p in EMBODIMENTS_DIR.glob("*/registration.json")}
    return {
        name: {
            "in_code": (configs / f"{name}.py").is_file(),
            "config": (configs / f"{name}.py").relative_to(ROOT).as_posix()
            if (configs / f"{name}.py").is_file()
            else None,
            "setups": setups.get(name, []),
            "photos": images(EMBODIMENTS_DIR / name / "reference"),
            "renders": images(EMBODIMENTS_DIR / name / "preview"),  # scripts/embodiments/render_embodiments.py
            "registered": (EMBODIMENTS_DIR / name / "registration.json").is_file(),
        }
        for name in sorted(ids)
    }


def write_embodiment_registration(doc, names=None):
    """What is entered for a robot body, as real2sim/embodiments/<id>/registration.json next to its photos."""
    path = EMBODIMENTS_DIR / doc["id"] / "registration.json"
    reg = compact(doc.get("reg") or {})
    if not (doc.get("registered") or reg):
        return path.unlink(missing_ok=True)
    owner = doc.get("owner")
    body = {
        "embodiment": doc["id"],
        **reg,
        "owner": owner and {"username": owner, "name": (names or {}).get(owner, owner)},
        "updated_by": doc.get("_by"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(doc["_at"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(compact(body), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scan_evaluations():
    """Evaluation requests (real2sim/evals/<id>/request.json) and the results the coding agent wrote (result.json)."""
    found = {}
    for path in sorted(EVALS_DIR.glob("*/request.json")):
        result = path.parent / "result.json"
        found[path.parent.name] = {
            "result": load_json(result),
            "result_at": result.stat().st_mtime if result.is_file() else None,
        }
    return found


DRAFT_FIELDS = ("name_en", "definition", "success", "roles", "hand", "horizon_s")


def definition_complete(reg):
    return bool((reg or {}).get("definition") and (reg or {}).get("success"))


def with_draft(reg, draft):
    """The registration with the coding agent's draft definition (definition.json) filling what the user left empty."""
    return {**reg, **{k: draft[k] for k in DRAFT_FIELDS if not reg.get(k) and (draft or {}).get(k)}}


def scan_collections():
    """Collection rounds: requested on the platform (request.json), or recorded by a coding agent that ran the round
    itself, e.g. an RSI round (round.json, same fields); with the result the agent wrote (result.json)."""
    found = {}
    for d in sorted(p for p in COLLECTIONS_DIR.glob("*") if p.is_dir() and ROUND_ID.fullmatch(p.name)):
        files = {name: d / f"{name}.json" for name in ("request", "round", "result")}
        if not any(f.is_file() for f in files.values()):
            continue
        found[d.name] = {
            "round": load_json(files["round"]),
            "result": load_json(files["result"]),
            "result_at": files["result"].stat().st_mtime if files["result"].is_file() else None,
        }
    return found


def write_round_request(doc, names=None):
    """A collection round asked for on the platform as real2sim/collections/<task>-r<n>/request.json."""
    path = COLLECTIONS_DIR / doc["id"] / "request.json"
    if not doc.get("registered"):
        return path.unlink(missing_ok=True)

    def account(username):
        return username and {"username": username, "name": (names or {}).get(username, username)}

    body = {
        "round": doc["id"],
        "status": doc.get("status"),
        **(doc.get("reg") or {}),
        "submitter": account(doc.get("submitter")),
        "assignee": account(doc.get("assignee")),
        "updated_by": doc.get("_by"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(doc["_at"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(compact(body), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_eval_request(doc, names=None):
    """An evaluation request as real2sim/evals/<id>/request.json: the input for deploying and evaluating the model."""
    path = EVALS_DIR / doc["id"] / "request.json"
    if not doc.get("registered"):
        return path.unlink(missing_ok=True)

    def account(username):
        return username and {"username": username, "name": (names or {}).get(username, username)}

    body = {
        "evaluation": doc["id"],
        "status": doc.get("status"),
        **(doc.get("reg") or {}),
        "submitter": account(doc.get("submitter")),
        "assignee": account(doc.get("assignee")),
        "updated_by": doc.get("_by"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(doc["_at"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(compact(body), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scan_prototypes(root=None):
    """Research references and fixtures, kept outside task-selectable objects and robot embodiments."""
    root = Path(root) if root is not None else PROTOTYPES_DIR
    found = {}
    for path in sorted(root.glob("*/platform.json")):
        d = path.parent
        if not re.fullmatch(r"[a-z][a-z0-9_]*", d.name):
            continue
        meta = load_json(path) or {}
        if not meta:
            continue
        evidence = []
        for name in meta.get("evidence", []):
            p = (d / name).resolve()
            if p.is_relative_to(d.resolve()) and p.is_file() and p.suffix in {".json", ".md"}:
                evidence.append(str(p))
        found[d.name] = {
            **{k: meta.get(k) for k in ("name", "kind", "status", "summary", "limits", "sources", "capabilities")},
            "runtime_ready": False,  # research registration never makes an asset task-ready
            "renders": images(d / "preview"),
            "videos": sorted(str(p) for p in (d / "preview").glob("*.mp4")),
            "model": str(d / "preview/model.glb") if (d / "preview/model.glb").is_file() else None,
            "evidence": evidence,
        }
    for name, item in (
        catalog_policy.research_bodies(
            scan_embodiments(), {p.parent.name: load_json(p) or {} for p in EMBODIMENTS_DIR.glob("*/registration.json")}
        )
        if root == PROTOTYPES_DIR
        else {}
    ).items():
        if name in found:
            found[name]["kind"] = "机器人部件与装配研究"
            found[name]["renders"] = found[name]["renders"] + [
                p for p in item["renders"] if p not in found[name]["renders"]
            ]
        else:
            found[name] = item
        for evidence in sorted((EMBODIMENTS_DIR / name / "validation").glob("*.json")):
            if str(evidence) not in found[name]["evidence"]:
                found[name]["evidence"].append(str(evidence))
    return found


def scan(store, assets, eval_roots):
    tasks = scan_tasks(assets)
    custom = {name: t for name, t in tasks.items() if t["dimension"] == "custom"}
    keep = [d["id"] for d in store.list("object") if set(d) - {"id", "auto"}]
    keep += [
        p.relative_to(OBJECTS_DIR).as_posix() for p in OBJECTS_DIR.glob("*/*/*") if p.is_dir()
    ]  # have photos or renders
    found = {
        "scene": scan_scenes() | scan_benchmark_scenes(tasks) | scan_library_scenes(),
        "task": tasks,
        "object": scan_objects(assets, custom, keep),
        "episode": scan_episodes(eval_roots),
        "embodiment": scan_embodiments(),
        "evaluation": scan_evaluations(),
        "collection": scan_collections(),
        "prototype": scan_prototypes(),
    }
    for kind, items in found.items():
        store.sync(kind, items)
    return {
        kind: len(catalog_policy.visible(kind, [{"id": key, "auto": value} for key, value in items.items()]))
        for kind, items in found.items()
    }


def servable(path, roots):
    p = Path(path).resolve()
    return p.suffix.lower() in SERVED_SUFFIXES and p.is_file() and any(p.is_relative_to(r.resolve()) for r in roots)


def thumbnail(path, width):
    """A WebP copy at most `width` px wide, made once per image version with ffmpeg; the original if that fails."""
    st = path.stat()
    key = hashlib.sha1(f"{path}|{st.st_mtime_ns}|{st.st_size}|{width}".encode()).hexdigest()
    out = THUMBS_DIR / f"{key}.webp"
    if out.is_file():
        return out
    if not shutil.which("ffmpeg"):
        return path
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{key}.{threading.get_ident()}.tmp.webp")
    scale = f"scale='min({width},iw)':-2"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", scale, "-frames:v", "1", "-quality", "80", str(tmp)]
    try:
        ok = subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0 and tmp.is_file()
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    if not ok:
        tmp.unlink(missing_ok=True)
        return path
    tmp.replace(out)
    return out


def nvidia_smi(query, what):
    cmd = ["nvidia-smi", f"--query-{query}={what}", "--format=csv,noheader,nounits"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=True).stdout
    return [[cell.strip() for cell in line.split(",")] for line in out.splitlines() if line.strip()]


_gpus = [0.0, None]  # time read, answer
_gpus_lock = threading.Lock()


def gpu_status():
    """Each GPU of this machine now: use, memory, and the processes on it with their working directory (the run)."""

    def number(x):
        try:
            return float(x)
        except ValueError:
            return None

    with _gpus_lock:
        if time.time() - _gpus[0] < GPU_SECONDS:
            return _gpus[1]
        try:
            gpus = nvidia_smi("gpu", "index,uuid,name,utilization.gpu,memory.used,memory.total,temperature.gpu")
            apps = nvidia_smi("compute-apps", "gpu_uuid,pid,used_memory")
        except FileNotFoundError:
            status = {"gpus": [], "error": "这台服务器上没有 nvidia-smi", "at": time.time()}
        except (OSError, subprocess.SubprocessError) as exc:
            status = {"gpus": [], "error": f"nvidia-smi 失败：{exc}", "at": time.time()}
        else:
            procs = {}
            for uuid, pid, mem in apps:
                try:
                    cwd = os.readlink(f"/proc/{pid}/cwd")
                    name = Path(f"/proc/{pid}/comm").read_text().strip()
                except OSError:
                    cwd = name = None
                procs.setdefault(uuid, []).append({"pid": int(pid), "name": name, "cwd": cwd, "mem": number(mem)})
            rows = [
                {
                    "index": int(index),
                    "name": name,
                    "util": number(util),
                    "mem": number(used),
                    "mem_total": number(total),
                    "temp": number(temp),
                    "procs": procs.get(uuid, []),
                }
                for index, uuid, name, util, used, total, temp in gpus
            ]
            status = {"gpus": rows, "error": None, "at": time.time()}
        _gpus[:] = [time.time(), status]
        return status


class Handler(core.AccountRoutes, datasets.DatasetRoutes, BaseHTTPRequestHandler):
    store, scan_args, roots, info = None, (), [], {}
    failures = {}  # username -> recent failed login times
    gateway_secret = None  # bytes: behind gateway.py, which holds the accounts and signs who is asking
    PUBLIC = {"/", "/api/login"}  # the page itself carries no data; it shows the sign-in form until /api/me answers
    GUEST_WRITES = {
        "/api/logout",
        "/api/password",
        "/api/keys",
    }  # all a guest may send besides reads: their own session, password and API keys (which act as a guest too)
    protocol_version = "HTTP/1.1"  # keep-alive: a page of images or a video reuses connections through the tunnel
    timeout = 60  # idle keep-alive connections end after a minute

    def parse_request(self):
        if not super().parse_request():
            return False
        # a rejected request's body is never read, so these replies close the connection
        # some browsers reload "/#scenes" as "/%23scenes": send them back to the page with the tab in the fragment
        if tab := re.fullmatch(r"/#([\w-]*)", unquote(urlparse(self.path).path)):
            self.send_response(302)
            self.send_header("Location", f"/#{tab[1]}")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return False
        url = urlparse(self.path)
        path = url.path
        if self.gateway_secret:
            self.user = core.verify_identity(self.gateway_secret, self.headers, self.command, self.path)
            if not self.user:
                self.send_json({"error": "只接受网关签名的请求"}, 401, close=True)
                return False
            if bool(self.user.get("system")) != (path == "/api/_members"):
                self.send_json({"error": "网关自身只能推送成员名单"}, 403, close=True)
                return False
        else:
            self.authenticate()
        if refusal := self.key_refusal():
            self.send_json({"error": refusal[1]}, refusal[0], close=True)
            return False
        # a simulation-platform guest may still be a dataset admin: the dataset handlers check that right themselves
        dataset = path == "/api/items" and parse_qs(url.query).get("kind") == ["dataset"]
        write = self.command not in ("GET", "HEAD") and path not in self.GUEST_WRITES
        if self.user and self.user.get("guest") and write and not dataset:
            self.send_json({"error": "访客账号只能查看，不能修改"}, 403, close=True)
            return False
        if self.user or path in self.PUBLIC:
            return True
        self.send_json({"error": "请先登录"}, 401, close=True)
        return False

    def routed(self):
        """Answered by the account or dataset routes: here only when no gateway holds the accounts."""
        return (not self.gateway_secret and self.account_route()) or self.dataset_route()

    def save(self, kind, id_, fields, replace=False):
        return self.store.update(
            kind, id_, fields, by=self.user["name"], replace=replace, creator=self.user["username"]
        )

    def key_refuses(self, kind, id_):
        """Reply and return True when an API key may not change this existing record (core.may_change)."""
        if core.may_change(self.user, kind, self.store.get(kind, id_)):
            return False
        self.send_json({"error": "API key 只能修改本账号登记、负责或提交的记录；其他记录要该板块管理员的 key"}, 403)
        return True

    def do_GET(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if self.routed():
            return
        if url.path == "/":
            self.send_file(WEB / "index.html", cache="no-cache")  # revalidated every load, so a deploy shows at once
        elif url.path == "/api/_health":
            self.send_json({"ok": True, "service": "sim"})
        elif url.path == "/api/sim/status":
            self.send_json(gpu_status())
        elif url.path == "/api/info":
            release = library_release(self.scan_args[0])
            mirror = {k: release.get(k) for k in ("release", "at", "synced_at")} if release else None
            self.send_json(
                {
                    **self.info,
                    "asset_release": mirror,
                    "scene_libraries": scene_libraries(),
                    "inventory_scan": self.scan_jobs.status() if hasattr(self, "scan_jobs") else None,
                }
            )
        elif url.path == "/api/materials":
            self.send_json(material_library())
        elif url.path == "/api/clutter":
            self.send_json(clutter_categories(self.scan_args[0]))
        elif url.path == "/api/rsi-options":  # what an upstream task's randomization profile may pick from
            pool = "exam" if query.get("pool") == "exam" else "train"
            self.send_json(rsi_profile.options(self.scan_args[0], pool, keep=shown(self.scan_args[0])))
        elif url.path == "/api/object-indices":
            self.send_json(object_indices(self.scan_args[0], self.store))
        elif url.path == "/api/items" and query.get("kind") in KINDS:
            kind = query["kind"]
            docs = catalog_policy.visible(kind, self.store.list(kind))
            if kind == "object":
                by_id = {d["id"]: d for d in self.store.list(kind)}
                docs = [public_object(d, variant_base(d, by_id.get)) for d in docs]
            if kind == "scene":
                by_id = {d["id"]: d for d in self.store.list(kind)}
                docs = [public_scene(d, scene_source(d, by_id.get)) for d in docs]
            self.send_json(docs)
        elif url.path == "/file" and servable(query.get("path", ""), self.roots):
            path, assets = Path(query["path"]).resolve(), self.scan_args[0]
            if path.is_relative_to(assets.resolve()) and not shown(assets)(path):
                return self.send_error(404)
            width = int(query["w"]) if query.get("w", "").isdigit() else 0
            if width in THUMB_WIDTHS and path.suffix.lower() in IMAGE_SUFFIXES:
                cache = PREVIEW_CACHE if path.suffix == ".glb" or "preview" in path.parts else FILE_CACHE
                self.send_file(thumbnail(path, width), cache=cache)
            else:
                self.send_file(path)
        else:
            self.send_error(404)

    def do_POST(self):
        url = urlparse(self.path)
        if self.routed():
            return
        if url.path == "/api/scan":
            if hasattr(self, "scan_jobs"):
                self.scan_jobs.start()
                return self.send_json(self.scan_jobs.status(), 202)
            return self.send_json(scan(self.store, *self.scan_args))
        if url.path in ("/api/benchmark-fork", "/api/simdataset-fork"):
            kind, what = ("benchmark", "基准") if url.path == "/api/benchmark-fork" else ("simdataset", "数据集")
            if not self.user["sim_admin"]:
                return self.send_json({"error": f"只有仿真平台管理员可以新建{what}版本"}, 403)
            doc = benchmarks.fork(self.store, (self.body() or {}).get("id", ""), self.user["name"], kind)
            return self.send_json(doc) if doc else self.send_json({"error": f"没有这个{what}版本"}, 404)
        if url.path == "/api/model-version":
            body = self.body()
            return self.add_model_version(body) if isinstance(body, dict) else self.send_error(400)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        owner_kind = {"/api/mesh": "scene", "/api/task-video": "task"}.get(url.path) or query.get("kind", "object")
        if self.key_refuses(owner_kind, query.get("id", "")):
            return
        if url.path == "/api/mesh":
            return self.upload_mesh(query.get("id", ""), Path(query.get("name", "")).name)
        if url.path == "/api/task-video":
            return self.upload_task_video(query.get("id", ""), Path(query.get("name", "")).name)
        if url.path != "/api/photo":
            return self.send_error(404)
        oid, name = query.get("id", ""), Path(query.get("name", "")).name
        size, suffix = int(self.headers.get("Content-Length", 0)), Path(name).suffix.lower()
        owner = {"scene": (SCENE_ID, build_asset.SCENES_DIR), "embodiment": (EMBODIMENT_ID, EMBODIMENTS_DIR)}
        pattern, root = owner.get(query.get("kind"), (OBJECT_ID, OBJECTS_DIR))
        if not pattern.fullmatch(oid):
            return self.send_error(400)
        if suffix not in IMAGE_SUFFIXES or not 0 < size <= MAX_UPLOAD:
            return self.send_error(400)
        folder = root / oid / "reference"
        folder.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^\w.-]", "_", Path(name).stem)[:60] or "photo"
        path, n = folder / f"{stem}{suffix}", 1
        while path.exists():
            path, n = folder / f"{stem}-{n}{suffix}", n + 1
        path.write_bytes(self.rfile.read(size))
        if query.get("kind", "object") == "object":
            with self.store.lock, self.store.db:
                doc = self.store._get("object", oid)
                if doc:
                    doc.setdefault("auto", {})["photos"] = images(folder)
                    self.store._put("object", doc)
                    write_spec(doc)
        self.send_json({"path": str(path)})

    def add_model_version(self, body):
        """Append a version to a model (models.py): its admins or whoever registered it. With `imported_from`, the
        version of an evaluation from before model registration (admins only)."""
        id_, source, fields = body.pop("id", ""), body.pop("imported_from", None), body
        current = self.store.get("model", id_) if isinstance(id_, str) else None
        if not current:
            return self.send_json({"error": f"没有模型 {id_}"}, 404)
        if self.key_refuses("model", id_):
            return
        if not (self.user["sim_admin"] or current.get("owner") == self.user["username"]):
            return self.send_json({"error": "只有仿真平台管理员或模型登记人可以发新版本"}, 403)
        evaluation = None
        if source is not None:
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以从已有评测导入版本"}, 403)
            evaluation = self.store.get("evaluation", source) if isinstance(source, str) else None
            if not evaluation:
                return self.send_json({"error": f"没有评测 {source}"}, 404)
            if done := models.imported(self.store, source):
                return self.send_json({"error": f"评测 {source} 已导入为 {done[0]} 的 v{done[1]}"}, 409)
        datasets = {d["id"] for d in self.store.list("simdataset") if d.get("status") != "deprecated"}
        if error := models.version_error(fields, current.get("versions") or [], evaluation, datasets):
            return self.send_json({"error": error}, 400)
        return self.send_json(models.add_version(self.store, id_, fields, self.user["name"], source))

    def patch_model_version(self, body):
        """Change one model version's metadata (models.py); admins or whoever registered the model."""
        if not isinstance(body, dict):
            return self.send_error(400)
        id_, seq, fields = body.get("id"), body.get("version"), {k: body[k] for k in body if k not in ("id", "version")}
        if not isinstance(id_, str) or not isinstance(seq, int):
            return self.send_error(400)
        current = self.store.get("model", id_)
        if not current:
            return self.send_json({"error": f"没有模型 {id_}"}, 404)
        if self.key_refuses("model", id_):
            return
        if not (self.user["sim_admin"] or current.get("owner") == self.user["username"]):
            return self.send_json({"error": "只有仿真平台管理员或模型登记人可以改版本"}, 403)
        prior = models.version(current, seq)
        if not prior:
            return self.send_json({"error": f"没有版本 {seq}"}, 404)
        if set(fields) - models.VERSION_FIELDS:
            return self.send_json({"error": f"版本只能改 {'、'.join(sorted(models.VERSION_FIELDS))}"}, 400)
        merged = {k: (prior.get(k) or "") if isinstance(prior.get(k), str) else "" for k in models.VERSION_FIELDS}
        for k, v in fields.items():
            if isinstance(v, str):
                merged[k] = v.strip()
        if "train_dataset" in fields and merged.get("train_dataset"):
            merged["train_external"] = ""
        elif "train_external" in fields and merged.get("train_external"):
            merged["train_dataset"] = ""
        datasets = {d["id"] for d in self.store.list("simdataset") if d.get("status") != "deprecated"}
        if error := models.version_error(
            merged, current.get("versions") or [], seq=seq, prior=prior, datasets=datasets
        ):
            return self.send_json({"error": error}, 400)
        doc = models.update_version(self.store, id_, seq, fields, self.user["name"])
        return self.send_json(doc) if doc else self.send_json({"error": f"没有版本 {seq}"}, 404)

    def upload_mesh(self, sid, name):
        """A scene's scan or CAD into real2sim/scenes/<id>/mesh/, streamed: these run to gigabytes."""
        size, suffix = int(self.headers.get("Content-Length", 0)), Path(name).suffix.lower()
        if not SCENE_ID.fullmatch(sid) or not (build_asset.SCENES_DIR / sid).is_dir():
            return self.send_json({"error": f"没有场景 {sid}"}, 400)
        if suffix not in MESH_SUFFIXES:
            allowed = "、".join(sorted(MESH_SUFFIXES))
            return self.send_json({"error": f"不支持 {suffix or '无扩展名'}，可用 {allowed}"}, 400)
        if not 0 < size <= MAX_MESH:
            return self.send_json({"error": f"网格文件要在 {MAX_MESH >> 30} GB 以内"}, 400)
        self.stream_upload(build_asset.SCENES_DIR / sid / "mesh", name, size, "mesh")

    def upload_task_video(self, task, name):
        """A real-robot example video of a registered task into real2sim/tasks/<task>/videos/, streamed."""
        size, suffix = int(self.headers.get("Content-Length", 0)), Path(name).suffix.lower()
        if not TASK_ID.fullmatch(task) or not (self.store.get("task", task) or {}).get("registered"):
            return self.send_json({"error": f"没有登记的任务 {task}"}, 400)
        if suffix not in VIDEO_SUFFIXES:
            return self.send_json(
                {"error": f"不支持 {suffix or '无扩展名'}，可用 {'、'.join(sorted(VIDEO_SUFFIXES))}"}, 400
            )
        if not 0 < size <= MAX_VIDEO:
            return self.send_json({"error": f"视频要在 {MAX_VIDEO >> 30} GB 以内"}, 400)
        self.stream_upload(TASKS_DIR / task / "videos", name, size, "video")

    def stream_upload(self, folder, name, size, default):
        """Write the request body to `folder`/<name> in chunks, renaming on a clash; replies with the path."""
        suffix = Path(name).suffix.lower()
        folder.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^\w.-]", "_", Path(name).stem)[:80] or default
        path, n = folder / f"{stem}{suffix}", 1
        while path.exists():
            path, n = folder / f"{stem}-{n}{suffix}", n + 1
        tmp = path.with_name(f".{path.name}.part")
        try:
            with tmp.open("wb") as out:
                left = size
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise ConnectionError("upload ended early")
                    out.write(chunk)
                    left -= len(chunk)
            tmp.rename(path)
        finally:
            tmp.unlink(missing_ok=True)
        self.send_json({"path": str(path), "size": size})

    def verdict(self, current, fields, follows=None):
        """Turn review_action/review_note in `fields` into a stored review entry (admins only). Replies and returns
        True on a refusal; `follows` is the refusal text when the record follows another one's review."""
        action, note = fields.pop("review_action", None), str(fields.pop("review_note", "") or "").strip()
        if not action:
            return False
        refusal = None
        if not self.user["sim_admin"]:
            refusal = ("只有仿真平台管理员可以审核", 403)
        elif action not in ("approve", "reject", "reopen"):
            refusal = ("审核结论只能是通过、退回或撤回", 400)
        elif follows:
            refusal = (follows, 409)
        elif action == "reopen" and review_state(current) == "review":
            refusal = ("已经是待审核", 409)
        elif action == "reject" and not note:
            refusal = ("退回重建要写明原因", 400)
        elif action != "reject" and not current["auto"].get("built"):
            refusal = ("还没有建好的模型，不能审核", 409)
        if refusal:
            self.send_json({"error": refusal[0]}, refusal[1])
            return True
        entry = {
            "state": {"approve": "approved", "reject": "rejected", "reopen": "reopened"}[action],
            "by": self.user["name"],
            "at": time.time(),
            "note": note,
            "model": model_signature(current["auto"]),
        }
        history = (current.get("review") or {}).get("history", []) + [entry]
        fields["review"] = {**entry, "history": history[-20:]}
        return False

    def task_lock(self, id_, current, fields):
        """Confirm (lock) or reopen (unlock) a registered task definition; every action goes to lock_history."""
        action, note = fields.get("lock_action"), str(fields.get("lock_note") or "").strip()[:500]
        if set(fields) - {"lock_action", "lock_note"} or action not in ("lock", "unlock"):
            return self.send_json({"error": "锁定请求只能带 lock_action（lock / unlock）和 lock_note"}, 400)
        if not current.get("registered"):
            return self.send_json({"error": "只有平台登记的任务定义可以锁定；代码里的任务改代码"}, 409)
        if action == "unlock" and not self.user["sim_admin"]:
            return self.send_json({"error": "只有仿真平台管理员可以解锁任务定义"}, 403)
        if action == "unlock" and not note:
            return self.send_json({"error": "解锁要写明为什么改定义"}, 400)
        if action == "lock" and not (self.user["sim_admin"] or current.get("owner") == self.user["username"]):
            return self.send_json({"error": "只有仿真平台管理员或任务负责人可以确认定义"}, 403)
        update = {"locked": action == "lock"}
        if action == "lock":
            reg = with_draft(current.get("reg") or {}, (current.get("auto") or {}).get("definition_draft"))
            if not definition_complete(reg):
                return self.send_json(
                    {"error": "还没有任务定义和成功判据：等 coding agent 看视频写出 definition.json"}, 409
                )
            update["reg"] = reg
        entry = {"action": action, "by": self.user["name"], "at": time.time(), "note": note}
        update["lock_history"] = [*(current.get("lock_history") or []), entry][-50:]
        doc = self.save("task", id_, update)
        write_task_registration(doc, self.store.names())
        return self.send_json(doc)

    def do_PATCH(self):
        if self.routed():
            return
        url = urlparse(self.path)
        if url.path == "/api/model-version":
            body = self.body()
            return self.patch_model_version(body) if isinstance(body, dict) else self.send_error(400)
        return self.send_error(404)

    def do_PUT(self):
        if self.gateway_secret and urlparse(self.path).path == "/api/_members":  # verified in parse_request
            members = self.body()
            if members is None or not isinstance(members.get("members"), list):
                return self.send_error(400)
            self.store.set_members(members["members"])
            return self.send_json({"ok": True})
        if self.routed():
            return
        kind, id_ = self.target()
        fields = self.body()
        if not kind or fields is None or (kind == "object" and not OBJECT_ID.fullmatch(id_)):
            return self.send_error(400)
        if self.key_refuses(kind, id_):
            return
        if kind == "benchmark":
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以修改测试基准"}, 403)
            current = self.store.get(kind, id_)
            if not current:  # a new benchmark: its first version, as a draft
                m = benchmarks.BENCH_ID.fullmatch(id_)
                if not m or m[2] != "1":
                    return self.send_json({"error": "新基准的编号是 <标识>@v1：小写字母开头，字母、数字、下划线"}, 400)
                if any(benchmarks.BENCH_ID.fullmatch(d["id"])[1] == m[1] for d in self.store.list(kind)):
                    return self.send_json({"error": f"已有基准 {m[1]}，要改就新建版本"}, 409)
                if "generalization" not in fields:
                    return self.send_json({"error": "新基准要写泛化：五个维度的档位和泛化说明"}, 400)
                current = {"id": id_, "version": 1, "status": "draft", "twin": {}}
            changed = [k for k in ("jobs", "subsets") if k in fields and fields[k] != current.get(k)]
            if changed and current.get("status") != "draft":
                error = "已启用或弃用的版本不能改任务条目和子集（保证成绩可比），请新建版本"
                return self.send_json({"error": error}, 409)
            gen = current.get("generalization")
            if "generalization" in fields and gen and fields["generalization"] != gen and current["status"] != "draft":
                # a version from before benchmarks carried one may get it once
                return self.send_json({"error": "已启用或弃用的版本不能改泛化，请新建版本"}, 409)
            fields = {k: v for k, v in fields.items() if k not in ("version", "forked_from")}
            if error := benchmarks.error({**current, **fields}, {d["id"] for d in self.store.list("task")}):
                return self.send_json({"error": error}, 400)
            fields = {
                **{k: v for k, v in current.items() if k not in ("id", "auto", "_by", "_at", "_creator")},
                **fields,
            }
            return self.send_json(self.save(kind, id_, fields))
        if kind == "simdataset":
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以修改数据集"}, 403)
            current = self.store.get(kind, id_)
            if not current:  # a new dataset: its first version, as a draft
                m = sim_datasets.DATASET_ID.fullmatch(id_)
                if not m or m[2] != "1":
                    return self.send_json(
                        {"error": "新数据集的编号是 <标识>@v1：小写字母开头，字母、数字、下划线"}, 400
                    )
                if any(
                    (x := sim_datasets.DATASET_ID.fullmatch(d["id"])) and x[1] == m[1] for d in self.store.list(kind)
                ):
                    return self.send_json({"error": f"已有数据集 {m[1]}，要改就新建版本"}, 409)
                current = {"id": id_, "version": 1, "status": "draft"}
            if "parts" in fields and fields["parts"] != current.get("parts") and current.get("status") != "draft":
                return self.send_json({"error": "已发布或弃用的版本不能改组成，请新建版本"}, 409)
            fields = {k: v for k, v in fields.items() if k not in ("version", "forked_from")}
            names = {p["name"] for p in self.info.get("datagen_parts", [])}
            if error := sim_datasets.error({**current, **fields}, names):
                return self.send_json({"error": error}, 400)
            fields = {
                **{k: v for k, v in current.items() if k not in ("id", "auto", "_by", "_at", "_creator")},
                **fields,
            }
            return self.send_json(self.save(kind, id_, fields))
        if kind == "model":
            if not models.MODEL_ID.fullmatch(id_):
                return self.send_json({"error": "模型 ID：小写字母开头，字母、数字、- 或 _，最多 48 个字符"}, 400)
            if set(fields) - models.MODEL_FIELDS - {"owner"}:
                return self.send_json(
                    {"error": "这里只改显示名称和模型介绍；版本在详情里点「编辑」改，或用「发新版本」追加"},
                    400,
                )
            if "owner" in fields and not (self.user["sim_admin"] and fields["owner"] in self.store.names()):
                return self.send_json({"error": "登记人只能由仿真平台管理员改成已有账号"}, 403)
            current = self.store.get(kind, id_)
            if current and not (self.user["sim_admin"] or current.get("owner") == self.user["username"]):
                return self.send_json({"error": "只有仿真平台管理员或模型登记人可以修改"}, 403)
            if error := models.model_error({**(current or {}), **fields}):
                return self.send_json({"error": error}, 400)
            if not current:
                fields = {"owner": self.user["username"], **fields, "versions": []}
            return self.send_json(self.save(kind, id_, fields))
        if kind == "scene" and fields.get("registered") and not SCENE_ID.fullmatch(id_):
            return self.send_error(400)
        if kind == "scene" and set(fields) == {"name"}:  # display name only: stored here, no repo files rewritten
            if not isinstance(fields["name"], str) or len(fields["name"].strip()) > 60:
                return self.send_json({"error": "名称最多 60 个字"}, 400)
            return self.send_json(self.save(kind, id_, {"name": fields["name"].strip()}))
        if kind == "object" and "hidden" in fields:  # off the platform's lists only: assets and repo files untouched
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以隐藏物体"}, 403)
            if set(fields) != {"hidden"} or not isinstance(fields["hidden"], bool):
                return self.send_json({"error": "隐藏请求只能带 hidden（true 或 false）"}, 400)
            if not self.store.get(kind, id_):
                return self.send_json({"error": f"没有物体 {id_}"}, 404)
            doc = self.save(kind, id_, fields)
            return self.send_json(public_object(doc, variant_base(doc, lambda i: self.store.get("object", i))))
        if kind == "object" and "deformable" in fields:
            if error := deformables.validate(fields["deformable"]):
                return self.send_json({"error": error}, 400)
        if kind == "scene" and "appearance" in fields:
            if not SCENE_ID.fullmatch(id_) or not isinstance(fields["appearance"], dict):
                return self.send_error(400)
            if error := write_appearance(id_, fields.pop("appearance")):
                return self.send_json({"error": error}, 400)
            self.save(kind, id_, fields)  # stamps who changed it
            looks = load_json(build_asset.SCENES_DIR / id_ / "appearance.json")
            return self.send_json(self.store.set_auto(kind, id_, "appearance", looks))
        if kind == "task":
            current = self.store.get(kind, id_) or {}
            if "lock_action" in fields:
                return self.task_lock(id_, current, fields)
            fields = {k: v for k, v in fields.items() if k not in ("locked", "lock_history")}  # task_lock() only
            changed = "reg" in fields and fields["reg"] != current.get("reg")
            unregister = fields.get("registered") is False and self.user["sim_admin"]
            if current.get("locked") and changed and not unregister:
                return self.send_json({"error": "任务定义已锁定；要改先由仿真平台管理员解锁并写明原因"}, 409)
            if fields.get("registered") and not current.get("registered") and definition_complete(fields.get("reg")):
                fields["locked"] = (
                    True  # entered in full: confirmed as entered; else locked once the draft is confirmed
                )
                fields["lock_history"] = [
                    {"action": "lock", "by": self.user["name"], "at": time.time(), "note": "登记"}
                ]
            elif changed and current.get("registered") and not unregister:
                edit = {"action": "edit", "by": self.user["name"], "at": time.time(), "note": ""}
                fields["lock_history"] = [*(current.get("lock_history") or []), edit][-50:]
        if kind == "collection":
            m = ROUND_ID.fullmatch(id_)
            if not m:
                return self.send_error(400)
            fields = {k: v for k, v in fields.items() if k != "submitter"}  # set by the server only
            if fields.get("registered") and not self.store.get(kind, id_):
                task = self.store.get("task", m[1])
                if not task or not (task.get("locked") or task.get("auto", {}).get("module")):
                    return self.send_json({"error": f"任务 {m[1]} 还没有确认锁定的定义；先登记并确认"}, 400)
                fields = {**fields, "submitter": self.user["username"], "status": fields.get("status") or "submitted"}
            if version := (fields.get("reg") or {}).get("expert"):
                known = [e["version"] for e in self.info.get("experts", {}).get(m[1], [])]
                if version not in known:
                    error = f"任务 {m[1]} 没有专家版本 {version}（已登记：{'、'.join(known) or '无'}）"
                    return self.send_json({"error": error}, 400)
        if (kind == "task" and not TASK_ID.fullmatch(id_)) or (
            kind == "embodiment" and not EMBODIMENT_ID.fullmatch(id_)
        ):
            return self.send_error(400)
        if kind == "task" and "randomization" in fields:
            task = next((d for d in self.store.list(kind) if d["id"] == id_), None)
            if not task or task.get("auto", {}).get("dimension") in (None, "custom"):
                return self.send_json({"error": "随机方案只给 RoboDojo 上游任务用"}, 400)
            if error := write_randomization(id_, fields.pop("randomization"), self.scan_args[0]):
                return self.send_json({"error": error}, 400)
            self.save(kind, id_, fields)
            profile = load_json(rsi_profile.PROFILES_DIR / id_ / "randomization.json")
            return self.send_json(self.store.set_auto(kind, id_, "randomization", profile))
        if kind == "library":
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以管理资产库"}, 403)
            if not LIBRARY_ID.fullmatch(id_) or id_ in BUILTIN_LIBRARIES or not str(fields.get("name", "")).strip():
                return self.send_json({"error": "编号用小写字母、数字、- 或 _，不能和内置库重名；名称必填"}, 400)
        if kind == "evaluation":
            if not EVAL_ID.fullmatch(id_):
                return self.send_error(400)
            fields = {k: v for k, v in fields.items() if k != "submitter"}  # set by the server only
            reg, new = fields.get("reg") or {}, fields.get("registered") and not self.store.get(kind, id_)
            if new and not reg.get("benchmark"):
                return self.send_json({"error": "评测只能选一个测试基准，不能单独选任务"}, 400)
            if bench_id := reg.get("benchmark"):  # the request carries that version's jobs and generalization
                bench = self.store.get("benchmark", bench_id)
                # an evaluation filed before its benchmark was deprecated may still be edited
                filed = self.store.get(kind, id_) is not None
                if not bench or bench.get("status") != "active" and not (filed and bench.get("status") == "deprecated"):
                    return self.send_json({"error": f"测试基准 {bench_id} 不存在或未启用"}, 400)
                reg = {**reg, "benchmark_jobs": bench["jobs"]}
                if bench.get("generalization"):
                    reg["benchmark_generalization"] = bench["generalization"]
                if bench.get("subsets"):
                    reg["benchmark_subsets"] = bench["subsets"]
                reg["repeats"] = bench["repeats"] if isinstance(bench.get("repeats"), int) else 3
                reg["expert"] = bench["expert"] if isinstance(bench.get("expert"), bool) else True
            external = reg.get("train_external")  # data the platform has no dataset of: where it is, what format
            if external is not None and (not isinstance(external, str) or not external.strip()):
                return self.send_json({"error": "平台外的数据要写明在哪、什么格式"}, 400)
            if external and reg.get("train_dataset"):
                return self.send_json({"error": "训练数据选数据集或写平台外的数据，二选一"}, 400)
            if new and reg.get("framework") != "scripted_demo" and not (reg.get("train_dataset") or external):
                return self.send_json({"error": "训练数据从「数据集」里选一个，或写明平台外的数据"}, 400)
            before = (self.store.get(kind, id_) or {}).get("reg") or {}
            if (ds_id := reg.get("train_dataset")) and ds_id == before.get("train_dataset"):
                reg = {**reg, **{k: before[k] for k in ("train_dataset_parts", "train_data") if k in before}}
            elif ds_id:  # and the parts of that dataset as they are now, so the request stays what was trained on
                ds = self.store.get("simdataset", ds_id)
                if not ds:
                    return self.send_json({"error": f"没有数据集 {ds_id}"}, 400)
                known = {p["name"]: p for p in self.info.get("datagen_parts", [])}
                keep = ("name", "task", "env_cfg", "episodes", "location")
                reg["train_dataset_parts"] = [
                    {k: v for k, v in known.get(n, {"name": n}).items() if k in keep and v is not None}
                    for n in ds.get("parts") or []
                ]
                reg["train_data"] = f"{ds.get('name') or ds_id}（{ds_id}）"
            if reg:
                fields["reg"] = reg
            if reg.get("model") or (new and reg.get("framework") != "scripted_demo"):
                # the request carries a copy of that model version, so it stays what was evaluated
                model = self.store.get("model", reg.get("model") or "")
                ver = models.version(model, reg.get("model_version"))
                if not ver:
                    return self.send_json({"error": "先在「模型管理」登记模型，再选它的一个版本提交评测"}, 400)
                if ver.get("imported_from") not in (None, id_):
                    return self.send_json({"error": f"这个版本从评测 {ver['imported_from']} 导入，只对应那一条"}, 409)
                if ver.get("imported_from") == id_:  # filed under the version imported from it: request unchanged
                    old = (self.store.get(kind, id_) or {}).get("reg") or {}
                    fields["reg"] = {**old, "model": model["id"], "model_version": ver["version"]}
                else:
                    fields["reg"] = {
                        **reg,
                        "model_name": model["name"],
                        "framework": model.get("framework", ""),
                        "version": ver.get("name") or f"v{ver['version']}",
                        "changes": ver.get("changes", ""),
                        "code": ver["code"],
                        "checkpoint": ver["weights"],
                        "train_data": reg.get("train_data") or ver.get("train_data", ""),
                    }
            if fields.get("registered") and not any(d["id"] == id_ for d in self.store.list(kind)):
                # a new request: stamped with who submitted it, starting as submitted
                fields = {**fields, "submitter": self.user["username"], "status": fields.get("status") or "submitted"}
        if kind == "object":
            confirming = fields.pop("confirm_modeling", False)
            fields.pop("modeling_confirmation", None)
            fields.pop("modeling", None)
            fields.pop("review", None)  # written below, by admins only
            order = fields.get("photo_order")
            if order is not None and not (isinstance(order, list) and all(isinstance(n, str) for n in order)):
                return self.send_json({"error": "照片顺序要是文件名列表"}, 400)

            current = self.store.get(kind, id_) or {"id": id_, "auto": {}}
            library = fields.get("library")
            if library and library not in BUILTIN_LIBRARIES and not self.store.get("library", library):
                return self.send_json({"error": f"没有资产库 {library}"}, 400)
            base = variant_base(current, lambda i: self.store.get("object", i))
            if self.verdict(current, fields, base and f"变体跟随本体 {base['id']} 审核，请审核本体"):
                return
            if confirming:
                try:
                    fields["modeling_confirmation"] = object_registration.confirm(
                        {**current, **fields}, self.user["name"]
                    )
                except ValueError as exc:
                    return self.send_json({"error": str(exc)}, 400)
        if kind == "scene":
            fields.pop("review", None)  # written by verdict(), by admins only
        if kind == "scene" and "review_action" in fields:  # a verdict lives in the store only: no repo file rewritten
            if set(fields) - {"review_action", "review_note"}:
                return self.send_json({"error": "审核请求只能带审核结论和意见"}, 400)
            current = self.store.get(kind, id_) or {"id": id_, "auto": {}}
            source = scene_source(current, lambda i: self.store.get("scene", i))
            if self.verdict(current, fields, source and f"工况变体跟随场景 {source['id']} 审核，请审核源场景"):
                return
            doc = self.save(kind, id_, fields)
            return self.send_json(public_scene(doc, scene_source(doc, lambda i: self.store.get("scene", i))))
        doc = self.save(kind, id_, fields)
        if kind == "object":
            write_spec(doc)
            if {"deformable", "real_mass", "dimensions"} & fields.keys():
                doc = self.store.set_auto(kind, id_, "deformable_acceptance", None)
        elif kind == "scene" and SCENE_ID.fullmatch(id_):
            write_registration(doc)
        elif kind == "task":
            write_task_registration(doc, self.store.names())
        elif kind == "embodiment":
            write_embodiment_registration(doc, self.store.names())
        elif kind == "evaluation":
            write_eval_request(doc, self.store.names())
        elif kind == "collection":
            write_round_request(doc, self.store.names())
        if kind == "object":
            doc = public_object(doc, variant_base(doc, lambda i: self.store.get("object", i)))
        if kind == "scene":
            doc = public_scene(doc, scene_source(doc, lambda i: self.store.get("scene", i)))
        self.send_json(doc)

    def do_DELETE(self):
        url = urlparse(self.path)
        if self.routed():
            return
        if url.path == "/api/photo":
            path = Path(parse_qs(url.query).get("path", [""])[0]).resolve()
            photo = (
                (path.parent.name == "reference" and path.suffix.lower() in IMAGE_SUFFIXES)
                or (
                    path.parent.name == "mesh"
                    and path.suffix.lower() in MESH_SUFFIXES
                    and path.is_relative_to(build_asset.SCENES_DIR.resolve())
                )
                or (
                    path.parent.name == "videos"
                    and path.suffix.lower() in VIDEO_SUFFIXES
                    and path.is_relative_to(TASKS_DIR.resolve())
                )
            )
            owners = (
                OBJECTS_DIR.resolve(),
                build_asset.SCENES_DIR.resolve(),
                EMBODIMENTS_DIR.resolve(),
                TASKS_DIR.resolve(),
            )
            if not (photo and path.is_file() and any(path.is_relative_to(d) for d in owners)):
                return self.send_error(400)
            path.unlink()
            return self.send_json({"ok": True})
        kind, id_ = self.target()
        if not kind:
            return self.send_error(400)
        if kind == "scene":  # admins only; removes the whole scene directory: registration and photos
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以删除场景"}, 403)
            if (SCENE_CFG_DIR / f"{id_.removeprefix('robodojo_')}.yml").is_file() and id_.startswith("robodojo_"):
                return self.send_json({"error": "RoboDojo 自带场景在 env_cfg/scene/ 里，请在仓库里改"}, 409)
            if (SCENE_LIBS_DIR / id_.split("/")[0] / "library.json").is_file() and "/" in id_:
                return self.send_json({"error": "开源场景库的场景由 real2sim/scene_libraries/ 管理，请在仓库里改"}, 409)
            folder = build_asset.SCENES_DIR / id_
            if SCENE_ID.fullmatch(id_) and folder.is_dir():
                in_code = id_ in {scene for scene, *_ in build_asset.SCENES.values()}
                if in_code or (folder / "usd").exists() or any(folder.glob("*.usd")):
                    error = "已建模的场景由代码管理（USD、build_asset.py 的 SCENES、env 配置），请在仓库里删除"
                    return self.send_json({"error": error}, 409)
                shutil.rmtree(folder)
        if kind == "object" and OBJECT_ID.fullmatch(id_):
            if not self.user["sim_admin"]:
                return self.send_json({"error": "只有仿真平台管理员可以删除物体"}, 403)
            error = object_delete_blocker(id_, self.store.list("object"))
            if error:
                return self.send_json({"error": error}, 409)
        blocked = delete_blocker(kind, self.store.get(kind, id_), self.user)
        if blocked:
            return self.send_json({"error": blocked[1]}, blocked[0])
        if kind == "model" and any((d.get("reg") or {}).get("model") == id_ for d in self.store.list("evaluation")):
            return self.send_json({"error": "已有评测用了这个模型，先删那些评测"}, 409)
        if kind == "library" and any(d.get("library") == id_ for d in self.store.list("object")):
            return self.send_json({"error": "库里还有物体，先把它们移到别的库"}, 409)

        self.store.delete(kind, id_)
        if kind == "object" and OBJECT_ID.fullmatch(id_):
            # spec, photos, renders: left behind they re-list the object
            shutil.rmtree(OBJECTS_DIR / id_, ignore_errors=True)
        elif kind == "task" and TASK_ID.fullmatch(id_):
            (TASKS_DIR / id_ / "registration.json").unlink(missing_ok=True)
        elif kind == "embodiment" and EMBODIMENT_ID.fullmatch(id_):
            (EMBODIMENTS_DIR / id_ / "registration.json").unlink(missing_ok=True)
        elif kind == "evaluation" and EVAL_ID.fullmatch(id_):
            (EVALS_DIR / id_ / "request.json").unlink(missing_ok=True)
        elif kind == "collection" and ROUND_ID.fullmatch(id_):
            (COLLECTIONS_DIR / id_ / "request.json").unlink(missing_ok=True)
        self.send_json({"ok": True})

    def target(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/api/items" and query.get("kind") in KINDS and query.get("id"):
            return query["kind"], query["id"]
        return None, None

    def send_file(self, path, cache=FILE_CACHE):
        """Serve a file with HTTP Range support, which <video> needs for seeking, and an ETag to revalidate caches."""
        if cache is FILE_CACHE and (path.suffix == ".glb" or "preview" in path.parts):
            cache = PREVIEW_CACHE
        st = path.stat()
        size, etag = st.st_size, f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        if self.not_modified(etag, cache):
            return
        kind = "text/plain; charset=utf-8" if path.suffix == ".md" else mimetypes.guess_type(path.name)[0]
        if path.suffix in GZIP_SUFFIXES and not self.headers.get("Range") and self.accepts_gzip():
            if _gzipped.get(path, ("",))[0] != etag:
                _gzipped[path] = (etag, gzip.compress(path.read_bytes(), 6))
            body = _gzipped[path][1]
            self.send_response(200)
            self.send_header("Content-Type", kind or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("ETag", etag)
            self.send_header("Last-Modified", self.date_time_string(st.st_mtime))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(body)
            return
        start, end = 0, size - 1
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m[1] or m[2]):
            start, end = (int(m[1]), int(m[2] or end)) if m[1] else (max(size - int(m[2]), 0), end)
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", kind or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", self.date_time_string(st.st_mtime))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            with path.open("rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0 and (chunk := f.read(min(left, 1 << 20))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True  # the browser dropped a video range request while seeking


def manage_users(parser, store, args):
    if args.list_users:
        for user in store.users():
            print(f"{user['username']}\t{user['name']}" + ("\tadmin" if user["admin"] else ""))
    if args.remove_user:
        print("removed" if store.remove_user(args.remove_user) else f"no account {args.remove_user}")
    if args.add_user:
        if not USERNAME.fullmatch(args.add_user):
            parser.error("username: 1-32 letters, digits, '_', '.', '-'")
        if sys.stdin.isatty():
            password = getpass.getpass("密码：")
            if password != getpass.getpass("再输一次："):
                parser.error("两次输入的密码不一致")
        else:
            password = sys.stdin.readline().rstrip("\n")  # scripted: the password on the first line of stdin
        if len(password) < 8:
            parser.error("密码至少 8 位")
        if not store.add_user(args.add_user, password, args.name, args.admin):
            store.edit_user(args.add_user, args.name, password, args.admin or None)
        print(f"account {args.add_user} ready" + (" (admin)" if args.admin else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 shares it on the LAN")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path, default=ROOT / ".cache" / "real2sim_platform.sqlite3")
    parser.add_argument("--assets", type=Path, default=ROOT / "Assets", help="asset library with Object/, Eval_Layout/")
    parser.add_argument(
        "--eval-root", type=Path, action="append", help="searched for _result.json; repeatable (default eval_result/)"
    )
    parser.add_argument("--add-user", metavar="USERNAME", help="create the account or reset its password, then exit")
    parser.add_argument("--name", help="with --add-user: display name stamped on that account's changes")
    parser.add_argument("--admin", action="store_true", help="with --add-user: system admin (manages accounts)")
    parser.add_argument("--remove-user", metavar="USERNAME", help="delete the account, then exit")
    parser.add_argument("--list-users", action="store_true", help="list the accounts, then exit")
    parser.add_argument(
        "--gateway-secret",
        type=Path,
        default=os.environ.get("R2S_GATEWAY_SECRET") or None,
        help="behind gateway.py: file with the secret it signs identities with; accounts then live in the gateway",
    )
    args = parser.parse_args()
    store = Store(args.db)
    if args.add_user or args.remove_user or args.list_users:
        return manage_users(parser, store, args)
    if added := benchmarks.seed_defaults(store):
        print(f"wrote {added} default benchmark(s)", flush=True)
    if added := sim_datasets.seed_defaults(store):
        print(f"wrote {added} default dataset(s)", flush=True)
    if args.gateway_secret:
        Handler.gateway_secret = Path(args.gateway_secret).read_bytes().strip()
        print("behind a gateway: accepting only signed requests", flush=True)
    elif not any(user["admin"] for user in store.users()):
        print(f"no admin account yet: python3 {Path(__file__).relative_to(ROOT)} --add-user NAME --admin", flush=True)
    assets = args.assets.resolve()
    eval_roots = [p.resolve() for p in args.eval_root or [ROOT / "eval_result"]]
    Handler.inventory = ROOT / "output" / "dataset_inventory.json"
    Handler.store, Handler.scan_args = store, (assets, eval_roots)
    Handler.roots = [ROOT / "real2sim", ROOT / "output", assets, *eval_roots]
    Handler.info = {
        "root": str(ROOT),
        "data_root": str((ROOT / "real2sim").resolve().parent),  # the state dir when deployed with ops.sh
        "db": str(args.db.resolve()),
        "assets": str(assets),
        "assets_ok": (assets / "Object").is_dir(),
        "eval_roots": [str(p) for p in eval_roots],
        "env_cfgs": sorted(p.stem for p in (ROOT / "env_cfg").glob("g1d*.yml")),  # for the env config pickers
        # what datasets are made of: the exported collected data in registry.json
        "datagen_parts": sim_datasets.parts(ROOT / "scripts" / "datagen" / "registry.json"),
        "experts": sim_datasets.experts(ROOT / "scripts" / "datagen" / "experts.json"),  # versions per task
    }
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    Handler.scan_jobs = ScanJobs(lambda: scan(store, assets, eval_roots))
    Handler.scan_jobs.start()
    print(f"Real2Sim platform on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
