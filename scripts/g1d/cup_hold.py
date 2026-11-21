"""Object-specific native two-finger holds for the registered airborne cup task."""

import numpy as np
from scipy.spatial.transform import Rotation


def finger_hold(active, object_path, side, robot_paths=None, finger_prefixes=None):
    fingers = set()
    prefixes = finger_prefixes or tuple(f"{side}_dex1_finger_link_{index}" for index in (1, 2))
    for row in active.values():
        if object_path not in (row["actor0"], row["actor1"]):
            continue
        for path in (row["actor0"], row["actor1"]):
            if robot_paths is not None and path not in robot_paths:
                continue
            for index, prefix in enumerate(prefixes, 1):
                leaf = path.split("/")[-1]
                if leaf == prefix or leaf.startswith(prefix + "_"):
                    fingers.add(index)
    return fingers == {1, 2}


def world_bottom(pose, local_bbox):
    pose = np.asarray(pose, dtype=float)
    q = pose[3:]
    return float(
        (Rotation.from_quat(q[[1, 2, 3, 0]]).apply(np.asarray(local_bbox).reshape(-1, 3)) + pose[:3])[:, 2].min()
    )


def has_support_contact(active, object_paths, robot_paths):
    objects, robots = set(object_paths), set(robot_paths)
    for row in active.values():
        first, second = row["actor0"], row["actor1"]
        for obj, other in ((first, second), (second, first)):
            if obj in objects and other not in objects and other not in robots:
                return True
    return False


class NativeCupHold:
    def __init__(self, env, table):
        from scripts.datagen.original_phone_contacts import NativeContacts
        from scripts.g1d.scripted_demo import as_np

        if env.num_envs != 1:
            raise ValueError("Native bimanual cup contact audit requires one environment")
        self.env, self.lm, self.table = env, env.scene_manager.layout_manager, table
        self.paths, self.bboxes = {}, {}
        self.assignment = None
        for label in ("source_cup", "target_cup"):
            name = self.lm.get_instance_name(0, label)
            self.paths[label] = self.lm.get_scene_object(0, name).usd_prim_path
            self.bboxes[label] = as_np(self.lm.get_instance_bbox_vertices(name, 0)).reshape(-1, 3)
        self.contacts = NativeContacts(env, self.paths["source_cup"], self.paths["target_cup"], "/no_cradle")
        self.finger_map = None
        self.finger_prefixes = None
        model = next(r.asset_name for r in env.robot_manager.robot_list if r.type == "target")
        if model == "g1d_aurora_lite_ws":
            self.finger_prefixes = {
                side: tuple(f"{side}_aurora_{pad}_gel_link" for pad in ("positive", "negative"))
                for side in ("left", "right")
            }
        if model in {"g1d_wuji_hand2_2", "g1d_wuji_hand2_1", "g1d_sharpa_wave"}:
            import json
            from pathlib import Path

            from scripts.g1d.dexterous_contacts import build_finger_links

            root = Path(__file__).resolve().parents[2] / "Assets/Robots" / model
            vendor = json.loads((root / "vendor_dynamics.json").read_text())
            self.finger_map = build_finger_links(
                (root / "robot.urdf").read_text(), {side: d["rigid_bodies"] for side, d in vendor.items()}
            )
            self.robot_root = str(Path(self.contacts.robot_paths[0]).parent)
        self.seen_airborne = False
        self.failed = False
        self.failure_reason = None
        self.last_step = None
        self.last_payload = None
        self.last_valid = False

    def update(self):
        from scripts.g1d.scripted_demo import as_np

        step = int(self.env.take_action_cnt[0])
        if self.last_step == step:
            return self.last_valid
        # EvalEnv applies its saved layout after TaskEnv.reset returns. Bind
        # hands only at the first control measurement of the final layout.
        if self.assignment is None:
            self.assignment = {}
            for label in self.paths:
                pos, _ = self.lm.get_instance_pose(0, label=label)
                self.assignment[label] = "left" if float(pos[0]) < 0 else "right"
            if set(self.assignment.values()) != {"left", "right"}:
                raise ValueError("The two registered cups require distinct arms")
        self.table = float(self.lm.table_info[0]["height"])
        self.last_payload = self.contacts.sample()
        if getattr(self, "finger_map", None) is None:
            held = all(
                finger_hold(
                    self.contacts.active,
                    path,
                    self.assignment[label],
                    self.contacts.robot_paths,
                    None if self.finger_prefixes is None else self.finger_prefixes[self.assignment[label]],
                )
                for label, path in self.paths.items()
            )
        else:
            from scripts.g1d.dexterous_contacts import finger_contacts

            groups = [
                finger_contacts(self.contacts.active, path, self.assignment[label], self.robot_root, self.finger_map)
                for label, path in self.paths.items()
            ]
            held = all("thumb" in digits and len(digits) >= 2 for digits in groups)
        airborne = True
        for label in self.paths:
            pos, quat = self.lm.get_instance_pose(0, label=label)
            airborne &= world_bottom(np.r_[as_np(pos), as_np(quat)], self.bboxes[label]) > self.table + 0.01
        valid = bool(held and airborne and self.contacts.error is None)
        support = has_support_contact(self.contacts.active, self.paths.values(), self.contacts.robot_paths)
        # Ten millimetres confirms a lift. Physical support contact identifies
        # recontact after that transition, including during tilted motion.
        failure = bool(self.contacts.error is not None or (self.seen_airborne and (not held or support)))
        if failure and not self.failed:
            self.failure_reason = dict(
                step=step,
                held=bool(held),
                airborne=bool(airborne),
                support_contact=support,
                sensor_error=self.contacts.error,
            )
        self.failed |= failure
        self.seen_airborne |= valid
        if self.failed:
            self.env.success[0], self.env.end_flag[0] = False, True
        self.last_step = step
        self.last_valid = bool(valid and not self.failed)
        return self.last_valid

    def close(self):
        self.contacts.close()
