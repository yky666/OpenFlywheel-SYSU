"""Find pinch references on the source collision meshes rather than empty tip frames."""

import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

from scripts.dexhands.kinematics import fk, origin_transform, vector


def pad_contacts(robot, pinch):
    path = Path(robot.robot_file)
    root = ET.parse(path / "robot.urdf").getroot()
    model = json.loads((path / "model_contract.json").read_text())
    hand = model["hands"][robot.config_key]
    limits = robot.hand_limits()
    closed, opened = [np.clip(np.asarray(q), limits[:, 0], limits[:, 1]) for q in (pinch.closed, pinch.open)]
    transforms = fk(root, dict(zip(hand["joints"], closed + 0.6 * (opened - closed))))
    links = [
        name if robot.config_key == "left" else name.replace("l_", "r_", 1).replace("left_", "right_", 1)
        for name, _ in pinch.tips
    ]
    centre = (transforms[links[0]][:3, 3] + transforms[links[1]][:3, 3]) / 2
    contact_links = model["tactile"][robot.config_key]["frames"]
    if not contact_links:
        # Wuji 2.1 has no sensor pad: retain its physical distal-link collider.
        parents = {j.find("child").get("link"): j.find("parent").get("link") for j in root.findall("joint")}
        contact_links = [parents[tip] for tip in links]
    if len(contact_links) < len(links):
        raise ValueError("Missing physical pinch contact frames")
    references = []
    for tip, contact_link in zip(links, contact_links):
        collision = root.find(f"link[@name='{contact_link}']/collision")
        mesh = collision.find("geometry/mesh")
        vertices = trimesh.load(path / mesh.get("filename"), force="mesh", process=False).vertices.copy()
        vertices *= vector(mesh.get("scale"), (1, 1, 1))
        matrix = np.linalg.inv(transforms[tip]) @ transforms[contact_link] @ origin_transform(collision.find("origin"))
        local = (matrix @ np.c_[vertices, np.ones(len(vertices))].T).T[:, :3]
        local = np.unique(local[np.linalg.norm(local, axis=1) < 0.025], axis=0)
        if not len(local):
            raise ValueError(f"No collision surface near {tip}")
        world = (transforms[tip] @ np.c_[local, np.ones(len(local))].T).T[:, :3]
        nearest = np.argsort(np.linalg.norm(world - centre, axis=1))[:10]
        references.append((tip, local[nearest].mean(axis=0)))
    return references
