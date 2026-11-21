"""Assemble the current school reconstruction from its published source snapshot.

The former procedural room is retained in legacy_build_scene.py for history.
It must not silently replace the published four-panel reconstruction.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent


def build(output=None, check=False):
    manifest = json.loads((ROOT / "source_snapshot/manifest.json").read_text())
    source = ROOT / manifest["source_snapshot"]
    expected = manifest["sha256"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
        raise ValueError("Current source snapshot is missing, corrupt or an unmaterialized Git LFS pointer")
    output = Path(output) if output else ROOT / "real_scene4.usd"
    if check:
        if hashlib.sha256(output.read_bytes()).hexdigest() != expected:
            raise ValueError("Default school scene differs from the published reconstruction")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + ".tmp")
        shutil.copyfile(source, temporary)
        temporary.replace(output)
    return dict(sha256=expected, panels=manifest["panels"], output=str(output), source_verified=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.check)))
