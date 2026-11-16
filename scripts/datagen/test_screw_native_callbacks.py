"""CPU callback evidence must retain forbidden contacts and actual impulses."""

import numpy as np
import pytest

from scripts.g1d.unscrew_runtime.contact import callback_measurements


def contact(a, b, impulse, event="persists"):
    return dict(actor0=a, actor1=b, impulses=[impulse], event=event)


def reduce(rows):
    active = {str(i): row for i, row in enumerate(rows) if row["event"] != "lost"}
    return callback_measurements(
        [dict(contacts=rows)], active, ["/robot/thumb", "/robot/palm"], ["/bottle", "/cap"], {"thumb"}
    )


def test_real_support_impulse_verifies_reporting_without_grasp_credit():
    pairs, seen, forbidden, _, maximum = reduce([contact("/bottle", "/table", [0, 0, 0.0002])])
    assert seen and not pairs and forbidden == 0 and maximum == 0.0002


def test_finger_contact_does_not_hide_palm_collision():
    rows = [contact("/robot/thumb", "/cap", [0.001, 0, 0]), contact("/robot/palm", "/bottle", [0, 0.002, 0])]
    pairs, seen, forbidden, culprit, _ = reduce(rows)
    assert pairs == {("/robot/thumb", "/cap"): 0.001}
    assert seen and forbidden == 0.002 and culprit == "/robot/palm"


def test_lost_and_zero_impulse_contacts_cannot_verify_or_credit_grip():
    rows = [contact("/robot/thumb", "/cap", [0.001, 0, 0], "lost"), contact("/bottle", "/table", [0, 0, 0])]
    pairs, seen, forbidden, _, maximum = reduce(rows)
    assert not pairs and not seen and forbidden == maximum == 0


def test_nonfinite_native_impulses_fail_closed():
    with pytest.raises(ValueError, match="Nonfinite"):
        reduce([contact("/robot/thumb", "/cap", [np.nan, 0, 0])])
