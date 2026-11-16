"""Distinct measured digits and source geometry are required for screw credit."""

from unittest.mock import patch

import numpy as np
import pytest

from scripts.g1d.unscrew_runtime import dexterous_evidence as evidence


class Geometry:
    def pad_geometry(self, positions):
        gap = positions[0]
        return np.array([[0.0, 0.0, 0.0], [gap, 0.0, 0.0]]), np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]])


@pytest.fixture
def registered():
    links = {side: {side + "_thumb": "thumb", side + "_index": "index"} for side in ["left", "right"]}
    contract = {"hands": {"right": {"joints": ["joint0", "joint1"]}}}
    with patch.object(
        evidence, "registered_hand", return_value=(contract, links, {"right": Geometry()}, {"urdf": "a"})
    ):
        yield evidence.source_evidence("g1d_wuji_hand2_2")


def test_distinct_digits_and_assigned_hands_required(registered):
    pairs = [("left_thumb", "bottle"), ("left_thumb", "bottle"), ("right_thumb", "cap"), ("right_index", "cap")]
    assert evidence.role_contacts(pairs, registered) == {"bottle": False, "cap": True}
    pairs.append(("left_index", "bottle"))
    assert evidence.role_contacts(pairs, registered) == {"bottle": True, "cap": True}
    assert evidence.role_contacts([(a.replace("right", "left"), b) for a, b in pairs], registered)["cap"] is False


def test_full_measured_opening_instead_of_mean_joint_angle(registered):
    assert evidence.measured_open([0.06, 1.0], registered, 0.043)
    assert not evidence.measured_open([0.02, -1.0], registered, 0.043)
    with pytest.raises(ValueError):
        evidence.measured_open([float("nan"), 0.0], registered, 0.043)
    with pytest.raises(ValueError):
        evidence.measured_open([0.06], registered, 0.043)


def test_source_drift_rejected_and_evidence_cannot_mutate_registry(registered):
    registered["source_sha256"]["urdf"] = "changed"
    with pytest.raises(ValueError, match="source geometry"):
        evidence.role_contacts([], registered)
    assert evidence.source_evidence("g1d_wuji_hand2_2")["source_sha256"] == {"urdf": "a"}
