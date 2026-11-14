"""Native callback ledger and read-only cup/hand measurements for phase gates."""

import gzip
import json
from pathlib import Path, PurePosixPath

import numpy as np

from scripts.g1d.dexterous_contacts import build_finger_links, finger_contacts

DIGITS = ["thumb", "index", "middle", "ring", "little"]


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
        self.last_step, self.rows = None, None
        self.log = gzip.open(Path(output) / "native_grasp_measurements.jsonl.gz", "wt", compresslevel=1)

    def sample(self):
        step = int(self.expert.env.take_action_cnt[0])
        if self.last_step == step:
            return self.rows
        contacts = self.contacts.sample()
        rows = {}
        for label, side, arm in zip(self.expert.objects, ["left", "right"], self.expert.arms):
            centre, rotation, _, bottom, _ = self.expert.object(label)
            point, hand_rotation = arm.pose()
            digits = sorted(
                finger_contacts(self.contacts.active, self.paths[label], side, self.robot_root, self.mapping)
            )
            rows[label] = dict(
                cup_centre_world=centre.tolist(),
                tcp_world=arm.grasp_point().tolist(),
                fingers=digits,
                sensor_error=contacts["sensor_error"],
                height=float(bottom - self.table),
                relative=hand_rotation.inv().apply(centre - point).tolist(),
                upright_deg=float(np.degrees(np.arccos(np.clip(rotation.apply([0, 0, 1])[2], -1, 1)))),
            )
        self.log.write(json.dumps(dict(step=step, measurements=rows, native_callbacks=contacts)) + "\n")
        self.log.flush()
        self.last_step, self.rows = step, rows
        return rows

    def close(self):
        self.contacts.close()
        self.log.close()
