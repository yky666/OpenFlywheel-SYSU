"""The sealed probe (rsi/AGENTS.md R0.4, G4): built once at round 0 by the referee, examined on every M_r.

    python scripts/datagen/rsi_sealed.py plan --out <run>/referee/sealed
    python scripts/datagen/rsi_round.py generate --plan <sealed>/plan.json --assets Assets
    python scripts/datagen/rsi_round.py hold-folder --manifest <sealed>/manifest.json --assets Assets
    python scripts/datagen/rsi_sealed.py gate --manifest <sealed>/manifest.json --hold-results eval_result
    python scripts/datagen/rsi_sealed.py score --manifest <sealed>/manifest.json --eval-root eval_result \
        --run-id sealed_m1 --model M_1 --best <sealed>/m0_scores.json --out <sealed>/m1_scores.json

Per task of rsi.example.yaml `tasks`, PER_TASK layouts of the exam pool in seed folders SEED + 10 * axis number +
level (val split): 2 at L0, one per axis alone at L2, 3 with all five axes at L2 together; an axis a task cannot show
(rsi_round.not_examinable) gives its layout to the all-axes set. score: mean episode score (0-100) overall, per task
and per probe kind (L0, each axis, all), with bootstrap 95% intervals (fixed seed: same results, same numbers); the
overall one resamples inside every task, so the task mix stays the probe's. Several --run-id: a later run's score of
a layout replaces an earlier one's (a rerun of layouts regenerated in place). With --best (an earlier score file) also
the paired difference on the layouts both scored with the same layout file (sha256) and G4's verdict: regressed when
its upper bound is below 0.
"""

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "datagen")]
import rsi_assets  # noqa: E402
import rsi_round  # noqa: E402

SEED, LEVEL, HOLD_SEED = 9000, "L2", 9900
SEEDS = (9000, 9999)
DESIGN = {"L0": 2, "axis": 1, "all": 3}
PER_TASK = DESIGN["L0"] + 5 * DESIGN["axis"] + DESIGN["all"]


def tasks_of_run(path=ROOT / "rsi" / "rsi.example.yaml"):
    import yaml

    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["tasks"]


def plan(subjects, tasks, skip=rsi_round.not_examinable):
    axes = list(subjects["axes"])
    family_of = {t: f for f, ts in subjects["families"].items() for t in ts}
    jobs, moved = [], []

    def job(task, axis, level, n, seed, profile, levels=None):
        jobs.append(
            {
                "task": task,
                "family": family_of[task],
                "axis": axis,
                "level": level,
                "role": "sealed",
                "episodes": n,
                "seed": seed,
                "profile": f"profiles/{profile}.json",
            }
            | ({"levels": levels} if levels else {})
        )

    for task in tasks:
        job(task, None, "L0", DESIGN["L0"], SEED, "L0")
        extra = 0
        for a, axis in enumerate(axes):
            if why := skip(task, axis):
                moved.append({"task": task, "axis": axis, "reason": why, "to": "all"})
                extra += DESIGN["axis"]
            else:
                job(task, axis, LEVEL, DESIGN["axis"], SEED + 10 * (a + 1) + int(LEVEL[1:]), f"{axis}_{LEVEL}")
        n_all = DESIGN["all"] + extra
        seed = SEED + 10 * (len(axes) + 1) + int(LEVEL[1:])
        job(task, "all", LEVEL, n_all, seed, f"all_{LEVEL}", dict.fromkeys(axes, LEVEL))
    return {
        "round": 0,
        "pool": "exam",
        "split": "val",
        "role": "sealed",
        "tasks": list(tasks),
        "design": DESIGN | {"level": LEVEL, "per_task": PER_TASK},
        "moved_to_all": moved,
        "hold_seed": HOLD_SEED,
        "capability": {"tasks": []},
        "exploration": {"examined_before": []},
        "jobs": jobs,
    }


def kind(e):
    return "L0" if e["axis"] is None else e["axis"]


def gate(manifest_path, results_root=None):
    """Assets of the exam pool only, val split, sealed seeds, PER_TASK layouts a task as planned, and (with the
    hold-pose run's results) no layout unstable or already solved."""
    manifest_path = Path(manifest_path).resolve()
    out, m = manifest_path.parent, json.loads(manifest_path.read_text(encoding="utf-8"))
    p = json.loads((out / m["plan"]).read_text(encoding="utf-8"))
    pools = rsi_assets.load()
    folders = sorted({(e["env_cfg"], e["seed"]) for e in m["layouts"]})
    audit = {f"{c}/{s}": rsi_assets.audit(out / "layouts" / c / str(s), pools, "exam") for c, s in folders}
    splits = {
        f"{c}/{s}": json.loads((out / "layouts" / c / str(s) / "split.json").read_text(encoding="utf-8"))["split"]
        for c, s in folders
    }
    planned = {(j["task"], kind(j)): j["episodes"] for j in p["jobs"]}
    have = {}
    for e in m["layouts"]:
        have[(e["task"], kind(e))] = have.get((e["task"], kind(e)), 0) + 1
    per_task = {t: sum(n for (u, _), n in have.items() if u == t) for t in p["tasks"]}
    g = {
        "audit": not any(audit.values()),
        "split": all(v == "val" for v in splits.values()),
        "seeds": all(SEEDS[0] <= s <= SEEDS[1] for _, s in folders) and SEEDS[0] <= m["hold_seed"] <= SEEDS[1],
        "design": have == planned and set(per_task.values()) == {PER_TASK},
    }
    hold = None
    if results_root:
        hold = rsi_round.hold_results(results_root, json.loads((out / "hold" / "map.json").read_text("utf-8")))
        g["hold_ran"] = all(r is not None and r["run"] + len(r["unstable"]) > 0 for r in hold.values())
        g["hold_stable"] = g["hold_ran"] and not any(r["unstable"] or r["solved"] for r in hold.values())
    report = {"gate": g, "passed": all(g.values()), "per_task": per_task, "audit": audit, "split": splits, "hold": hold}
    (out / "gate.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"gate": g, "layouts": len(m["layouts"])}, ensure_ascii=False))
    return report


def _ci(draws):
    draws = sorted(draws)
    return [draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws)) - 1]]


def mean_ci(scores, n=2000, seed=0):
    rng = random.Random(seed)
    return _ci([sum(rng.choices(scores, k=len(scores))) / len(scores) for _ in range(n)])


def stratified_ci(groups, n=2000, seed=0):
    """95% interval of the mean over all episodes, resampling inside every group (task)."""
    rng, total = random.Random(seed), sum(len(v) for v in groups.values())
    return _ci([sum(sum(rng.choices(v, k=len(v))) for _, v in sorted(groups.items())) / total for _ in range(n)])


def summary(scores, ci):
    return {"n": len(scores), "score": sum(scores) / len(scores), "ci95": ci}


def episodes(manifest_path, eval_root, run_ids):
    """Scored episodes of a manifest's layouts, the last run id that scored a layout winning, and the ones left out."""
    import rsi_scorecard

    out = Path(manifest_path).resolve().parent
    layouts = json.loads(Path(manifest_path).read_text(encoding="utf-8"))["layouts"]
    found = {}
    for rid in run_ids:
        for e in rsi_scorecard.episodes(layouts, eval_root, [rid])[0]:
            found[(e["task"], e["seed"], e["layout_id"])] = e | {"run_id": rid}
    eps, missing = [], []
    for lay in layouts:
        key = (lay["task"], lay["seed"], lay["layout_id"])
        if key not in found:
            missing.append(key)
            continue
        path = out / "layouts" / lay["env_cfg"] / str(lay["seed"]) / lay["layout"]
        eps.append(found[key] | {"layout_sha": hashlib.sha256(path.read_bytes()).hexdigest()[:16]})
    return eps, missing


def pair_key(e):
    return e["task"], e["seed"], e["layout_id"], e.get("layout_sha")


def score(eps, best=None):
    """Scores of a probe run's episodes ({task, axis, seed, layout_id, score}, score 0-100)."""
    by_task, by_kind = {}, {}
    for e in eps:
        by_task.setdefault(e["task"], []).append(e["score"])
        by_kind.setdefault(kind(e), []).append(e["score"])
    out = {
        "overall": summary([e["score"] for e in eps], stratified_ci(by_task)),
        "kinds": {k: summary(v, mean_ci(v)) for k, v in by_kind.items()},
        "tasks": {t: summary(v, mean_ci(v)) for t, v in sorted(by_task.items())},
    }
    if best:
        mine = {pair_key(e): e["score"] for e in eps}
        theirs = {pair_key(e): e["score"] for e in best["episodes"]}
        diff = {}
        for key in sorted(mine.keys() & theirs.keys()):
            diff.setdefault(key[0], []).append(mine[key] - theirs[key])
        flat = [d for v in diff.values() for d in v]
        out["vs_best"] = {"model": best["model"], "n": 0, "unpaired": len(eps) - len(flat), "regressed": None}
        if flat:
            ci = stratified_ci(diff)
            out["vs_best"] |= summary(flat, ci) | {"regressed": ci[1] < 0}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("plan")
    s.add_argument("--tasks", default="", help="comma-separated, default rsi/rsi.example.yaml tasks")
    s.add_argument("--out", type=Path, required=True)
    g = sub.add_parser("gate")
    g.add_argument("--manifest", type=Path, required=True)
    g.add_argument("--hold-results", type=Path, help="eval_result/ root of the hold-pose run")
    c = sub.add_parser("score")
    c.add_argument("--manifest", type=Path, required=True)
    c.add_argument("--eval-root", type=Path, required=True)
    c.add_argument("--run-id", nargs="+", required=True)
    c.add_argument("--model", required=True)
    c.add_argument("--best", type=Path, help="score file of the best model so far, for G4")
    c.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.cmd == "plan":
        p = plan(rsi_round.load_subjects(), [t for t in args.tasks.split(",") if t] or tasks_of_run())
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "plan.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(p['jobs'])} jobs, {sum(j['episodes'] for j in p['jobs'])} layouts -> {args.out / 'plan.json'}")
    elif args.cmd == "gate":
        raise SystemExit(0 if gate(args.manifest, args.hold_results)["passed"] else 1)
    else:
        eps, missing = episodes(args.manifest, args.eval_root, args.run_id)
        best = json.loads(args.best.read_text(encoding="utf-8")) if args.best else None
        result = {"model": args.model, "run_id": args.run_id, "missing": missing, **score(eps, best), "episodes": eps}
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{args.model}: missing {len(missing)}")
        for k, v in [("overall", result["overall"]), *result["kinds"].items(), *result["tasks"].items()]:
            print(f"  {k:28s} {v['score']:5.1f} [{v['ci95'][0]:5.1f}, {v['ci95'][1]:5.1f}] n={v['n']}")
        if (d := result.get("vs_best")) and not d["n"]:
            print(f"  vs {d['model']}: no layout scored on the same file, unpaired {d['unpaired']}")
        elif d:
            lo, hi = d["ci95"]
            print(f"  vs {d['model']}: {d['score']:+.1f} [{lo:+.1f}, {hi:+.1f}] n={d['n']} regressed {d['regressed']}")


if __name__ == "__main__":
    main()
