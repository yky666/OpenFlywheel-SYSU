"""Freeze registered body geometry and source scene priors for one cloth run."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from scripts.g1d.unscrew_runtime.robot import source_geometry


def prepare(scene, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    directory = Path(__file__).parent
    profile = json.loads((directory / "scene_priors.json").read_text())[scene]
    geometry = source_geometry(SimpleNamespace(asset_name="g1d_aurora_lite_ws"))
    positions = {joint.get("name"): 0.0 for joint in geometry.root.findall("joint") if joint.get("type") != "fixed"}
    poses = geometry.poses(positions, [0, 0, 0, 1, 0, 0, 0])
    entries, grouped, tips = [], defaultdict(list), []
    for body, index, vertices, equations in geometry.colliders:
        entries.append(dict(body=body, vertices=vertices.tolist()))
        if "_aurora_" in body:
            grouped[body].append(dict(vertices=vertices.tolist(), source_collider_index=index))
        if body.endswith("_gel_link"):
            side = body.split("_")[0]
            transform = np.linalg.inv(poses[side + "_aurora_mount_link"]) @ poses[body]
            mounted = vertices @ transform[:3, :3].T + transform[:3, 3]
            tips.append(float(mounted[:, 0].max() - 0.146276923397))
    profile["finger_tip_offset_m"] = min(tips)
    (output / "scene_profile.json").write_text(json.dumps(profile, indent=2))
    (output / "robot_collision_inputs.json").write_text(json.dumps(entries))
    (output / "robot_gpu_gripper_parts.json").write_text(
        json.dumps([dict(body=body, parts=parts) for body, parts in grouped.items()])
    )
    (output / "midline_workspace.json").write_bytes((directory / "seed_bank.json").read_bytes())
    binding = dict(
        robot_asset="g1d_aurora_lite_ws",
        urdf_sha256=hashlib.sha256(geometry.urdf.read_bytes()).hexdigest(),
        urdf=str(geometry.urdf.resolve()),
        scene=scene,
        gripper_collider_bodies=len(grouped),
        source_profile_sha256=hashlib.sha256((directory / "scene_priors.json").read_bytes()).hexdigest(),
        source_seed_sha256=hashlib.sha256((directory / "seed_bank.json").read_bytes()).hexdigest(),
    )
    (output / "asset_binding.json").write_text(json.dumps(binding, indent=2))
    return binding


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.scene, args.out)))
