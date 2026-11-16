"""The school floor uses a distinct original USD path, with unchanged support limits."""

import unittest

from scripts.g1d.unscrew_runtime.tabletop_room_clearance import original_floor_path


class OriginalFloorIdentityTests(unittest.TestCase):
    def test_registered_school_floor_is_recognized(self):
        path = "/World/envs/env_0/Rooms/real_scene4/real_scene4_0_3/Background/Floor"
        self.assertTrue(original_floor_path(path, "real_scene4_school"))
        self.assertFalse(original_floor_path(path, "real_scene1_office"))

    def test_table_and_foreign_floor_names_are_not_support_exceptions(self):
        self.assertFalse(original_floor_path("/World/props/Background/Floor", "real_scene4_school"))
        self.assertFalse(original_floor_path("/World/Rooms/real_scene4/Table/Colliders/top", "real_scene4_school"))
        self.assertTrue(
            original_floor_path("/World/Rooms/real_scene1/Background/Colliders/floor", "real_scene1_office")
        )


def test_recovered_school_floor_identity_requires_the_registered_scene_and_exact_floor():
    root = "/World/envs/env_0/Rooms/real_scene4_preview_recovered/real_scene4_preview_recovered_0_3/Background/"
    assert original_floor_path(root + "Floor", "real_scene4_school")
    assert not original_floor_path(root + "Floor", "real_scene1_office")
    assert not original_floor_path(root + "Table", "real_scene4_school")
    assert not original_floor_path(
        root.replace("real_scene4_preview_recovered/", "unregistered_room/") + "Floor", "real_scene4_school"
    )
