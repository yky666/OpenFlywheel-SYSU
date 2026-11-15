"""Map native contact actors to physical finger groups on registered hands.

This identifies contact provenance only. It does not establish grasp stability,
force/collision acceptance, task success, or standard QA.
"""

from pathlib import PurePosixPath
import xml.etree.ElementTree as ET

FINGERS = {"thumb", "index", "middle", "ring", "little", "pinky"}


def build_finger_links(urdf_text, vendor_hand_bodies):
    root = ET.fromstring(urdf_text)
    colliding = {link.get("name") for link in root.findall("link") if link.findall("collision")}
    mapping = {}
    for side, bodies in vendor_hand_bodies.items():
        mapping[side] = {}
        for link in set(bodies) & colliding:
            # Digit names precede phalanx names in registered hand links:
            # index_finger_middle is the index digit's middle phalanx.
            finger = next((part for part in link.lower().split("_") if part in FINGERS), None)
            if finger is not None:
                mapping[side][link] = "little" if finger == "pinky" else finger
    return mapping


def finger_contacts(active, target_actor, side, robot_root, finger_links):
    """Only an actual target/robot contact pair contributes a distinct digit."""
    result = set()
    prefix = robot_root.rstrip("/") + "/"
    for contact in active.values():
        first, second = contact["actor0"], contact["actor1"]
        if target_actor not in (first, second):
            continue
        other = second if first == target_actor else first
        if not other.startswith(prefix):
            continue
        relative = PurePosixPath(other[len(prefix) :])
        link = relative.parts[0] if relative.parts else ""
        finger = finger_links[side].get(link)
        if finger:
            result.add(finger)
    return result
