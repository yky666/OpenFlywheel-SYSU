"""Read-only Git/source and installed-asset comparison for snapshot integrations."""

import argparse
import json
from pathlib import Path
import subprocess


def git_tree(repo, ref):
    raw = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-rz", "--full-tree", ref])
    entries = {}
    for row in raw.split(b"\0"):
        if not row:
            continue
        header, path = row.split(b"\t", 1)
        mode, kind, oid = header.decode().split()
        entries[path.decode()] = dict(mode=mode, kind=kind, oid=oid)
    return entries


def compare(upstream, local):
    return dict(
        identical=sorted(p for p in upstream if upstream[p] == local.get(p)),
        upstream_only=sorted(set(upstream) - set(local)),
        local_only=sorted(set(local) - set(upstream)),
        divergent=sorted(p for p in upstream.keys() & local.keys() if upstream[p] != local[p]),
    )


def actual_geometry(path):
    """A Git LFS pointer is source metadata, never an installed simulation model."""
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        head = stream.read(200)
    return bool(head) and not head.startswith(b"version https://git-lfs.github.com/spec/v1")


def installed_objects(assets):
    root = Path(assets) / "Object"
    records = []
    for path in sorted(root.glob("*/*/*/*")):
        if not path.is_dir() or not path.name.isdigit():
            continue
        geometry = [p for p in path.glob("*.usd*") if actual_geometry(p)]
        records.append(
            dict(
                id=path.relative_to(root).as_posix(),
                geometry=[p.name for p in geometry],
                metadata=(path / "metadata.json").is_file(),
                description=(path / "description.json").is_file(),
                geometry_bytes=sum(p.stat().st_size for p in geometry),
            )
        )
    return records


def inventory(repo, upstream_ref, local_refs, assets=None):
    upstream = git_tree(repo, upstream_ref)
    result = dict(
        schema="openflywheel.integration_inventory.v1",
        upstream=dict(
            ref=upstream_ref,
            commit=subprocess.check_output(["git", "-C", str(repo), "rev-parse", upstream_ref], text=True).strip(),
            files=len(upstream),
        ),
        comparisons={},
    )
    for name, ref in local_refs.items():
        paths = compare(upstream, git_tree(repo, ref))
        result["comparisons"][name] = dict(ref=ref, counts={k: len(v) for k, v in paths.items()}, paths=paths)
    result["upstream"]["objects_with_specs"] = sorted(
        {
            str(Path(p).parent.as_posix()).removeprefix("real2sim/objects/")
            for p in upstream
            if p.startswith("real2sim/objects/") and p.endswith("/spec.json")
        }
    )
    result["upstream"]["scenes"] = sorted(
        {p.split("/")[2] for p in upstream if p.startswith("real2sim/scenes/") and len(p.split("/")) > 3}
    )
    result["upstream"]["known_missing_references"] = [
        dict(path=p, present=p in upstream)
        for p in (
            "scripts/datagen/pick_anything_v2_index.py",
            "asset_client.py",
            "BanzhiFlywheelWeb",
        )
    ]
    if assets:
        result["installed_objects"] = installed_objects(assets)
        rooms = Path(assets) / "Room"
        result["installed_rooms"] = [
            dict(id=p.name, usd=[q.name for q in p.glob("*.usd*") if actual_geometry(q)])
            for p in sorted(rooms.iterdir())
            if p.is_dir()
        ]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--upstream-ref", default="openflywheel/main")
    parser.add_argument("--compare", action="append", default=[], metavar="NAME=REF")
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    refs = dict(item.split("=", 1) for item in args.compare) or dict(current="HEAD")
    result = inventory(args.repo, args.upstream_ref, refs, args.assets)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: row["counts"] for name, row in result["comparisons"].items()}))


if __name__ == "__main__":
    main()
