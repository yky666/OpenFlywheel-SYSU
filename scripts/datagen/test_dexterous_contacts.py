"""Contact provenance must not count palms, duplicates, or unrelated robots."""

from scripts.g1d.dexterous_contacts import build_finger_links, finger_contacts


def fixture():
    text = (
        "<robot>"
        + "".join(
            '<link name="' + name + '">' + ("<collision/>" if collision else "") + "</link>"
            for name, collision in [
                ("l_thumb_distal", True),
                ("l_index_distal", True),
                ("l_palm", True),
                ("l_index_tip_sensor_frame", False),
                ("r_thumb_distal", True),
            ]
        )
        + "</robot>"
    )
    return build_finger_links(
        text,
        {
            "left": ["l_thumb_distal", "l_index_distal", "l_palm", "l_index_tip_sensor_frame"],
            "right": ["r_thumb_distal"],
        },
    )


def test_two_points_on_one_finger_do_not_become_two_digits():
    rows = {i: {"actor0": "/cap", "actor1": "/robot/l_thumb_distal"} for i in range(2)}
    assert finger_contacts(rows, "/cap", "left", "/robot", fixture()) == {"thumb"}


def test_only_target_and_correct_robot_hand_are_counted():
    rows = {
        0: {"actor0": "/cap", "actor1": "/robot/l_thumb_distal"},
        1: {"actor0": "/cap", "actor1": "/robot/l_index_distal"},
        2: {"actor0": "/bottle", "actor1": "/robot/r_thumb_distal"},
        3: {"actor0": "/cap", "actor1": "/other_robot/l_index_distal"},
    }
    assert finger_contacts(rows, "/cap", "left", "/robot", fixture()) == {"thumb", "index"}
    assert finger_contacts(rows, "/cap", "right", "/robot", fixture()) == set()


def test_palm_and_geometry_free_query_frames_do_not_count_as_fingers():
    rows = {
        0: {"actor0": "/cap", "actor1": "/robot/l_palm"},
        1: {"actor0": "/cap", "actor1": "/robot/l_index_tip_sensor_frame"},
    }
    assert finger_contacts(rows, "/cap", "left", "/robot", fixture()) == set()
