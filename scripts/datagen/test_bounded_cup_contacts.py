from types import SimpleNamespace
import unittest

from scripts.g1d.bounded_cup_expert import Safety


class CupRoleContactTests(unittest.TestCase):
    def observer(self, contacts):
        observer = Safety.__new__(Safety)
        observer.assignment = {"source_cup": "left", "target_cup": "right"}
        observer.contact_paths = {"source_cup": "/source", "target_cup": "/target"}
        observer.finger_prefixes = {
            side: tuple(f"{side}_dex1_finger_link_{index}" for index in (1, 2)) for side in ("left", "right")
        }
        observer.contacts = SimpleNamespace(
            phone_path="/source",
            box_path="/target",
            active={i: dict(actor0=link, actor1=body) for i, (link, body) in enumerate(contacts)},
        )
        return observer

    def test_two_fingers_must_belong_to_assigned_hand_and_body(self):
        observer = self.observer(
            [("/left_dex1_finger_link_1_tip", "/source"), ("/right_dex1_finger_link_2_tip", "/source")]
        )
        self.assertFalse(observer.held("source_cup"))
        observer = self.observer(
            [("/left_dex1_finger_link_1_tip", "/source"), ("/left_dex1_finger_link_2_tip", "/target")]
        )
        self.assertFalse(observer.held("source_cup"))

    def test_distinct_real_bilateral_contacts_pass_both_roles(self):
        observer = self.observer(
            [
                (f"/{side}_dex1_finger_link_{index}_tip", body)
                for side, body in [("left", "/source"), ("right", "/target")]
                for index in [1, 2]
            ]
        )
        self.assertTrue(observer.held("source_cup"))
        self.assertTrue(observer.held("target_cup"))

    def test_release_of_one_finger_invalidates_hold(self):
        observer = self.observer([("/left_dex1_finger_link_1_tip", "/source")])
        self.assertFalse(observer.held("source_cup"))
