"""Reconstructed pick-anything release index, verified against recorded layout hashes.

This is a new compatibility implementation, not recovered upstream source. Source
identities come from the existing asset inventory; licenses retain their original
dataset attribution. Unknown categories never receive commercial clearance.
"""

import argparse
import hashlib
import json
from pathlib import Path

META = "episode_layouts.jsonl"
REGISTRY = Path(__file__).with_name("pick_anything_sources.json")
DIMS = ("spatial", "scene", "object", "camera", "language")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source(category):
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for prefix, record in registry["prefixes"].items():
        if category.startswith(prefix):
            return record["source"], record["license"]
    record = registry["categories"].get(category)
    return (record["source"], record["license"]) if record else ("Unknown", "LicenseRef-Unverified")


def commercial(licenses):
    return bool(licenses) and set(licenses) <= {"Apache-2.0", "CC-BY-4.0", "MIT", "CC0-1.0"}


def _layout(quality, roots):
    config = quality.get("config_name", quality["env_cfg"])
    filename = Path(quality["layout_file"]).name
    expected = quality["layout_sha256"]
    candidates = []
    for root in roots:
        root = Path(root)
        seed = int(quality["layout_seed"])
        candidates += [root / config / str(seed + 50) / filename, root / config / str(seed) / filename]
        candidates += [root / filename]
    for path in candidates:
        if path.is_file() and digest(path) == expected:
            return json.loads(path.read_text(encoding="utf-8"))
    raise SystemExit(f"Recorded layout missing or hash mismatch: {config}/{filename} ({expected})")


def rows(part, round_, layouts=()):
    part = Path(part)
    saved = part / META
    cached = []
    if saved.is_file():
        hashes = json.loads((part / "sha256.json").read_text(encoding="utf-8"))
        if hashes.get(META) != digest(saved):
            raise SystemExit(f"Index checksum mismatch: {saved}")
        cached = [json.loads(line) for line in saved.read_text(encoding="utf-8").splitlines() if line.strip()]
        if all(row["round"] == round_ for row in cached):
            if layouts:
                for row in cached:
                    _layout(row, layouts)
            return cached
    qualities = json.loads((part / "collection_quality.json").read_text(encoding="utf-8"))
    result = []
    for index, quality in enumerate(qualities):
        layout = _layout(quality, layouts) if layouts else None
        if round_.endswith("-r2"):
            levels = dict(spatial=1, scene=0, object=2, camera=0, language=1)
        elif layout is not None:
            levels = layout["Generalization"]["levels"]
        else:
            raise SystemExit(f"Layout roots required to build {round_}; no verified index is available")
        objects = {}
        for label, value in quality["objects"].items():
            category, instance = value[:2]
            objects[label] = [category, instance, *source(category)]
        licenses = sorted({v[3] for v in objects.values()})
        generalization = dict(layout.get("Generalization", {})) if layout else {}
        generalization["scene"] = quality["env_cfg"]
        result.append(
            dict(
                episode_index=index,
                round=round_,
                env_cfg=quality["env_cfg"],
                config_name=quality.get("config_name", quality["env_cfg"]),
                layout_seed=quality["layout_seed"],
                layout_id=quality["layout_id"],
                layout_file=quality["layout_file"],
                layout_sha256=quality["layout_sha256"],
                instruction=quality["instruction"],
                levels=levels,
                generalization=generalization,
                objects=objects,
                licenses=licenses,
                commercial=commercial(licenses),
            )
        )
    return result


def write_rows(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in data), encoding="utf-8")
    temp.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    part = sub.add_parser("part")
    part.add_argument("--dataset", type=Path, required=True)
    part.add_argument("--round", required=True)
    part.add_argument("--layouts", type=Path, nargs="+", required=True)
    index = sub.add_parser("index")
    index.add_argument("--part", action="append", required=True, help="name=directory=round")
    index.add_argument("--out", type=Path, required=True)
    index.add_argument("--commercial", type=Path)
    args = parser.parse_args(argv)
    if args.command == "part":
        data = rows(args.dataset, args.round, args.layouts)
        write_rows(args.dataset / META, data)
        hashes_path = args.dataset / "sha256.json"
        hashes = json.loads(hashes_path.read_text(encoding="utf-8"))
        hashes[META] = digest(args.dataset / META)
        temp = hashes_path.with_name(hashes_path.name + ".tmp")
        temp.write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")
        temp.replace(hashes_path)
    else:
        data = []
        for entry in args.part:
            name, path, round_ = entry.split("=", 2)
            data += [dict(row, part=name) for row in rows(path, round_)]
        write_rows(args.out, data)
        if args.commercial:
            write_rows(args.commercial, [row for row in data if row["commercial"]])


if __name__ == "__main__":
    main()
