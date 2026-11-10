"""RSI final evaluation (rsi/AGENTS.md 5.5): the best model once on the official eval sets 0, 1, 2, paired episode by
episode with the base model.

    python scripts/datagen/rsi_final.py check --assets Assets --seeds 0,1,2
    python scripts/datagen/rsi_final.py manifest --seeds 0,1,2 --out ../final/manifest_m4.json
    python scripts/datagen/rsi_final.py manifest --seeds 1,2 --extra fold_clothes:0 --out ../final/manifest_m0.json
    python scripts/datagen/rsi_final.py score --eval-root eval_result --new final_m4 --base final_m0 \
        --base-fallback <start eval root>:rsi_start_openwam_20261027 --out ../final/final.json --md ../final/report.md

Every task of rsi/start_eval_tasks.txt runs layouts 0..episodes-1 of each seed folder (--eval-num takes the first ones
by layout id). An episode's score is 100 x the task's partial-completion score. Episodes pair on (task, seed, layout
id); a layout scored for only one model (abandoned as a broken env) is left out of the pairs, and so are the layouts
>= episodes the engine runs in place of abandoned ones (they are listed as `refill`). Intervals are
percentile bootstraps that resample a task's episodes (the overall mean of task means resamples every task's episodes
at once). The base model's results for a (task, seed) come from --base when it has them, else from --base-fallback
(the start eval ran set 0 with benchmark naming <run id>_<task>).
"""

import argparse
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
TASKS = ROOT / "rsi" / "start_eval_tasks.txt"
LEADERBOARD = ROOT / "rsi" / "baseline" / "openwam_alpha_leaderboard.json"
ENV_CFGS = ("arx_x5", "arx_x5_env1")  # the runner's single-env copy for cloth


def manifest(tasks, seeds, extra=(), episodes=10, env_cfg="arx_x5"):
    pairs = [(t, s) for s in seeds for t in tasks]
    pairs += [p for p in extra if p not in pairs]
    return {
        "jobs": [
            {"task": t, "env_cfg": env_cfg, "seed": int(s), "episodes": episodes, "planned": episodes,
             "role": "final", "folder": f"Assets/Eval_Layout/RoboDojo/{env_cfg}/{s}", "stage_wide_light": False}
            for t, s in pairs
        ]
    }  # fmt: skip


def check(assets, tasks, seeds, episodes=10, env_cfg="arx_x5"):
    """Missing layouts, task configs and asset ids of the final eval's layouts in an Assets tree, and non-unit scales
    (scaled objects score differently between code revisions)."""
    import rsi_assets

    assets = Path(assets)
    have = rsi_assets.library(assets)
    out = {"missing_layouts": [], "missing_configs": [], "missing_assets": {}, "scaled": [], "random_scene": []}
    out["layouts"] = 0
    for t in tasks:
        if not (ROOT / "task" / "RoboDojo" / "config" / f"{t}.yml").exists():
            out["missing_configs"].append(t)
        for s in seeds:
            folder = assets / "Eval_Layout" / "RoboDojo" / env_cfg / str(s)
            ids = range(episodes) if episodes > 0 else layout_ids(folder, t)
            for i in ids:
                f = folder / f"{t}_{i}.json"
                if not f.exists():
                    out["missing_layouts"].append(str(f.relative_to(assets)))
                    continue
                out["layouts"] += 1
                layout = json.loads(f.read_text())
                scene = [layout.get(k) or {} for k in ("Table", "Room", "Background")]
                scene.append((layout.get("Ground") or {}).get("materials") or {})
                if any(x.get("random") for x in scene):
                    out["random_scene"].append(f"{s}/{t}_{i}")  # drawn from whatever the Assets tree holds
                for a in rsi_assets.layout_assets(layout)[0] - have.keys():
                    out["missing_assets"].setdefault(a, []).append(f"{s}/{t}_{i}")
                for section in rsi_assets.SECTIONS:
                    for cat, entries in (layout.get(section) or {}).items():
                        if any(e.get("scale", [1, 1, 1]) != [1.0, 1.0, 1.0] for e in entries):
                            out["scaled"].append(f"{s}/{t}_{i}:{section}/{cat}")
    out["missing_paths"] = sorted({asset_path(a) for a in out["missing_assets"]})
    return out


def layout_ids(folder, task):
    """Every layout id of a task in a seed folder: the engine refills abandoned layouts from the ones after the first
    episodes, so those must load too."""
    names = (re.fullmatch(rf"{task}_(\d+)\.json", f.name) for f in folder.glob(f"{task}_*.json"))
    return sorted(int(m[1]) for m in names if m)


def asset_path(asset_id):
    """Asset id -> its path under Assets/ (the benchmark library for objects)."""
    kind, name = asset_id.split(":", 1)
    if kind in ("room", "material"):
        return f"{kind.capitalize()}/{name}"
    if kind == "hdr":
        return f"Background/{name}"
    cat, idx = name.rsplit("/", 1)
    return f"Object/RoboDojo/{'Clutter' if kind == 'clutter' else kind}/{cat}/{int(idx):05d}"


def episodes_of(result):
    return {int(d["layout_id"]): 100 * d["score"] for d in json.loads(Path(result).read_text())["details"].values()}


def collect(eval_root, run_id, tasks, seeds):
    """{(task, seed): {layout id: score}} from the exam runner's <run id>_<task>_<env cfg>_<seed> result dirs."""
    out = {}
    for t in tasks:
        for s in seeds:
            names = {f"{run_id}_{t}_{e}_{s}" for e in ENV_CFGS}
            found = [f for f in Path(eval_root).glob(f"RoboDojo/{t}/**/_result.json") if f.parent.name in names]
            if len(found) > 1:
                sys.exit(f"{run_id} {t} seed {s}: more than one result dir {found}")
            if found:
                out[(t, int(s))] = episodes_of(found[0])
    return out


def collect_start(eval_root, run_id, tasks):
    """Seed 0 of the start eval (robodojo.sh benchmark: <run id>_<task>)."""
    out = {}
    for t in tasks:
        found = [f for f in Path(eval_root).glob(f"RoboDojo/{t}/**/_result.json") if f.parent.name == f"{run_id}_{t}"]
        if found:
            out[(t, 0)] = episodes_of(found[0])
    return out


def mean(xs):
    return sum(xs) / len(xs)


def paired(new, base, tasks, seeds, n=10000, seed=0):
    """Per task and overall: means of both models and of the paired difference new - base, with bootstrap CIs."""
    common = {(t, s): sorted(new[(t, s)].keys() & base[(t, s)].keys()) for t in tasks for s in seeds}
    pairs = {t: [(new[(t, s)][i], base[(t, s)][i]) for s in seeds for i in common[(t, s)]] for t in tasks}
    rng = random.Random(seed)
    boot = {t: [] for t in tasks}
    overall = []
    for _ in range(n):
        means = []
        for t in tasks:
            sample = rng.choices(pairs[t], k=len(pairs[t]))
            d = mean([a - b for a, b in sample])
            boot[t].append(d)
            means.append(d)
        overall.append(mean(means))

    def ci(xs):
        xs = sorted(xs)
        return [round(xs[int(0.025 * n)], 2), round(xs[int(0.975 * n) - 1], 2)]

    rows = {}
    for t in tasks:
        p = pairs[t]
        lo, hi = ci(boot[t])
        rows[t] = {
            "n": len(p),
            "new": round(mean([a for a, _ in p]), 2),
            "base": round(mean([b for _, b in p]), 2),
            "diff": round(mean([a - b for a, b in p]), 2),
            "ci95": [lo, hi],
            "sig": "gain" if lo > 0 else "loss" if hi < 0 else "",
        }
    return {
        "tasks": rows,
        "overall": {
            "new": round(mean([r["new"] for r in rows.values()]), 2),
            "base": round(mean([r["base"] for r in rows.values()]), 2),
            "diff": round(mean([r["diff"] for r in rows.values()]), 2),
            "ci95": ci(overall),
            "gains": sorted(t for t, r in rows.items() if r["sig"] == "gain"),
            "losses": sorted(t for t, r in rows.items() if r["sig"] == "loss"),
        },
    }


def per_seed(scores, tasks, seeds):
    return {t: {s: round(mean(list(scores[(t, s)].values())), 2) for s in seeds} for t in tasks}


def markdown(report, leaderboard, names):
    new, base = names
    seeds = report["seeds"]
    lines = [
        f"| task | {new} " + " ".join(f"s{s} |" for s in seeds) + f" {base} " + " ".join(f"s{s} |" for s in seeds)
        + f" {new} | {base} | diff [95% CI] | n | leaderboard |",
        "| --- |" + " ---: |" * (2 * len(seeds) + 2) + " ---: | ---: | ---: |",
    ]  # fmt: skip
    for t, r in report["paired"]["tasks"].items():
        sn = " | ".join(f"{report['new_by_seed'][t][s]:.1f}" for s in seeds)
        sb = " | ".join(f"{report['base_by_seed'][t][s]:.1f}" for s in seeds)
        mark = {"gain": " **+**", "loss": " **-**"}.get(r["sig"], "")
        lo, hi = r["ci95"]
        lines.append(
            f"| {t} | {sn} | {sb} | {r['new']:.1f} | {r['base']:.1f} | {r['diff']:+.1f} [{lo:+.1f}, {hi:+.1f}]{mark}"
            f" | {r['n']} | {leaderboard.get(t, float('nan')):.1f} |"
        )
    o = report["paired"]["overall"]
    lb = mean([leaderboard[t] for t in report["paired"]["tasks"]])
    lines.append(
        f"| **overall** |{' |' * 2 * len(seeds)} **{o['new']:.1f}** | **{o['base']:.1f}** | "
        f"**{o['diff']:+.1f} [{o['ci95'][0]:+.1f}, {o['ci95'][1]:+.1f}]** | | {lb:.1f} |"
    )
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "manifest", "score"])
    ap.add_argument("--tasks-file", default=str(TASKS))
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--episodes", type=int, default=10, help="layouts 0..episodes-1 of each seed (check: 0 = all)")
    ap.add_argument("--assets", default=str(ROOT / "Assets"))
    ap.add_argument("--extra", default="", help="manifest: more task:seed jobs (re-runs of the base on set 0)")
    ap.add_argument("--eval-root", default=str(ROOT / "eval_result"))
    ap.add_argument("--new", help="score: run id of the final model")
    ap.add_argument("--base", help="score: run id of the base model")
    ap.add_argument("--base-fallback", help="score: <eval root>:<start eval run id> for base seeds not in --base")
    ap.add_argument(
        "--random-from",
        help="score: <eval root>:<new run id>:<base run id> to take the _random tasks from (official Assets runs)",
    )
    ap.add_argument("--names", default="M_4,M_0")
    ap.add_argument("--leaderboard", default=str(LEADERBOARD))
    ap.add_argument("--out")
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    tasks = Path(a.tasks_file).read_text().split()
    seeds = [int(s) for s in a.seeds.split(",")]

    bad = False
    if a.cmd == "manifest":
        extra = [(t, int(s)) for t, s in (x.split(":") for x in filter(None, a.extra.split(",")))]
        report = manifest(tasks, seeds, extra, a.episodes)
        print(f"{len(report['jobs'])} jobs, {sum(j['planned'] for j in report['jobs'])} episodes")
    elif a.cmd == "check":
        report = check(a.assets, tasks, seeds, a.episodes)
        bad = report["missing_layouts"] or report["missing_configs"] or report["missing_paths"]
        print(
            f"{report['layouts']} layouts; missing layouts {len(report['missing_layouts'])}, configs "
            f"{report['missing_configs']}, asset ids {len(report['missing_assets'])}; scaled {len(report['scaled'])}, "
            f"random scene {len(report['random_scene'])}"
        )
        print("\n".join(report["missing_paths"]))
    else:
        new = collect(a.eval_root, a.new, tasks, seeds)
        base = collect(a.eval_root, a.base, tasks, seeds)
        source = {k: a.base for k in base}
        if a.base_fallback:
            root, rid = a.base_fallback.rsplit(":", 1)
            for k, v in collect_start(root, rid, tasks).items():
                if k not in base:
                    base[k], source[k] = v, rid
        if a.random_from:
            root, rid_new, rid_base = a.random_from.split(":")
            rand = [t for t in tasks if t.endswith("_random")]
            for d, rid in ((new, rid_new), (base, rid_base)):
                for k in [k for k in d if k[0] in rand]:
                    del d[k]
                d.update(collect(root, rid, rand, seeds))
            source.update({k: rid_base for k in base if k[0] in rand})
        missing = [f"{n}:{k}" for n, d in (("new", new), ("base", base)) for k in [(t, s) for t in tasks for s in seeds]
                   if k not in d]  # fmt: skip
        if missing:
            sys.exit(f"missing results: {missing}")
        refill = {}
        for name, d in (("new", new), ("base", base)):
            for (t, s), eps in d.items():
                if extra := sorted(i for i in eps if i >= a.episodes):
                    refill[f"{name}:{t}:{s}"] = extra
                d[(t, s)] = {i: x for i, x in eps.items() if i < a.episodes}
        report = {
            "tasks": tasks, "seeds": seeds, "names": a.names.split(","),
            "base_source": {f"{t}:{s}": source[(t, s)] for t, s in sorted(source) if s in seeds}, "refill": refill,
            "unscored": {f"{n}:{t}:{s}": sorted(set(range(a.episodes)) - d[(t, s)].keys())
                         for n, d in (("new", new), ("base", base)) for t in tasks for s in seeds
                         if set(range(a.episodes)) - d[(t, s)].keys()},
            "new_by_seed": per_seed(new, tasks, seeds), "base_by_seed": per_seed(base, tasks, seeds),
            "paired": paired(new, base, tasks, seeds),
        }  # fmt: skip
        o = report["paired"]["overall"]
        print(f"overall {o['new']} vs {o['base']}: {o['diff']:+} {o['ci95']}; gains {o['gains']}, losses {o['losses']}")
        if a.md:
            lb = {t: v["score"] for t, v in json.loads(Path(a.leaderboard).read_text())["tasks"].items()}
            Path(a.md).write_text(markdown(report, lb, report["names"]))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
