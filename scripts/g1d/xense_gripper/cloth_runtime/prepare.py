"""Freeze registered body geometry and source scene priors for one cloth run."""

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from scripts.g1d.unscrew_runtime.robot import source_geometry

from . import model


def prepare(scene, output, robot_asset="g1d_aurora_lite_ws"):
    os.environ["CLOTH_ROBOT_ASSET"] = robot_asset
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    directory = Path(__file__).parent
    profile = json.loads((directory / "scene_priors.json").read_text())[scene]
    dex1 = profile.pop("dex1_second_corner", {})
    first_clearance = profile.pop("dex1_first_corner_terminal_clearance_m", None)
    if robot_asset == "g1d" and first_clearance is not None:
        profile["first_corner_terminal_clearance_m"] = float(first_clearance)
    if robot_asset == "g1d" and dex1:
        second = profile["second_corner"]
        seeds = {**second["ik_seeds"], **dex1.get("ik_seeds", {})}
        second.update(dex1)
        second["ik_seeds"] = seeds
    geometry = source_geometry(SimpleNamespace(asset_name=robot_asset))
    positions = {joint.get("name"): 0.0 for joint in geometry.root.findall("joint") if joint.get("type") != "fixed"}
    poses = geometry.poses(positions, [0, 0, 0, 1, 0, 0, 0])
    entries, grouped, tips, pad_points = [], defaultdict(list), [], defaultdict(list)
    for body, index, vertices, equations in geometry.colliders:
        entries.append(dict(body=body, vertices=vertices.tolist()))
        if any(body.startswith(model.prefix(side)) for side in ("left", "right")):
            grouped[body].append(dict(vertices=vertices.tolist(), source_collider_index=index))
        if model.is_pad(body):
            side = body.split("_")[0]
            transform = np.linalg.inv(poses[model.mount(side)]) @ poses[body]
            mounted = vertices @ transform[:3, :3].T + transform[:3, 3]
            tips.append(float(mounted[:, 0].max() - model.tcp()))
            pad_points[side].extend(mounted.tolist())
    if robot_asset == "g1d_aurora_lite_ws":
        startup = json.loads((directory / "aurora_startup.json").read_text())
        seeds = startup["first_start_ik_seeds"]
        if set(seeds) != {"left", "right"} or any(
            np.asarray(value).shape != (7,) or not np.isfinite(value).all() for value in seeds.values()
        ):
            raise ValueError("Registered Aurora startup requires finite seven-joint seeds")
        profile["first_tool_pitch_deg"] = startup["first_tool_pitch_deg"]
        profile["first_start_ik_seeds"] = seeds
    profile["robot_asset"] = robot_asset
    profile["robot_identity"] = robot_asset
    profile["finger_tip_offset_m"] = min(tips)
    profile["pad_roi_hand_m"] = {
        side: [
            float(np.asarray(points)[:, 0].min()),
            float(np.asarray(points)[:, 0].max()),
            float(np.asarray(points)[:, 2].min()),
            float(np.asarray(points)[:, 2].max()),
        ]
        for side, points in pad_points.items()
    }
    (output / "scene_profile.json").write_text(json.dumps(profile, indent=2))
    (output / "robot_collision_inputs.json").write_text(json.dumps(entries))
    (output / "robot_gpu_gripper_parts.json").write_text(
        json.dumps([dict(body=body, parts=parts) for body, parts in grouped.items()])
    )
    (output / "midline_workspace.json").write_bytes((directory / "seed_bank.json").read_bytes())
    binding = dict(
        robot_asset=robot_asset,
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
    parser.add_argument("--robot-asset", choices=["g1d", "g1d_aurora_lite_ws"], default="g1d_aurora_lite_ws")
    args = parser.parse_args()
    print(json.dumps(prepare(args.scene, args.out, args.robot_asset)))
