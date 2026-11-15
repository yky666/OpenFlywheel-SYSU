"""Room root policy preserves geometric roots and existing authored child shapes."""

import pytest

from env.scene_manager.objects.room_collision_policy import needs_root_collision


@pytest.mark.parametrize(
    "geometry,children,expected",
    [
        (True, [], True),
        (True, [True], True),
        (False, [], True),
        (False, [False], True),
        (False, [False, True], False),
        (False, [None], False),
    ],
)
def test_room_root_policy(geometry, children, expected):
    assert needs_root_collision(geometry, iter(children)) is expected


def test_geometric_root_does_not_inspect_or_disable_its_children():
    def unavailable():
        raise AssertionError("A geometric root must retain its own collision")
        yield

    assert needs_root_collision(True, unavailable())
