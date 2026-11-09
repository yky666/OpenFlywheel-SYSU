"""Expert feasibility filter and freezing of the g1d_pour_beans_plus graded benchmark (README §三 分级泛化评测集).

Candidates: `pour_beans_plus_layouts.py bench --reps N --seed <C>` writes N x 325 layouts over the scenes' folders
<C> with sets.json (file, global index, set, levels); replicate 0 is the benchmark as designed, the rest spares.
The filter runs in rounds: `round` copies the candidates of replicates --rep .. --rep + --reps - 1 whose sets still
lack accepted layouts (with --factor, per set only the first factor x missing / pass rate so far) into a new seed
folder per scene (same file names), each run with `run_batch.py --no-trajectory --candidates <it>
--shards <it + 1> --per-shard <its size>`. `status` and `freeze` read the runs' sidecars (through the shards'
split.json) and status.json "skipped" (unstable at reset). Per set, its candidates in global order up to the first
one without an outcome; the first TARGET accepted are its layouts, so a set fills from replicate 0 first and never
by which episode finished first.

Groups (one platform benchmark each, one job per scene): G0-G3 and diag_<dimension> (L1-L3, DIAG each). `freeze`
copies a group's layouts unchanged into <scene>/<--base + group index>/g1d_pour_beans_plus_<j>.json with
benchmark.json (no split.json) and writes the manifest of all groups.

    python scripts/datagen/pour_beans_plus_bench.py round --candidates 1341 --rep 0 --seed 1350 --runs output/datagen/b*
    python scripts/datagen/pour_beans_plus_bench.py status --candidates 1341 --runs output/datagen/b*
    python scripts/datagen/pour_beans_plus_bench.py freeze --candidates 1341 --runs output/datagen/b* --base 1320 \
        --manifest real2sim/tasks/g1d_pour_beans_plus/benchmark.json
"""

import argparse
import collections
import json
import math
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.datagen.collect import layout_dir, sha256  # noqa: E402
from scripts.datagen.pour_beans_plus_layouts import BENCH, DIAG, DIMS, TASK  # noqa: E402
from scripts.datagen.run_batch import span  # noqa: E402

LAYOUTS = ROOT / "Assets" / "Eval_Layout" / "RoboDojo"
GROUPS = (*BENCH, *(f"diag_{d}" for d in DIMS))
PER_REP = sum(BENCH.values()) + DIAG * 3 * len(DIMS)


def group_of(set_name):
    return set_name if set_name in BENCH else set_name.rsplit("_", 1)[0]


def target(set_name):
    return BENCH.get(set_name, DIAG)


def candidates(seed):
    """[row] of every scene's sets.json in global order; row: file, index, set, levels, scene, path."""
    rows = []
    for meta in sorted(LAYOUTS.glob(f"*/{seed}/sets.json")):
        for row in json.loads(meta.read_text())["layouts"]:
            rows.append(dict(row, scene=meta.parent.parent.name, path=meta.parent / row["file"]))
    return sorted(rows, key=lambda r: r["index"])


def outcomes(runs):
    """({(scene, file): outcome}, {scene: env_cfg}) over the filter runs."""
    out, env_cfgs = {}, {}
    for run in runs:
        config = json.loads((run / "collection_config.json").read_text())
        scene, env_cfg = config["config_name"], config["env_cfg"]
        env_cfgs[scene] = env_cfg
        status = run / "status.json"
        skipped = set(json.loads(status.read_text()).get("skipped", [])) if status.exists() else set()
        for shard in span(config["shards"]):
            names = json.loads((layout_dir(env_cfg, shard) / "split.json").read_text())["files"]
            for i, name in enumerate(names):
                sidecar = run / "raw" / f"seed{shard}" / f"episode_{i:06d}.json"
                if sidecar.exists():
                    side = json.loads(sidecar.read_text())
                    reason = (
                        "accepted"
                        if side["accepted"]
                        else side.get("reason")
                        or ("task success, not plus_v1" if side.get("task_success") else "failed")
                    )
                    out[scene, name] = dict(
                        accepted=side["accepted"], outcome=reason, sha256=side["layout_sha256"],
                        acceptance=side.get("acceptance_version"), run=run.name,
                    )  # fmt: skip
                elif f"{shard}_{i}" in skipped:
                    out[scene, name] = dict(accepted=False, outcome="unstable at reset", run=run.name)
    return out, env_cfgs


def select(rows, outs):
    """{set: dict(chosen rows, consumed, outcomes Counter, done)} by global order."""
    by_set = collections.defaultdict(list)
    for row in rows:
        by_set[row["set"]].append(row)
    result = {}
    for name, items in by_set.items():
        chosen, counts, consumed = [], collections.Counter(), 0
        for row in items:
            if len(chosen) == target(name):
                break
            out = outs.get((row["scene"], row["file"]))
            if out is None:
                break
            consumed += 1
            counts[out["outcome"]] += 1
            if out["accepted"]:
                chosen.append(dict(row, **out))
        result[name] = dict(chosen=chosen, consumed=consumed, outcomes=counts, done=len(chosen) == target(name))
    return result


def report(sel):
    for name in sorted(sel, key=lambda s: (GROUPS.index(group_of(s)), s)):
        s = sel[name]
        rate = len(s["chosen"]) / s["consumed"] if s["consumed"] else 0
        got = f"{len(s['chosen']):3d}/{target(name):3d} from {s['consumed']:3d} ({rate:.0%})"
        print(f"{name:20s} {got} {dict(s['outcomes'])}")


def cmd_round(args, rows, sel, outs):
    want = {name for name, s in sel.items() if not s["done"]}
    reps = range(args.rep, args.rep + args.reps)
    taken = [
        r
        for r in rows
        if (r["scene"], r["file"]) not in outs
        and any((LAYOUTS / r["scene"] / str(seed) / r["file"]).exists() for seed in args.skip)
    ]
    busy = {(r["scene"], r["file"]) for r in taken}
    picked = [
        r
        for r in rows
        if r["index"] // PER_REP in reps
        and r["set"] in want
        and (r["scene"], r["file"]) not in outs
        and (r["scene"], r["file"]) not in busy
    ]
    if args.factor:
        cap = {}
        for name in want:
            s = sel[name]
            rate = max(len(s["chosen"]) / s["consumed"] if s["consumed"] else 0.5, 0.15)
            cap[name] = math.ceil(args.factor * (target(name) - len(s["chosen"])) / rate)
        kept, capped = collections.Counter(r["set"] for r in taken), []
        for row in picked:
            kept[row["set"]] += 1
            if kept[row["set"]] <= cap[row["set"]]:
                capped.append(row)
        picked = capped
    per_scene = collections.Counter()
    for row in picked:
        folder = LAYOUTS / row["scene"] / str(args.seed)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(row["path"], folder / row["file"])
        per_scene[row["scene"]] += 1
    print(json.dumps(dict(reps=list(reps), seed=args.seed, layouts=dict(per_scene), sets=sorted(want))))


def cmd_freeze(args, rows, sel, env_cfgs):
    short = [name for name, s in sel.items() if not s["done"]]
    if short:
        counts = ", ".join(f"{n} {len(sel[n]['chosen'])}/{target(n)}" for n in short)
        sys.exit(f"sets short of accepted layouts: {counts}")
    groups = {}
    for k, group in enumerate(GROUPS):
        chosen = sorted((r for name, s in sel.items() if group_of(name) == group for r in s["chosen"]),
                        key=lambda r: r["index"])  # fmt: skip
        seed, jobs = args.base + k, []
        for scene in sorted({r["scene"] for r in chosen}):
            folder = LAYOUTS / scene / str(seed)
            folder.mkdir(parents=True, exist_ok=False)
            layouts = []
            for j, row in enumerate(r for r in chosen if r["scene"] == scene):
                if sha256(row["path"]) != row["sha256"]:
                    sys.exit(f"{scene}/{row['file']}: the filter ran a different file")
                shutil.copy2(row["path"], folder / f"{TASK}_{j}.json")
                g = json.loads(row["path"].read_text())["Generalization"]
                layouts.append(dict(
                    file=f"{TASK}_{j}.json", candidate=row["file"], index=row["index"], set=row["set"],
                    sha256=row["sha256"], levels=row["levels"], cups=g["cups"], scale=g["scale"], beans=g["beans"],
                    hand=g["hand"], instruction=g["instruction"],
                ))  # fmt: skip
            job = dict(env_cfg=env_cfgs[scene], scene=scene, seed=seed, layouts=layouts)
            (folder / "benchmark.json").write_text(json.dumps(dict(task=TASK, group=group, **job), indent=1) + "\n")
            jobs.append(job)
        sets = {name: s for name, s in sel.items() if group_of(name) == group}
        groups[group] = dict(
            seed=seed,
            jobs=jobs,
            filter={
                name: dict(
                    target=target(name),
                    consumed=s["consumed"],
                    accepted=len(s["chosen"]),
                    pass_rate=round(len(s["chosen"]) / s["consumed"], 3),
                    outcomes=dict(s["outcomes"]),
                )  # fmt: skip
                for name, s in sorted(sets.items())
            },
        )
    acceptance = sorted({r["acceptance"] for s in sel.values() for r in s["chosen"]})
    manifest = dict(task=TASK, candidates_seed=args.candidates, acceptance=acceptance, groups=groups)
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({g: {j["scene"]: len(j["layouts"]) for j in v["jobs"]} for g, v in groups.items()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["round", "status", "freeze"])
    parser.add_argument("--candidates", type=int, required=True, help="seed folder of bench --reps candidates")
    parser.add_argument("--runs", type=Path, nargs="*", default=[], help="run_batch.py --output of the filter")
    parser.add_argument("--rep", type=int, help="round: the (first) replicate to run")
    parser.add_argument("--reps", type=int, default=1, help="round: replicates from --rep on")
    parser.add_argument("--seed", type=int, help="round: new seed folder for it")
    parser.add_argument("--skip", type=int, nargs="*", default=[], help="round: seed folders already being run")
    parser.add_argument("--factor", type=float, help="round: per set at most factor x missing / pass rate so far")
    parser.add_argument("--base", type=int, help="freeze: seed folder of G0; the other groups follow")
    parser.add_argument("--manifest", type=Path, help="freeze: where to write the manifest")
    args = parser.parse_args()
    rows = candidates(args.candidates)
    outs, env_cfgs = outcomes(args.runs)
    sel = select(rows, outs)
    if args.command == "round":
        cmd_round(args, rows, sel, outs)
    elif args.command == "status":
        report(sel)
    else:
        report(sel)
        cmd_freeze(args, rows, sel, env_cfgs)


if __name__ == "__main__":
    main()
