"""Native callback ledger and read-only cup/hand measurements for phase gates."""

import copy
import gzip
import json
from pathlib import Path, PurePosixPath

import numpy as np

from scripts.g1d.dexterous_contacts import build_finger_links, finger_contacts

DIGITS = ["thumb", "index", "middle", "ring", "little"]


def cup_forbidden_impulse(batches, robot_paths, baseline, intended_pairs, intended_colliders=()):
    """Original native forbidden-contact rule with both assigned finger/cup pairs."""
    from scripts.datagen.original_phone_contacts import forbidden_impulse

    filtered = [
        dict(
            batch,
            contacts=[
                row
                for row in batch["contacts"]
                if tuple(sorted((row["actor0"], row["actor1"]))) not in intended_pairs
                and (row["actor0"], row["collider1"]) not in intended_colliders
                and (row["actor1"], row["collider0"]) not in intended_colliders
            ],
        )
        for batch in batches
    ]
    identity = dict(robot_paths=robot_paths, phone_path="/no_single_target", finger_groups={})
    return forbidden_impulse(filtered, identity, baseline)


class GraspTelemetry:
    def __init__(self, expert, output):
        from scripts.datagen.original_phone_contacts import NativeContacts

        self.expert = expert
        lm = expert.layout
        self.paths = {
            label: lm.get_scene_object(0, lm.get_instance_name(0, label)).usd_prim_path for label in expert.objects
        }
        self.contacts = NativeContacts(expert.env, self.paths["source_cup"], self.paths["target_cup"], "/no_cradle")
        root = Path(__file__).resolve().parents[3] / "Assets/Robots" / expert.model
        dynamics = json.loads((root / "vendor_dynamics.json").read_text())
        self.mapping = build_finger_links(
            (root / "robot.urdf").read_text(), {side: data["rigid_bodies"] for side, data in dynamics.items()}
        )
        self.robot_root = str(PurePosixPath(self.contacts.robot_paths[0]).parent)
        if not all(path.startswith(self.robot_root + "/") for path in self.contacts.robot_paths):
            raise ValueError("Native robot contact actors do not share the expected root")
        self.table = float(lm.table_info[0]["height"])
        self.baseline = None
        self.intended_pairs = {
            tuple(sorted((self.robot_root + "/" + link, self.paths[label])))
            for side, label in zip(["left", "right"], expert.objects)
            for link, digit in self.mapping[side].items()
            if digit in set(getattr(expert, "case", {}).get("grasp_contact_groups", {}).get(label, ["thumb", "index"]))
        }
        self.max_forbidden_impulse = 0.0
        self.last_step, self.rows = None, None
        self.log = gzip.open(Path(output) / "native_grasp_measurements.jsonl.gz", "wt", compresslevel=1)

    def sample(self):
        step = int(self.expert.env.take_action_cnt[0])
        if self.last_step == step:
            return self.rows
        contacts = self.contacts.sample()
        active = self.contacts.active
        if getattr(self.expert, "require_loaded_contacts", False):
            from scripts.dexhands.bench.prop_probe import loaded_screw_contacts

            active = loaded_screw_contacts(active, contacts["batches"])
        rows = {}
        for label, side, arm in zip(self.expert.objects, ["left", "right"], self.expert.arms):
            centre, rotation, _, bottom, _ = self.expert.object(label)
            point, hand_rotation = arm.pose()
            digits = sorted(finger_contacts(active, self.paths[label], side, self.robot_root, self.mapping))
            rows[label] = dict(
                cup_centre_world=centre.tolist(),
                object_rotation_xyzw=rotation.as_quat().tolist(),
                tcp_world=arm.grasp_point().tolist(),
                fingers=digits,
                contact_fingers=sorted(
                    finger_contacts(self.contacts.active, self.paths[label], side, self.robot_root, self.mapping)
                ),
                sensor_error=contacts["sensor_error"],
                height=float(bottom - self.table),
                relative=hand_rotation.inv().apply(centre - point).tolist(),
                upright_deg=float(np.degrees(np.arccos(np.clip(rotation.apply([0, 0, 1])[2], -1, 1)))),
            )
        self.log.write(json.dumps(dict(step=step, measurements=rows, native_callbacks=contacts)) + "\n")
        self.log.flush()
        self.last_step, self.rows = step, rows
        from scripts.dexhands.bench.grasp_gate import GraspFailure

        if contacts["sensor_error"]:
            raise GraspFailure("native_contact_sensor_unavailable")
        if self.baseline is None:
            self.baseline = copy.deepcopy(self.contacts.active)
        impulse, pair = cup_forbidden_impulse(
            contacts["batches"], self.contacts.robot_paths, self.baseline, self.intended_pairs
        )
        self.max_forbidden_impulse = max(self.max_forbidden_impulse, impulse)
        if impulse > 1e-6:
            raise GraspFailure("forbidden_native_cup_contact: " + str(pair))
        return rows

    def close(self):
        self.contacts.close()
        self.log.close()
