"""CPU-only independent audit tests; no simulator or expert trajectory claims."""

import json
import unittest

import numpy as np

from scripts.datagen import original_phone_geometry as shape
from scripts.datagen.plugins.g1d_put_phone_into_the_box import audit as full_audit, audit_contact_geometry as audit


def fixture():
    phone, box = shape.profiles()
    q = [2**-0.5, 0, 0, 2**-0.5]
    bpose = [0.33, -0.37, 0.781, *q]
    initial = dict(
        phone_pose=[0.16, -0.38, 0.7871, 1, 0, 0, 0],
        box_pose=bpose,
        left_arm_joints=[0.0] * 7,
        right_arm_joints=[0.0] * 7,
        robot_root_pose=[0, -0.73, 0.1115, 1, 0, 0, 0],
        physics_time_s=5.0,
    )
    ident = dict(
        phone_path="/World/phone",
        box_path="/World/box",
        cradle_path="/World/cradle",
        robot_paths=[
            "/World/robot0/right_dex1_finger_link_1",
            "/World/robot0/right_dex1_finger_link_2",
            "/World/robot0/right_wrist",
        ],
    )

    def row(a, b, event="found"):
        return dict(
            actor0=a,
            actor1=b,
            collider0=a + "/collision",
            collider1=b + "/collision",
            event=event,
            impulses=[[0, 0, 0.007]],
        )

    start = row(ident["phone_path"], ident["cradle_path"])
    initial_events = dict(
        batches=[dict(callback_id=1, control_step=0, contacts=[start])], callback_end_id=1, sensor_error=None
    )
    finger_rows = [row(ident["phone_path"], p) for p in ident["robot_paths"][:2]]
    events = []
    n = 31
    values = dict(
        phone_pose=[],
        box_pose=[],
        velocities=[],
        right_gripper_open=[],
        finger_positions=[],
        right_grasp_point=[],
        left_arm_joints=[],
        right_arm_joints=[],
        robot_root_pose=[],
        control_step=[],
        physics_time_s=[],
    )
    for i in range(n):
        p = [0.33, -0.37, 0.781 + box["floor_top_m"] - np.min(np.asarray(phone["points_local"])[:, 2]), 1, 0, 0, 0]
        contacts = []
        if i == 0:
            p[2] = 0.8871
            contacts = [dict(start, event="lost"), *finger_rows]
        elif i == 1:
            contacts = [dict(r, event="lost") for r in finger_rows] + [row(ident["phone_path"], ident["box_path"])]
        else:
            contacts = [row(ident["phone_path"], ident["box_path"], "persists")]
        events.append(
            dict(
                batches=[dict(callback_id=i + 2, control_step=i + 1, contacts=contacts)],
                callback_end_id=i + 2,
                sensor_error=None,
            )
        )
        vals = dict(
            phone_pose=p,
            box_pose=bpose,
            velocities=np.zeros((2, 6)),
            right_gripper_open=0 if i == 0 else 1,
            finger_positions=[0.0245, 0.0245] if i == 0 else [-0.02, -0.02],
            right_grasp_point=[0.33, -0.57, 0.95],
            left_arm_joints=[0.0] * 7,
            right_arm_joints=[0.0] * 7,
            robot_root_pose=initial["robot_root_pose"],
            control_step=i + 1,
            physics_time_s=5 + (i + 1) / 30,
        )
        for k, value in vals.items():
            values[k].append(value)
    result = {k: np.asarray(v) for k, v in values.items()}
    saved = dict(initial=initial, initial_events=initial_events, events=events, sensor_errors=[None] * n)
    result["native_events_json"] = np.frombuffer(json.dumps(saved).encode(), dtype=np.uint8)
    times = np.r_[5.0, result["physics_time_s"]]
    result["timestamps"] = times[:-1] - 5
    result["measurement_timestamps"] = times[1:] - 5
    result["motor_targets"] = np.zeros((n, 16))
    result["initial_motor_state"] = np.zeros(16)
    quality = dict(
        frames=n,
        accepted=True,
        task_success=True,
        contact_identity=ident,
        asset_sha256=dict(phone=phone["source_object_sha256"], box=box["object_sha256"]),
        geometry_profile_sha256=shape.sha256(shape.HERE / "original_phone_geometry_profile.json"),
        box_profile_sha256=shape.sha256(shape.HERE / "original_phone_box_profile.json"),
    )
    return result, quality


class OriginalPhoneAuditTest(unittest.TestCase):
    def test_full_audit_rejects_contact_only_record(self):
        data, quality = fixture()
        with self.assertRaisesRegex(AssertionError, "Missing recorded native motion"):
            full_audit(data, quality)

    def test_synthetic_valid_raw_records(self):
        data, quality = fixture()
        self.assertEqual(audit(data, quality)["hold_frames"], 30)

    def test_near_centre_but_outside_geometry_rejected(self):
        data, quality = fixture()
        data["phone_pose"][1:, 1] += 0.015
        with self.assertRaises(AssertionError):
            audit(data, quality)

    def test_missing_box_contact_rejected(self):
        data, quality = fixture()
        saved = json.loads(data["native_events_json"].tobytes())
        for frame in saved["events"][1:]:
            for batch in frame["batches"]:
                batch["contacts"] = [r for r in batch["contacts"] if "/World/box" not in (r["actor0"], r["actor1"])]
        data["native_events_json"] = np.frombuffer(json.dumps(saved).encode(), dtype=np.uint8)
        with self.assertRaises(AssertionError):
            audit(data, quality)

    def test_new_wrist_collision_rejected(self):
        data, quality = fixture()
        saved = json.loads(data["native_events_json"].tobytes())
        saved["events"][0]["batches"][0]["contacts"].append(
            dict(
                actor0="/World/robot0/right_wrist",
                actor1="/World/table",
                collider0="/World/robot0/right_wrist/collision",
                collider1="/World/table/collision",
                event="found",
                impulses=[[0, 0, 0.01]],
            )
        )
        data["native_events_json"] = np.frombuffer(json.dumps(saved).encode(), dtype=np.uint8)
        with self.assertRaises(AssertionError):
            audit(data, quality)

    def test_wrong_sampling_clock_rejected(self):
        data, quality = fixture()
        data["physics_time_s"][5] += 0.001
        with self.assertRaises(AssertionError):
            audit(data, quality)


if __name__ == "__main__":
    unittest.main()


def test_measured_hand_opening_supports_folded_query_frames():
    import pytest

    from scripts.datagen.original_phone_monitor import hand_open_fraction

    for closed, released in [(0.0112, 0.0332), (0.1460975717, 0.1452599304)]:
        assert hand_open_fraction(closed, [closed, released]) == 0
        assert hand_open_fraction(released, [closed, released]) == 1
        assert hand_open_fraction((closed + released) / 2, [closed, released]) == pytest.approx(0.5)
        assert hand_open_fraction(released + (released - closed), [closed, released]) == 1
    for calibration in [(0, 0.02), (0.02, 0.02), (0.02, float("nan")), (0.02, 0.2)]:
        with pytest.raises(ValueError):
            hand_open_fraction(0.02, calibration)
