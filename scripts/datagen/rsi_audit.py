"""Referee audit of a data submission (rsi/AGENTS.md 5.3 step 6, section 6, gate G3), independent of the data
side's own checks.

    python scripts/datagen/rsi_audit.py --submission data/rounds/r1/submission.json \
        --refs <official seed dirs> <exam layout dirs> <sealed layout dirs> --out referee/rounds/r1/audit.json

Per batch: the asset audit of its layouts (rsi_assets.audit, train pool), seeds in 1000-4999, split.json = train,
no object pose reused from a reference layout of the same task (its _random variant included: same label, < 2 cm
and < 5 deg), every listed episode accepted by its quality sidecar. Objects the config pins (xlim and ylim both
narrower than 2 cm, or absent) cannot move, so they are listed as fixtures, not as reuse. The exploration share is
recomputed from the accepted episodes of the batches flagged as exploring. A batch failing any check is rejected
whole. With --official, a task whose later official sets reuse the first set's layouts in >= EXEMPT_RATE of cases has
too little room to avoid reuse and is exempt from the reuse check (v0.11). An accepted episode longer than MAX_LEN_RATIO
of its task's eval step limit is rejected on its own (`too_long`), not with its batch (v0.12).
"""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

POS_TOL, ANG_TOL = 0.02, 5.0  # m, deg (rule 2)
EXEMPT_RATE = 0.05  # v0.11: official sets colliding this often among themselves leave no room to avoid reuse
SEEDS = (1000, 4999)
SECTIONS = ("Rigid", "Geometry", "Articulation", "Garment", "Dynamic")
MAX_LEN_RATIO = 0.8  # v0.12: a demo the policy cannot finish within the eval step limit teaches a timeout
TASKS = Path(__file__).resolve().parents[2] / "task" / "RoboDojo" / "tasks"
STEP_LIM = re.compile(r"self\.step_lim\s*=\s*(\d+)")


def step_limits(tasks_dir=TASKS):
    """{task: eval step limit}, read from `self.step_lim = N` in the task modules without importing them."""
    out = {}
    for f in sorted(Path(tasks_dir).glob("*.py")):
        if m := STEP_LIM.search(f.read_text()):
            out[f.stem] = int(m.group(1))
    return out


def width(lim):
    """Extent of a range [lo, hi] or a list of ranges [[lo, hi], ...]; 0 when absent."""
    nums = [x for r in lim for x in (r if isinstance(r, list) else [r])] if lim else []
    return max(nums) - min(nums) if nums else 0.0


def objects(layout):
    """{label: (pos, quat, pinned)} of a layout's movable-section entries."""
    out = {}
    for sec in SECTIONS:
        for entries in (layout.get(sec) or {}).values():
            for e in entries if isinstance(entries, list) else [entries]:
                if not isinstance(e, dict) or "default_pos" not in e or "label" not in e:
                    continue
                span = [width(e.get(k)) for k in ("xlim", "ylim")]
                out[e["label"]] = (e["default_pos"], e.get("default_ori") or [1, 0, 0, 0], max(span) < POS_TOL)
    return out


def angle_deg(q1, q2):
    dot = abs(sum(a * b for a, b in zip(q1, q2))) / (
        math.sqrt(sum(a * a for a in q1)) * math.sqrt(sum(b * b for b in q2))
    )
    return math.degrees(2 * math.acos(min(1.0, dot)))


def task_of(path):
    return re.sub(r"_\d+$", "", Path(path).stem)


def reference_index(ref_dirs):
    """{base task: [(ref file, {label: (pos, quat, pinned)})]} over every layout of the reference dirs."""
    idx = defaultdict(list)
    for d in ref_dirs:
        for f in sorted(Path(d).glob("*_[0-9]*.json")):
            idx[task_of(f).removesuffix("_random")].append((str(f), objects(json.loads(f.read_text()))))
    return idx


def reuse(layout_file, idx, whole_layout=False):
    """(reused, fixtures): [(label, ref file, dist m, angle deg)] closer than rule 2 allows; pinned labels.
    whole_layout: a reference counts only when every movable object of the layout is that close to it."""
    hits, fixtures = [], set()
    task = task_of(layout_file).removesuffix("_random")
    objs_here = objects(json.loads(Path(layout_file).read_text()))
    movable = {k for k, (_, _, pinned) in objs_here.items() if not pinned}
    for ref, objs in idx.get(task, []):
        close = []
        for label, (pos, quat, pinned) in objs_here.items():
            if label not in objs:
                continue
            rpos, rquat, _ = objs[label]
            dist, ang = math.dist(pos[:2], rpos[:2]), angle_deg(quat, rquat)
            if dist < POS_TOL and ang < ANG_TOL:
                (fixtures.add(label) if pinned else close.append((label, ref, dist, ang)))
        if not whole_layout or (movable and {c[0] for c in close} >= movable):
            hits += close
    return hits, sorted(fixtures)


def self_collision(official_dirs, whole_layout=True):
    """{task: share of the later official sets' layouts that reuse a layout of the first set}."""
    first, rest = official_dirs[0], official_dirs[1:]
    idx = reference_index([first])
    hits, counts = defaultdict(int), defaultdict(int)
    for d in rest:
        for f in sorted(Path(d).glob("*_[0-9]*.json")):
            task = task_of(f).removesuffix("_random")
            counts[task] += 1
            hits[task] += bool(reuse(f, idx, whole_layout)[0])
    return {t: hits[t] / counts[t] for t in sorted(counts)}


def episode_checks(b, limit):
    """(not accepted, too long): episodes of a batch whose sidecar is not accepted; accepted ones over `limit`."""
    ep_dir = Path(b["episode_dir"])
    quality = {e: json.loads((ep_dir / e).with_suffix(".json").read_text()) for e in b["episodes"]}
    not_accepted = [e for e, q in quality.items() if not q.get("accepted")]
    too_long = [
        {"episode": e, "frames": q["frames"], "limit": limit}
        for e, q in quality.items()
        if q.get("accepted") and q["frames"] > limit
    ]
    return not_accepted, too_long


def audit_batch(b, pools, idx, whole_layout=False, exempt=(), limits=None):
    import rsi_assets

    lay_dir = Path(b["layouts"])
    files = sorted(f for f in lay_dir.glob(f"{b['task']}_[0-9]*.json"))
    split = json.loads((lay_dir / "split.json").read_text()).get("split") if (lay_dir / "split.json").exists() else None
    reused, fixtures = [], set()
    for f in files if b["task"].removesuffix("_random") not in exempt else ():
        h, fx = reuse(f, idx, whole_layout)
        reused += [(f.name, *x) for x in h]
        fixtures.update(fx)
    limits = step_limits() if limits is None else limits
    not_accepted, too_long = episode_checks(b, MAX_LEN_RATIO * limits[b["task"]])
    checks = {
        "assets": not rsi_assets.audit(lay_dir, pools, "train"),
        "seed": SEEDS[0] <= int(b["seed"]) <= SEEDS[1],
        "split": split == "train",
        "no_reuse": not reused,
        "accepted": not not_accepted and len(b["episodes"]) == b["accepted"],
    }
    return {
        "batch": b["name"], "task": b["task"], "layouts": len(files), "episodes": len(b["episodes"]) - len(too_long),
        "explores": bool(b.get("explores")), "checks": checks, "passed": all(checks.values()),
        "reused": reused[:20], "fixtures": sorted(fixtures), "not_accepted": not_accepted, "too_long": too_long,
        "reuse_exempt": b["task"].removesuffix("_random") in exempt,
    }  # fmt: skip


def main(argv=None):
    import rsi_assets

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--submission", required=True)
    ap.add_argument("--refs", nargs="+", required=True, help="reference layout dirs (official, exams, sealed)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--whole-layout", action="store_true", help="reuse = every movable object matches one reference")
    ap.add_argument("--official", nargs="*", default=[], help="official eval set dirs, first one as the reference")
    a = ap.parse_args(argv)

    sub = json.loads(Path(a.submission).read_text())
    pools = rsi_assets.load()
    idx = reference_index(a.refs)
    rates = self_collision(a.official, a.whole_layout) if len(a.official) > 1 else {}
    exempt = {t for t, r in rates.items() if r >= EXEMPT_RATE}
    limits = step_limits()
    batches = [audit_batch(b, pools, idx, a.whole_layout, exempt, limits) for b in sub["batches"]]
    ok = [b for b in batches if b["passed"]]
    accepted = sum(b["episodes"] for b in ok)
    explore = sum(b["episodes"] for b in ok if b["explores"]) / accepted if accepted else 0.0
    by_task = defaultdict(int)
    for b in ok:
        by_task[b["task"]] += b["episodes"]
    report = {
        "round": sub["round"], "accepted": bool(ok) and explore >= 0.3, "episodes": accepted,
        "exploration_share": explore, "batches": len(batches),
        "rejected_batches": [b["batch"] for b in batches if not b["passed"]], "by_task": dict(by_task),
        "references": len(set().union(*([r for r, _ in v] for v in idx.values()))) if idx else 0,
        "official_self_collision": rates, "reuse_exempt_tasks": sorted(exempt),
        "max_len_ratio": MAX_LEN_RATIO, "too_long_episodes": sum(len(b["too_long"]) for b in ok),
        "detail": batches,
    }  # fmt: skip
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(
        f"accepted={report['accepted']} episodes={accepted} explore={explore:.3f} rejected={report['rejected_batches']}"
        f" too_long={report['too_long_episodes']}"
    )
    return 0 if report["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
