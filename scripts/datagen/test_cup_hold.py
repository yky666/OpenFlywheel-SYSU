"""Reject wrong-hand/one-finger contact and low corners of tilted cups."""

from types import SimpleNamespace
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.cup_hold import NativeCupHold, finger_hold, has_support_contact, world_bottom


class CupHoldTests(unittest.TestCase):
    def held_monitor(self):
        hold = NativeCupHold.__new__(NativeCupHold)
        hold.env = SimpleNamespace(take_action_cnt=[0], success=[False], end_flag=[False])
        hold.paths = dict(source_cup="/cup_a", target_cup="/cup_b")
        hold.assignment = dict(source_cup="left", target_cup="right")
        hold.table = 0.715
        hold.bottoms = {label: 0.7244 for label in hold.paths}
        hold.lm = SimpleNamespace(
            table_info=[dict(height=0.715)],
            get_instance_pose=lambda index, label: (np.array([0, 0, hold.bottoms[label]]), np.array([1, 0, 0, 0])),
        )
        hold.bboxes = {label: np.array([[0, 0, 0], [0.01, 0.01, 0.095]]) for label in hold.paths}
        active = {}
        robots = []
        for label, side in hold.assignment.items():
            for index in (1, 2):
                name = f"/robot/{side}_dex1_finger_link_{index}_tip"
                robots.append(name)
                active[len(active)] = dict(actor0=hold.paths[label], actor1=name)
        hold.contacts = SimpleNamespace(active=active, robot_paths=robots, error=None, sample=lambda: dict(batches=[]))
        hold.finger_map = hold.finger_prefixes = None
        hold.last_step = hold.last_payload = None
        hold.seen_airborne = True
        hold.failed = hold.last_valid = False
        hold.failure_reason = None
        return hold

    def test_small_airborne_dip_preserves_contact_state_and_final_lift_gate(self):
        hold = self.held_monitor()
        self.assertFalse(hold.update())
        self.assertFalse(hold.failed)
        self.assertFalse(hold.env.end_flag[0])
        hold.bottoms = {label: 0.735 for label in hold.paths}
        hold.env.take_action_cnt[0] += 1
        self.assertTrue(hold.update())

    def test_real_support_recontact_and_lost_finger_still_end_episode(self):
        for event in ("support", "lost_finger"):
            hold = self.held_monitor()
            if event == "support":
                hold.contacts.active[4] = dict(actor0="/room/table", actor1="/cup_a")
            else:
                del hold.contacts.active[0]
            self.assertFalse(hold.update())
            self.assertTrue(hold.failed)
            self.assertTrue(hold.env.end_flag[0])

    def test_saved_scene_table_height_is_rebound_before_lift_check(self):
        hold = self.held_monitor()
        hold.table = 0.8
        hold.bottoms = {label: 0.735 for label in hold.paths}
        self.assertTrue(hold.update())
        self.assertEqual(hold.table, 0.715)

    def test_robot_and_other_carried_cup_are_not_support(self):
        active = {0: dict(actor0="/cup_a", actor1="/robot/finger"), 1: dict(actor0="/cup_a", actor1="/cup_b")}
        self.assertFalse(has_support_contact(active, ("/cup_a", "/cup_b"), ("/robot/finger",)))
        active[2] = dict(actor0="/cup_b", actor1="/floor")
        self.assertTrue(has_support_contact(active, ("/cup_a", "/cup_b"), ("/robot/finger",)))

    def test_object_specific_distinct_two_finger_contacts(self):
        def pair(index, side="left", obj="/cup_a"):
            return {"actor0": obj, "actor1": f"/robot/{side}_dex1_finger_link_{index}_tip"}

        active = {0: pair(1), 1: pair(2)}
        self.assertTrue(finger_hold(active, "/cup_a", "left"))
        self.assertFalse(finger_hold(active, "/cup_a", "right"))
        self.assertFalse(finger_hold(active, "/cup_b", "left"))
        self.assertFalse(finger_hold({0: pair(1), 1: pair(2, obj="/cup_b")}, "/cup_a", "left"))
        self.assertFalse(finger_hold({0: pair(1), 1: pair(2, side="right")}, "/cup_a", "left"))

    def test_airborne_requires_lowest_rotated_corner(self):
        points = np.asarray([[x, y, z] for x in (-0.05, 0.05) for y in (-0.05, 0.05) for z in (0, 0.1)])
        q = Rotation.from_euler("y", 60, degrees=True).as_quat()[[3, 0, 1, 2]]
        bottom = world_bottom(np.r_[[0, 0, 0.72], q], points)
        self.assertLess(bottom, 0.68)
        self.assertAlmostEqual(world_bottom([0, 0, 0.72, 1, 0, 0, 0], points), 0.72)
