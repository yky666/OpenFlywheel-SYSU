"""Preserve authored Room collision shapes without adding a duplicate Xform root."""


def needs_root_collision(root_is_geometry, authored_child_enabled):
    if root_is_geometry:
        return True
    return not any(enabled is None or bool(enabled) for enabled in authored_child_enabled)
