"""The registered current room alias keeps the unchanged wheel support rule."""

from scripts.g1d.unscrew_runtime.tabletop_room_clearance import original_floor_path


def test_current_school_alias_is_registered_floor():
    path = "/World/envs/env_0/Rooms/real_scene4_roborsr_current/real_scene4_roborsr_current_0_2/Background/Floor"
    assert original_floor_path(path, "real_scene4_school")
    assert not original_floor_path(path, "real_scene1_office")
    assert not original_floor_path(path.replace("/Background/Floor", "/Background/Wall"), "real_scene4_school")
    assert not original_floor_path(
        path.replace("real_scene4_roborsr_current", "unregistered_room"), "real_scene4_school"
    )
