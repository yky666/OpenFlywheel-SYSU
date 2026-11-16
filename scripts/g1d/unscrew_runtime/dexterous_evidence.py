"""Source-bound Wuji2.2 finger identities and measured opening evidence."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path

import numpy as np

from scripts.g1d.dexterous_contacts import build_finger_links
from scripts.g1d.hand_pad_geometry import HandPadGeometry


@lru_cache(maxsize=1)
def registered_hand(model):
    if model != "g1d_wuji_hand2_2":
        raise ValueError("Unvalidated screw hand model: " + str(model))
    root = Path(__file__).resolve().parents[3] / "Assets/Robots" / model
    contract = json.loads((root / "model_contract.json").read_text())
    dynamics = json.loads((root / "vendor_dynamics.json").read_text())
    links = build_finger_links(
        (root / "robot.urdf").read_text(), {side: row["rigid_bodies"] for side, row in dynamics.items()}
    )
    geometry = {side: HandPadGeometry(root / "robot.urdf", contract["hands"][side]) for side in ["left", "right"]}
    hashes = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ["robot.urdf", "model_contract.json", "vendor_dynamics.json"]
    }
    for side in geometry:
        hashes.update(geometry[side].pad_mesh_sha256)
    return contract, links, geometry, hashes


def source_evidence(model):
    return {"model": model, "source_sha256": dict(registered_hand(model)[3])}


def validate(evidence):
    contract, links, geometry, hashes = registered_hand(evidence["model"])
    if evidence.get("source_sha256") != hashes:
        raise ValueError("Screw hand evidence differs from registered source geometry")
    return contract, links, geometry


def role_contacts(pairs, evidence):
    _, links, _ = validate(evidence)
    return {
        body: all(
            any(target == body and links[side].get(link.rsplit("/", 1)[-1]) == digit for link, target in pairs)
            for digit in ["thumb", "index"]
        )
        for body, side in [("bottle", "left"), ("cap", "right")]
    }


def measured_open(positions, evidence, minimum_gap_m):
    contract, _, geometry = validate(evidence)
    q = np.asarray(positions, dtype=float)
    if q.shape != (len(contract["hands"]["right"]["joints"]),) or not np.isfinite(q).all():
        raise ValueError("Finite full right-hand measurements required")
    points, normals = geometry["right"].pad_geometry(q)
    difference = points[1] - points[0]
    gap = float(np.linalg.norm(difference))
    if gap <= 1e-9:
        return False
    axis = difference / gap
    aligned = np.sum(normals * np.array([axis, -axis]), axis=1)
    return bool(gap >= minimum_gap_m and np.all(aligned >= np.cos(np.radians(45))))
