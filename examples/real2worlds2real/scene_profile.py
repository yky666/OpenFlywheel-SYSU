"""Read-only bindings to the five registered platform rooms and their source hashes."""

import hashlib
import json
from pathlib import Path


def load_scene(root, key):
    if key is None:
        return None
    profile = json.loads(
        Path(__file__).with_name("registered_scenes.json").read_text()
    )[key]
    resolved = {}
    for relative, expected in profile["sources_sha256"].items():
        if relative.startswith("scene_inputs/"):
            path = Path(__file__).parent / relative
        elif relative.startswith("worktrees/"):
            path = Path(__file__).with_name("scene_inputs") / Path(relative).name
        else:
            path = root / relative
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Registered scene source changed: " + str(path))
        resolved[str(path)] = expected
    profile["resolved_source_hashes"] = resolved
    profile["room_path"] = str(root / profile["room_asset"])
    return profile
