"""Prop adapters must preserve frame geometry and actual contact identity."""

import numpy as np
import pytest

from scripts.g1d.dexterous_prop_adapter import pinch_contact, released, validate_hand_target, wrist_target


def test_wrist_target_uses_hand_specific_midpoint_and_axis():
    proposal = dict(pinch_axis_hand_frame=[1, 0, 0], pinch_midpoint_hand_frame_m=[0.02, 0.03, -0.1])
    point = np.array([0.2, -0.4, 0.8])
    p, r = wrist_target(proposal, point, [0, 0, 1], [0, 1, 0], [0, 1, 0])
    np.testing.assert_allclose(p + r.apply(proposal["pinch_midpoint_hand_frame_m"]), point)
    np.testing.assert_allclose(r.apply([1, 0, 0]), [0, 0, 1], atol=1e-12)
    with pytest.raises(ValueError):
        wrist_target(proposal, point, [0, 0, 1], [0, 0, 2], [0, 1, 0])


def test_manufacturer_names_order_limits_and_full_vector_are_required():
    proposal = dict(joints=["thumb", "index"], positions_rad=[0.1, 0.2])
    contract = dict(joints=proposal["joints"], limits={n: dict(lower=0, upper=1) for n in proposal["joints"]})
    np.testing.assert_allclose(validate_hand_target(proposal, contract), [0.1, 0.2])
    with pytest.raises(ValueError):
        validate_hand_target(dict(proposal, positions_rad=[0.1]), contract)
    with pytest.raises(ValueError):
        validate_hand_target(dict(proposal, positions_rad=[0.1, 1.1]), contract)
    with pytest.raises(ValueError):
        validate_hand_target(dict(proposal, joints=["index", "thumb"]), contract)


def test_contact_and_release_include_object_and_whole_robot_identity():
    root, target = "/World/robot", "/World/phone"
    links = {"right": {"thumb_body": "thumb", "index_body": "index"}}
    pairs = {0: dict(actor0=target, actor1=root + "/thumb_body"), 1: dict(actor0=root + "/index_body", actor1=target)}
    result = pinch_contact(pairs, target, "right", root, links)
    assert result["native_pinch_contact"] and not result["grasp_validated"]
    assert not released(pairs, target, root)
    palm = {0: dict(actor0=target, actor1=root + "/palm")}
    assert not pinch_contact(palm, target, "right", root, links)["native_pinch_contact"]
    assert not released(palm, target, root)
    assert released(pairs, "/World/folder", root)
