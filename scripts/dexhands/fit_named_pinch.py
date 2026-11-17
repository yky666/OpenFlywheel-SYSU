"""Fit legal joint poses to opposing collision-pad surfaces; CPU only."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
import trimesh

from scripts.dexhands import block_pattern_demo as bp
from scripts.dexhands.contact_geometry import pad_contacts
from scripts.dexhands.kinematics import fk, origin_transform, rotation, vector
from scripts.g1d import scripted_demo as sd

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--model", type=Path, default=ROOT / "Assets/Robots/g1d_sharpa_wave")
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
if args.output.exists():
    raise FileExistsError(args.output)
path = args.model
root = ET.parse(path / "robot.urdf").getroot()
model = json.loads((path / "model_contract.json").read_text())
result = {
    "urdf_sha256": hashlib.sha256((path / "robot.urdf").read_bytes()).hexdigest(),
    "source_fitter_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "collision_sha256": {},
    "hands": {},
}
for side in ["left", "right"]:
    hand = model["hands"][side]
    original = bp.PINCHES["g1d_sharpa_wave"]
    robot = SimpleNamespace(
        robot_file=str(path),
        config_key=side,
        ee_link_name=original.ee if side == "left" else original.ee.replace("left_", "right_"),
        hand_limits=lambda: np.array(
            [[hand["limits"][n]["lower"], hand["limits"][n]["upper"]] for n in hand["joints"]]
        ),
    )
    geo = bp.geometry(robot, original)
    contacts = pad_contacts(robot, original)
    poses = []
    for pose in (original.closed, original.open):
        q = list(pose)
        q[9:13] = q[13:17]
        poses.append(tuple(q))
    pinch = original._replace(closed=poses[0], open=poses[1])
    closed, opened = bp.pinch_joints(robot, pinch)
    reference = closed + 0.6 * (opened - closed)
    fitted = fk(root, dict(zip(hand["joints"], reference)))
    inv = np.linalg.inv(fitted[robot.ee_link_name])
    points = [(inv @ fitted[tip] @ np.r_[offset, 1])[:3] for tip, offset in contacts[:2]]
    centre = (points[0] + points[1]) / 2
    axis = geo.frame.as_matrix()[:, 1]
    if (points[1] - points[0]) @ axis < 0:
        axis = -axis
    normals = []
    for (tip, point), link in zip(contacts[:2], model["tactile"][side]["frames"]):
        collision = root.find(f"link[@name='{link}']/collision")
        mesh = trimesh.load(path / collision.find("geometry/mesh").get("filename"), force="mesh", process=False)
        local = (
            np.linalg.inv(fitted[link] @ origin_transform(collision.find("origin"))) @ fitted[tip] @ np.r_[point, 1]
        )[:3]
        indices = np.argsort(np.linalg.norm(mesh.triangles_center - local, axis=1))[:12]
        normal = mesh.face_normals[indices].mean(axis=0)
        normal /= np.linalg.norm(normal)
        normals.append((link, normal))
    parent_joints = {j.find("child").get("link"): j for j in root.findall("joint")}
    needed = set()
    for name in [tip for tip, _ in contacts[:2]] + [link for link, _ in normals]:
        while name != robot.ee_link_name:
            needed.add(name)
            name = parent_joints[name].find("parent").get("link")
    pending = list(needed)
    ordered = []
    available = {robot.ee_link_name}
    while pending:
        for name in list(pending):
            joint = parent_joints[name]
            parent = joint.find("parent").get("link")
            if parent not in available:
                continue
            fixed = joint.get("type") == "fixed"
            ordered.append(
                (
                    parent,
                    name,
                    origin_transform(joint.find("origin")),
                    None if fixed else vector(joint.find("axis").get("xyz")),
                    None if fixed else hand["joints"].index(joint.get("name")),
                )
            )
            available.add(name)
            pending.remove(name)

    def measurements(q):
        transforms = {robot.ee_link_name: np.eye(4)}
        for parent, name, origin, joint_axis, index in ordered:
            transform = transforms[parent] @ origin
            if joint_axis is not None:
                motion = np.eye(4)
                motion[:3, :3] = rotation(joint_axis, q[index])
                transform = transform @ motion
            transforms[name] = transform
        ps = [(transforms[tip] @ np.r_[offset, 1])[:3] for tip, offset in contacts[:2]]
        ns = [transforms[link][:3, :3] @ normal for link, normal in normals]
        return ps, ns

    np.testing.assert_allclose(measurements(reference)[0], points, atol=1e-10)
    widths = [0.024, 0.045]
    limits = robot.hand_limits()[:9] + [0.015, -0.015]

    def unpack(x):
        qs = []
        for values in x.reshape(2, 9):
            q = reference.copy()
            q[:9] = values
            qs.append(q)
        return qs

    def error(x):
        pairs = [measurements(q) for q in unpack(x)]
        centres = [(ps[0] + ps[1]) / 2 for ps, ns in pairs]
        pieces = []
        for width, (ps, ns) in zip(widths, pairs):
            pieces.extend([ps[1] - ps[0] - width * ns[0], 0.04 * (ns[0] + ns[1])])
        pieces.extend(
            [
                0.04 * (pairs[0][1][0] - pairs[1][1][0]),
                0.02 * (centres[0] - centres[1]),
                0.02 * (centres[0] - centre),
                0.003 * (pairs[0][1][0] - axis),
                0.0002 * (x - np.tile(reference[:9], 2)),
            ]
        )
        return np.concatenate(pieces)

    lower, upper = np.tile(limits[:, 0], 2), np.tile(limits[:, 1], 2)
    seeds = [
        np.r_[closed[:9], opened[:9]],
        np.tile(reference[:9], 2),
        np.r_[(closed + 0.4 * (opened - closed))[:9], (closed + 0.85 * (opened - closed))[:9]],
    ]
    candidates = [
        least_squares(error, np.clip(seed, lower, upper), bounds=(lower, upper), max_nfev=260, xtol=1e-8)
        for seed in seeds
    ]
    best = min(candidates, key=lambda f: f.cost)
    fitted_poses = unpack(best.x)
    pairs = [measurements(q) for q in fitted_poses]
    axis = pairs[0][1][0] + pairs[1][1][0]
    axis /= np.linalg.norm(axis)
    fits = []
    for width, (ps, ns) in zip(widths, pairs):
        info = {
            "width_m": width,
            "actual_width_m": float((ps[1] - ps[0]) @ axis),
            "position_error_m": float(np.linalg.norm(ps[1] - ps[0] - width * axis)),
            "thumb_opposition": float(ns[0] @ axis),
            "index_opposition": float(-ns[1] @ axis),
        }
        print(side, "FIT", info, flush=True)
        fits.append(info)
    frame_axis = axis if axis @ geo.frame.as_matrix()[:, 1] >= 0 else -axis
    approach = geo.frame.as_matrix()[:, 0]
    approach -= (approach @ frame_axis) * frame_axis
    approach /= np.linalg.norm(approach)
    base_frame = Rotation.from_matrix(np.c_[approach, frame_axis, np.cross(approach, frame_axis)])
    children = {}
    for joint in root.findall("joint"):
        children.setdefault(joint.find("parent").get("link"), []).append(joint.find("child").get("link"))
    descendants = {robot.ee_link_name}
    todo = [robot.ee_link_name]
    while todo:
        for child in children.get(todo.pop(), []):
            descendants.add(child)
            todo.append(child)
    meshes = []
    for link in root.findall("link"):
        if link.get("name") not in descendants:
            continue
        for collision in link.findall("collision"):
            geometry = collision.find("geometry/mesh")
            if geometry is not None:
                result["collision_sha256"][geometry.get("filename")] = hashlib.sha256(
                    (path / geometry.get("filename")).read_bytes()
                ).hexdigest()
                mesh = trimesh.load(path / geometry.get("filename"), force="mesh", process=False)
                vertices = np.unique(mesh.vertices, axis=0) * vector(geometry.get("scale"), (1, 1, 1))
                local = (origin_transform(collision.find("origin")) @ np.c_[vertices, np.ones(len(vertices))].T).T
                meshes.append((link.get("name"), local))
    clouds = []
    for g in [0, 0.25, 0.5, 0.75, 1]:
        q = fitted_poses[0] + g * (fitted_poses[1] - fitted_poses[0])
        transforms = fk(root, dict(zip(hand["joints"], q)))
        inv = np.linalg.inv(transforms[robot.ee_link_name])
        ps, ns = measurements(q)
        c = (ps[0] + ps[1]) / 2
        cloud = np.concatenate([(inv @ transforms[name] @ local.T).T[:, :3] for name, local in meshes])
        clouds.append(cloud - c)
    rolls = []
    for degree in range(-180, 181, 5):
        frame = Rotation.from_rotvec(frame_axis * np.radians(degree)) * base_frame
        vertical = (sd.TOP_ROT * frame.inv()).as_matrix()[2]
        low = max(float(-np.min(cloud @ vertical)) for cloud in clouds)
        rolls.append((low, degree))
    low, degree = min(rolls)
    frame = Rotation.from_rotvec(frame_axis * np.radians(degree)) * base_frame
    midpoint = sum(sum(measurements(q)[0]) / 2 for q in fitted_poses) / 2
    result["hands"][side] = {
        "closed": fitted_poses[0].tolist(),
        "open": fitted_poses[1].tolist(),
        "frame_matrix": frame.as_matrix().tolist(),
        "pinch_point": midpoint.tolist(),
        "frame_roll_deg": degree,
        "hand_low_m": low,
        "fits": fits,
        "contact_offsets": [[name, offset.tolist()] for name, offset in contacts],
        "contact_normals": [[name, normal.tolist()] for name, normal in normals],
    }
    print(side, "CLEARANCE", sorted(rolls)[:5], flush=True)
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(result, indent=2) + "\n")
print("FIT_SAVED", flush=True)
