"""Layouts of g1d_pour_beans_half_cup (倒半杯) from the real G1D-PourBeansEps380 episodes it is a twin of
(real2sim/tasks/g1d_pour_beans_half_cup/real_episodes.json, made by eps380_episodes.py).

    l0     one layout per real episode: both cups where the real hands closed on them, the episode's own target cup,
           first-frame arm joints (Robot.init_joint_pos) and instruction. The L0 twin set of the test benchmark.
    train  COUNT layouts for a collection round: each from a random real episode's cups and arm start, the cups moved
           by up to JITTER (m) and the target cup drawn from both. The round's spatial L1; marked split=train.

The desk is at 0.83 m (layout_template.json, the real stand's desk; env config g1d_lab_beans_eps380, robot
g1d_lab_eps380). Layouts go to <assets>/Eval_Layout/RoboDojo/g1d_lab/<seed>/g1d_pour_beans_half_cup_<i>.json.

    python scripts/g1d/prepare_pour_half_layouts.py l0 --assets <run dir>/Assets --seed 950
    python scripts/g1d/prepare_pour_half_layouts.py train --assets <run dir>/Assets --seed 600 --count 240
"""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.g1d.build_asset import RED_BEAN_PHYSICS  # noqa: E402

TASK = "g1d_pour_beans_half_cup"
DIR = ROOT / "real2sim" / "tasks" / TASK
TOP = 0.83  # desk height of the layouts (m)
# target cups: platform object -> layout physics and cavity (scripts/objects/round_cup_shape.py)
CUPS = {
    "Rigid/plastic_cup/00009": dict(  # grey straight tumbler, from the real head frames
        idx=9, size=[0.066, 0.066, 0.089], mass=0.06, cavity=dict(height=0.089, radius=0.031, bottom=0.004)
    ),
    "Rigid/plastic_cup/00008": dict(  # blue tapered cup, measured 68.4 / 50.2 / 101.3 mm
        idx=8,
        size=[0.0684, 0.0684, 0.1013],
        mass=0.02,
        cavity=dict(height=0.1013, radius=0.0327, radius_bottom=0.0236, bottom=0.003),
    ),
}
JITTER = 0.03  # m, each cup, train layouts
# The tall cup's beans, filled as the real ones (131 mm in a 170 mm cup, ep0 head frame): ~3100 of them, the
# fluid mesh's bounding box (width 0.92) packed hexagonally to this height scale, settling to 130 mm
# (bean_tilt_probe.py); a cubic fill of the mesh itself holds half that. Physics: build_asset.RED_BEAN_PHYSICS.
BEANS_SZ, BEANS_HALF, BEANS_BOTTOM = 2.15, 0.035, 0.006  # height scale; mesh half height at scale 1; m off the desk
BEANS_SPAWN = {"region": "box", "packing": "hex"}
MIN_APART = 0.18  # m between the cups, as the real episodes


def layout(template, source, target, cup, start, instruction=None):
    lay = deepcopy(template)
    src = lay["Rigid"]["measuring_cup"][0]
    src["default_pos"][:2] = [round(float(v), 4) for v in source[:2]]
    src["default_ori"] = [1.0, 0.0, 0.0, 0.0]
    c = CUPS[cup]
    tgt = lay["Rigid"]["plastic_cup"][0]
    tgt.update(category_idx=c["idx"], cavity=dict(c["cavity"]), default_ori=[1.0, 0.0, 0.0, 0.0])
    tgt["default_pos"] = [round(float(target[0]), 4), round(float(target[1]), 4), round(TOP + c["size"][2] / 2, 4)]
    tgt["physics"] = dict(tgt["physics"], mass=c["mass"], size=list(c["size"]))
    beans = lay["Fluid"]["wuliangye"][0]
    beans["default_pos"] = [*src["default_pos"][:2], round(TOP + BEANS_BOTTOM + BEANS_HALF * BEANS_SZ, 4)]
    width = beans["visual"]["scale"][0]
    beans["visual"] = dict(beans["visual"], scale=[width, width, BEANS_SZ])
    beans["scale"] = [1 / width, 1 / width, 1 / BEANS_SZ]
    beans["physics"] = dict(beans["physics"], **deepcopy(RED_BEAN_PHYSICS), spawn=dict(BEANS_SPAWN))
    lay["Robot"] = {"init_joint_pos": start}
    if instruction:
        lay["Instruction"] = instruction
    return lay


def write(folder, layouts, split=None):
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{TASK}_*.json"):
        old.unlink()
    for i, lay in enumerate(layouts):
        (folder / f"{TASK}_{i}.json").write_text(json.dumps(lay, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if split:
        (folder / "split.json").write_text(json.dumps({"split": split, "task": TASK}) + "\n")
    print(f"{len(layouts)} layouts -> {folder}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["l0", "train"])
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True, help="seed folder of the layouts")
    parser.add_argument("--count", type=int, default=240, help="train: layouts")
    parser.add_argument("--rng", type=int, default=20261101, help="train: random seed")
    args = parser.parse_args()
    template = json.loads((DIR / "layout_template.json").read_text())
    episodes = json.loads((DIR / "real_episodes.json").read_text(encoding="utf-8"))["episodes"]
    folder = args.assets / "Eval_Layout" / "RoboDojo" / "g1d_lab" / str(args.seed)
    if args.mode == "l0":
        rows = [
            layout(template, e["source"], e["target"], e["target_object"], e["start"], e["instruction"])
            for e in episodes
        ]
        write(folder, rows)
        (folder / "episodes.json").write_text(json.dumps([e["episode"] for e in episodes]) + "\n")
        return
    rng = np.random.default_rng(args.rng)
    rows = []
    while len(rows) < args.count:
        e = episodes[rng.integers(len(episodes))]
        source = np.add(e["source"][:2], rng.uniform(-JITTER, JITTER, 2))
        target = np.add(e["target"][:2], rng.uniform(-JITTER, JITTER, 2))
        if source[0] <= target[0] or np.linalg.norm(source - target) < MIN_APART:
            continue
        rows.append(layout(template, source, target, list(CUPS)[rng.integers(len(CUPS))], e["start"]))
    write(folder, rows, split="train")


if __name__ == "__main__":
    main()
