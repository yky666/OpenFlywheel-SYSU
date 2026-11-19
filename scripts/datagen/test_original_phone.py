"""CPU-only independent audit tests; no simulator or expert trajectory claims."""

import json
from types import SimpleNamespace
import unittest

import numpy as np

from scripts.datagen import original_phone_geometry as shape
from scripts.datagen.original_phone_contacts import contact_metrics, forbidden_impulse
from scripts.datagen.original_phone_monitor import Monitor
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

    def test_accelerated_command_rate_uses_recorded_profile(self):
        data, quality = fixture()
        data["motor_targets"][:, 8] = np.arange(1, quality["frames"] + 1) * 1.5 / 30
        with self.assertRaises(AssertionError):
            audit(data, quality)
        data["native_motion_trace_json"] = np.frombuffer(
            json.dumps({"requested_physical_speed_scale": 2.5}).encode(), dtype=np.uint8
        )
        self.assertEqual(audit(data, quality)["hold_frames"], 30)
        data["motor_targets"][:, 8] = np.arange(1, quality["frames"] + 1) * 2.1 / 30
        with self.assertRaises(AssertionError):
            audit(data, quality)

    def test_accelerated_command_rate_rejects_invalid_recorded_profile(self):
        for scale in (0.5, 3.0, float("nan")):
            data, quality = fixture()
            data["native_motion_trace_json"] = np.frombuffer(
                json.dumps({"requested_physical_speed_scale": scale}).encode(), dtype=np.uint8
            )
            with self.assertRaisesRegex(AssertionError, "Invalid recorded physical speed scale"):
                audit(data, quality)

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


class AuroraPhoneContactTests(unittest.TestCase):
    def contact_fixture(self):
        links = ["/robot/right_aurora_" + pad + "_gel_link" for pad in ("positive", "negative")]
        housing = "/robot/right_aurora_positive_sensor_link"
        identity = dict(
            phone_path="/phone",
            box_path="/box",
            cradle_path="/cradle",
            robot_paths=links + [housing],
            finger_prefixes=tuple(link.split("/")[-1] for link in links),
        )
        rows = [
            dict(
                actor0="/phone",
                actor1=link,
                collider0="/phone/collision",
                collider1=link + "/collision",
                event="found",
                impulses=[[0, 0, 0.01]],
            )
            for link in links + [housing]
        ]
        return identity, rows

    def test_only_two_actual_gels_establish_phone_hold(self):
        identity, rows = self.contact_fixture()
        self.assertTrue(contact_metrics(dict(enumerate(rows[:2])), **identity)["held"])
        self.assertFalse(contact_metrics({0: rows[0]}, **identity)["held"])
        self.assertFalse(contact_metrics(dict(enumerate([rows[0], rows[2]])), **identity)["held"])
        rows[1]["actor0"] = "/box"
        self.assertFalse(contact_metrics(dict(enumerate(rows[:2])), **identity)["held"])

    def test_sensor_housing_contact_keeps_its_forbidden_impulse(self):
        identity, rows = self.contact_fixture()
        self.assertEqual(forbidden_impulse([dict(contacts=rows[:2])], identity, {})[0], 0)
        self.assertAlmostEqual(forbidden_impulse([dict(contacts=rows)], identity, {})[0], 0.01)

    def test_measured_opening_and_registered_tcp_match_aurora_model(self):
        monitor = Monitor.__new__(Monitor)
        robot = SimpleNamespace(
            ee_link_name="right_aurora_mount_link", gripper_joint_indices=[0, 1], arm_joint_indices=list(range(2, 9))
        )
        data = SimpleNamespace(
            body_link_pose_w=np.array([[[1, 2, 3, 1, 0, 0, 0]]]),
            joint_pos=np.array([[0.02, 0.02] + [0] * 7]),
            root_state_w=np.array([[0, 0, 0, 1, 0, 0, 0] + [0] * 6]),
        )
        monitor.right_robot = monitor.left_robot = robot
        monitor.key = monitor.left_key = SimpleNamespace(body_names=[robot.ee_link_name], data=data)
        monitor.env = SimpleNamespace(sim=SimpleNamespace(sim=SimpleNamespace(current_time=1)))
        monitor.origin = np.zeros(3)
        monitor.native_hand = None
        monitor.aurora_tcp = np.array([0.146276923397, 0, 0])
        obj = SimpleNamespace(get_linear_velocity=lambda: np.zeros(3), get_angular_velocity=lambda: np.zeros(3))
        monitor.objects = dict(phone=obj, box=obj)
        monitor.contacts = SimpleNamespace(error=None)
        monitor.pose = lambda label: np.array([0, 0, 0, 1, 0, 0, 0])
        state = monitor.measurement()
        self.assertAlmostEqual(state["right_gripper_open"], 0.04 / 0.085)
        np.testing.assert_allclose(state["right_grasp_point"], [1.146276923397, 2, 3])
        monitor.aurora_tcp = None
        data.joint_pos[0, :2] = -0.02
        state = monitor.measurement()
        self.assertAlmostEqual(state["right_gripper_open"], 1)
        np.testing.assert_allclose(state["right_grasp_point"], [1.12, 2, 3])


if __name__ == "__main__":
    unittest.main()


def test_release_keeps_the_certified_insertion_pose():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("original_phone_expert.py").read_text()
    tree = ast.parse(source)
    run = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "run")
    statements = [ast.unparse(node) for node in run.body]
    insertion = next(i for i, text in enumerate(statements) if "insertion_dwell" in text)
    release = next(i for i, text in enumerate(statements) if "self.phase = 'release'" in text)
    assert not any("self.move(" in text for text in statements[insertion + 1 : release])


def test_release_compensation_follows_the_box_frame_and_keeps_containment_gate():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("original_phone_expert.py").read_text()
    tree = ast.parse(source)
    correction = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == "desired_centre"
    )
    value = ast.Expression(body=correction.value)
    root = np.sqrt(0.5)
    delta = eval(
        compile(value, "<release_compensation>", "eval"),
        {"rotation": shape.rotation, "box": np.array([0, 0, 0, root, 0, 0, root])},
    )
    np.testing.assert_allclose(delta, [0, 0.0015, 0], atol=1e-12)
    assert shape.profiles()[1]["xy_margin_m"] == 0.002


def test_dex1_release_command_rate_respects_the_existing_finger_limit():
    from types import SimpleNamespace

    from scripts.datagen.original_phone_expert import release_controls

    robot = SimpleNamespace(asset_name="g1d", gripper_scale=[-0.02, 0.0245])
    for start in (0.0, 0.2, 0.828, 0.899, 0.90):
        count = release_controls(start, 0.90, robot)
        u = np.linspace(0, 1, count)
        smooth = u**3 * (10 + u * (-15 + 6 * u))
        positions = (start + (0.90 - start) * smooth) * 0.0445
        assert np.max(np.abs(np.diff(positions))) * 30 <= 0.064 + 1e-10
