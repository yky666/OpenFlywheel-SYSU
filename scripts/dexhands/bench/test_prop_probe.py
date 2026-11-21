"""Probe admission cannot be promoted into a full-task certificate."""

import ast
from pathlib import Path
import unittest

import numpy as np
from scipy.spatial.transform import Rotation


class PropScopeTests(unittest.TestCase):
    def test_folder_entry_retains_registered_required_digits_and_intended_contacts(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench.wuji22_folder import FolderTask
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        case = dict(
            grasp_contact_groups={"target": ["thumb", "index", "middle"]},
            required_grasp_digits={"target": ["thumb", "index"]},
        )

        def initialize(expert, env):
            expert.case = case
            expert.active_arm = SimpleNamespace(arm_key="right")
            expert.planners = {"right": SimpleNamespace(upper=np.full(7, 2.0))}

        expert = FolderTask.__new__(FolderTask)
        env = SimpleNamespace(ensure_folder_measurements=lambda: None)
        with patch.object(PhoneTask, "__init__", initialize):
            FolderTask.__init__(expert, env)
        self.assertEqual(expert.gate.required_digits, {"target": {"thumb", "index"}})
        self.assertEqual(case["grasp_contact_groups"]["target"], ["thumb", "index", "middle"])
        self.assertGreater(expert.gate.min_lift, 0)

    def test_phone_closure_stops_only_after_consecutive_native_grip_confirmation(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.grasp_gate import GraspGate
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        expert = PhoneTask.__new__(PhoneTask)
        names = ["r_thumb_" + str(i) for i in range(4)] + ["r_index_" + str(i) for i in range(4)]
        arm = SimpleNamespace(arm_key="right", grip_key="right_hand", robot=SimpleNamespace(gripper_joints_name=names))
        expert.hand = {"right_hand": np.zeros(8)}
        expert.grasp_hand = {}
        expert.open_hand, expert.closed_hand = np.zeros(8), np.full(8, 0.4)
        expert.profile = SimpleNamespace(closed=expert.closed_hand)
        expert.pinch_plan = {}
        expert.closure_path = None
        expert.grasp_digits = ("thumb", "index")
        expert.gate = GraspGate()
        expert.env = SimpleNamespace(take_action_cnt=[0])
        expert.object = Mock(return_value=(np.zeros(3), Rotation.identity()))
        expert.check_held = Mock()
        row = dict(fingers=["index"], sensor_error=None, upright_deg=0.0, relative=[0, 0, 0], height=0.0)
        expert.telemetry = SimpleNamespace(sample=lambda: {"target": row})

        def command(arm, point, rotation, hand):
            hand = expert.grasp_hand.get(arm.arm_key, hand)
            expert.hand[arm.grip_key] = np.asarray(hand).copy()
            return {arm.grip_key: np.asarray(hand).copy()}

        expert.command = command
        actions = expert.close_pinch(arm, np.zeros(3), Rotation.identity())
        count = 0
        for action in actions:
            count += 1
            expert.env.take_action_cnt[0] += 1
            # Initial one-sided contact cannot trigger early lift.
            if count == 20:
                self.assertFalse(expert.gate.acquired)
                row["fingers"] = ["index", "thumb"]
            if count == 25:
                row["fingers"] = ["index"]
            if count == 30:
                self.assertFalse(expert.gate.acquired)
                row["fingers"] = ["index", "thumb"]
            if count == 45:
                self.assertEqual(expert.phase, "verify_grip_target")
                self.assertFalse(expert.gate.acquired)
            if count == 48:
                row["fingers"] = ["index"]
            if count == 49:
                row["fingers"] = ["index", "thumb"]
        self.assertEqual(count, 63)
        self.assertEqual(expert.gate.acquired, {"target"})
        np.testing.assert_array_equal(expert.grasp_hand["right"], action["right_hand"])
        self.assertLess(float(np.max(action["right_hand"])), 0.4)

    def test_flat_prop_preload_keeps_wrist_fixed_and_stops_on_contact_loss(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        for initial_empty, lost in [(False, False), (False, True), (True, False)]:
            with self.subTest(lost=lost, initial_empty=initial_empty):
                expert = PhoneTask.__new__(PhoneTask)
                names = ["r_thumb_" + str(i) for i in range(4)] + ["r_index_" + str(i) for i in range(4)]
                arm = SimpleNamespace(
                    arm_key="right", grip_key="right_hand", robot=SimpleNamespace(gripper_joints_name=names)
                )
                expert.hand = {"right_hand": np.zeros(8)}
                expert.grasp_hand = {}
                expert.open_hand, expert.closed_hand = np.zeros(8), np.full(8, 0.4)
                expert.profile = SimpleNamespace(closed=expert.closed_hand)
                expert.pinch_plan = {"post_contact_preload_frames": 3}
                expert.closure_path = None
                expert.grasp_digits = ("thumb", "index")
                expert.gate = GraspGate(hold_frames=2)
                expert.env = SimpleNamespace(take_action_cnt=[0])
                expert.object = Mock(return_value=(np.zeros(3), Rotation.identity()))
                row = dict(
                    fingers=[] if initial_empty else ["thumb", "index"],
                    sensor_error=None,
                    upright_deg=0.0,
                    relative=[0, 0, 0],
                    height=0.0,
                )
                expert.telemetry = SimpleNamespace(sample=lambda: {"target": row})

                def check():
                    if "target" in expert.gate.acquired:
                        expert.gate.require_held("target", row)

                expert.check_held = check

                def command(arm, point, rotation, hand):
                    np.testing.assert_array_equal(point, np.zeros(3))
                    expert.hand[arm.grip_key] = hand.copy()
                    return hand.copy()

                expert.command = command
                motions = expert.close_pinch(arm, np.zeros(3), Rotation.identity())
                previous = np.zeros(8)
                preloads = 0
                try:
                    for action in motions:
                        expert.env.take_action_cnt[0] += 1
                        if initial_empty and expert.phase == "verify_grip_target":
                            row["fingers"] = ["thumb", "index"]
                        if expert.phase.startswith("preload_verified_"):
                            self.assertLessEqual(float(np.max(np.abs(action - previous))), 0.00100001)
                            preloads += 1
                            if lost:
                                row["fingers"] = ["thumb"]
                        previous = action.copy()
                except GraspFailure:
                    self.assertTrue(lost)
                    self.assertEqual(preloads, 1)
                else:
                    self.assertFalse(lost)
                    self.assertEqual(preloads, 3)
                    self.assertEqual(expert.gate.acquired, {"target"})

    def test_closure_material_reference_preserves_ten_mm_slip_guard(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        for material_reference in [None, [0, -0.153, 0]]:
            with self.subTest(material_reference=material_reference):
                expert = PhoneTask.__new__(PhoneTask)
                names = ["r_thumb_" + str(i) for i in range(4)] + ["r_index_" + str(i) for i in range(4)]
                arm = SimpleNamespace(
                    arm_key="right", grip_key="right_hand", robot=SimpleNamespace(gripper_joints_name=names)
                )
                expert.hand = {"right_hand": np.zeros(8)}
                expert.open_hand, expert.closed_hand = np.zeros(8), np.full(8, 0.4)
                expert.pinch_plan = (
                    {} if material_reference is None else {"closure_reference_local_m": material_reference}
                )
                expert.closure_path = None
                expert.gate = SimpleNamespace(sample=Mock(return_value=False))
                expert.env = SimpleNamespace(take_action_cnt=[0])
                expert.check_held = Mock()
                expert.telemetry = SimpleNamespace(sample=lambda: {"target": dict(fingers=[], sensor_error=None)})
                expert.command = lambda *args: {}
                rotation = Rotation.identity()
                centre = np.zeros(3)
                expert.object = lambda label: (centre.copy(), rotation)
                actions = expert.close_pinch(arm, np.zeros(3), Rotation.identity())
                next(actions)
                rotation = Rotation.from_euler("x", 8, degrees=True)
                feature = np.array([0, -0.153, 0])
                centre = feature - rotation.apply(feature)
                self.assertGreater(np.linalg.norm(centre), 0.01)
                if material_reference is None:
                    with self.assertRaisesRegex(GraspFailure, "displaced_during_close"):
                        next(actions)
                else:
                    next(actions)
                    centre += [0.011, 0, 0]
                    with self.assertRaisesRegex(GraspFailure, "displaced_during_close"):
                        next(actions)
                actions.close()

    def test_complete_flat_prop_grip_excludes_zero_impulse_contact_manifolds(self):
        from io import StringIO
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.prop_probe import PropTelemetry

        contacts = {
            ("/phone/collision", "/robot/r_" + digit + "/collision"): dict(
                actor0="/robot/r_" + digit,
                actor1="/phone",
                collider0="/robot/r_" + digit + "/collision",
                collider1="/phone/collision",
                event="persists",
                impulses=[[0, 0, impulse]],
            )
            for digit, impulse in [("thumb", 0.002), ("index", 0.003), ("middle", 0.0)]
        }
        telemetry = PropTelemetry.__new__(PropTelemetry)
        arm = SimpleNamespace(
            pose=lambda: (np.zeros(3), Rotation.identity()),
            grasp_point=lambda: np.zeros(3),
            key=SimpleNamespace(data=SimpleNamespace(body_link_pose_w=np.empty((1, 0, 7)))),
        )
        telemetry.expert = SimpleNamespace(
            expected_task="g1d_put_phone_into_the_box",
            env=SimpleNamespace(take_action_cnt=[1]),
            active_arm=arm,
            phase="close_phone_thumb_index",
            table=0.0,
            case={"pinch_plan": {}},
            object=Mock(return_value=(np.zeros(3), Rotation.identity(), np.ones(3), 0.0, 1.0)),
        )
        telemetry.contacts = SimpleNamespace(
            active=contacts, sample=lambda: dict(sensor_error=None, batches=[dict(contacts=list(contacts.values()))])
        )
        telemetry.path, telemetry.robot_root = "/phone", "/robot"
        telemetry.mapping = {"right": {"r_" + d: d for d in ["thumb", "index", "middle"]}}
        telemetry.step, telemetry.rows, telemetry.contact_anchor_local = None, None, None
        telemetry.finger_body_indices, telemetry.finger_body_names = [], []
        telemetry.log = StringIO()
        row = telemetry.sample()["target"]
        self.assertEqual(row["fingers"], ["index", "thumb"])
        self.assertEqual(row["contact_fingers"], ["index", "middle", "thumb"])

    def test_cup_grasp_tracks_measured_rotation_and_translation(self):
        from scripts.dexhands.bench.wuji22_pinch_pour import measured_object_grasp_pose

        before = np.array([0.1, -0.3, 0.75])
        initial_rotation = Rotation.from_euler("z", 20, degrees=True)
        local_point = np.array([0, 0, 0.0275])
        local_hand = Rotation.from_euler("x", -70, degrees=True)
        point = before + initial_rotation.apply(local_point)
        hand = initial_rotation * local_hand
        centre = before + [0.011, -0.004, 0.005]
        measured_rotation = Rotation.from_euler("x", 12, degrees=True) * initial_rotation
        moved, turned = measured_object_grasp_pose(point, hand, before, initial_rotation, centre, measured_rotation)
        np.testing.assert_allclose(measured_rotation.inv().apply(moved - centre), local_point, atol=1e-12)
        self.assertLess(((measured_rotation.inv() * turned) * local_hand.inv()).magnitude(), 1e-12)
        self.assertGreater(np.linalg.norm(moved[:2] - centre[:2]), 0.003)

    def test_full_cup_grip_requires_positive_native_load(self):
        from io import StringIO
        from types import SimpleNamespace

        from scripts.dexhands.bench.grasp_telemetry import GraspTelemetry
        from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

        active = {
            ("/cup/collision", "/robot/l_" + digit + "/collision"): dict(
                event="persists",
                actor0="/robot/l_" + digit,
                actor1="/cup",
                collider0="/robot/l_" + digit + "/collision",
                collider1="/cup/collision",
                impulses=[[0, 0, force]],
            )
            for digit, force in [("thumb", 0.002), ("index", 0.0), ("middle", 0.003)]
        }
        telemetry = GraspTelemetry.__new__(GraspTelemetry)
        arm = SimpleNamespace(pose=lambda: (np.zeros(3), Rotation.identity()), grasp_point=lambda: np.zeros(3))
        telemetry.expert = SimpleNamespace(
            env=SimpleNamespace(take_action_cnt=[1]),
            require_loaded_contacts=OpposedPinchPour.require_loaded_contacts,
            objects=["source_cup"],
            arms=[arm],
            object=lambda label: (np.array([0, 0, 0.76]), Rotation.identity(), np.ones(3), 0.715, 0.81),
        )
        telemetry.contacts = SimpleNamespace(
            active=active,
            robot_paths=[],
            sample=lambda: dict(sensor_error=None, batches=[dict(contacts=list(active.values()))]),
        )
        telemetry.paths = {"source_cup": "/cup"}
        telemetry.robot_root = "/robot"
        telemetry.mapping = {"left": {"l_" + digit: digit for digit in ["thumb", "index", "middle"]}}
        telemetry.last_step = None
        telemetry.baseline = None
        telemetry.intended_pairs = set()
        telemetry.max_forbidden_impulse = 0
        telemetry.table = 0.715
        telemetry.log = StringIO()
        row = telemetry.sample()["source_cup"]
        self.assertEqual(row["fingers"], ["middle", "thumb"])
        self.assertEqual(row["contact_fingers"], ["index", "middle", "thumb"])

    def test_cup_entry_reuses_the_source_certified_ordered_preshape(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe
        from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

        expert = OpposedPinchPour.__new__(OpposedPinchPour)
        arm = SimpleNamespace(arm_key="left", grip_key="left_hand")
        orders = [["middle", "ring", "little", "thumb", "index"]]
        expert.arms, expert.objects = [arm], ["source_cup"]
        expert.hold, expert.hand = {"left": np.zeros(7)}, {"left_hand": np.zeros(20)}
        expert.case_frames = {"source_cup": dict(preshape_orders=orders)}
        expert.open_by_arm = {"left": np.full(20, 0.3)}
        expert.preshape_via_by_arm = {}
        expert.rotations = [None]
        expert.plan = Mock(return_value=(np.zeros(3), Rotation.identity(), np.zeros(3)))
        expert.object = Mock(return_value=(np.zeros(3), Rotation.identity(), np.ones(3), 0, 0.8))
        observed = []

        def ordered(instance, actual_arm, target, actual_orders, label):
            observed.append((instance, actual_arm, target, actual_orders, label))
            yield {"ordered": True}

        with patch.object(BimanualScrewProbe, "preshape_hand", ordered):
            actions = expert.actions()
            next(actions)
            self.assertEqual(next(actions), {"ordered": True})
            actions.close()
        self.assertEqual(len(observed), 1)
        instance, actual_arm, target, actual_orders, label = observed[0]
        self.assertIs(instance, expert)
        self.assertIs(actual_arm, arm)
        np.testing.assert_array_equal(target, expert.open_by_arm["left"])
        self.assertEqual(actual_orders, orders)
        self.assertEqual(label, "source_cup")
        observed.clear()
        via = np.full(20, 0.15)
        expert.preshape_via_by_arm = {"left": [via]}
        with patch.object(BimanualScrewProbe, "preshape_hand", ordered):
            actions = expert.actions()
            next(actions)
            self.assertEqual(next(actions), {"ordered": True})
            self.assertEqual(next(actions), {"ordered": True})
            actions.close()
        self.assertEqual([item[-1] for item in observed], ["source_cup_staging_0", "source_cup"])
        np.testing.assert_array_equal(observed[0][2], via)
        np.testing.assert_array_equal(observed[1][2], expert.open_by_arm["left"])

    def test_pose_wait_keeps_the_current_hand_until_certified_preshape(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench.beans_feedback import FeedbackPour
        from scripts.dexhands.bench.prop_probe import PropProbe
        from scripts.dexhands.cup_grasp_demo import HANDS

        expert = PropProbe.__new__(PropProbe)
        expert.profile = HANDS["g1d_wuji_hand2_2"]
        original = expert.profile
        expert.hand = {"right_hand": np.zeros(20)}
        arm = SimpleNamespace(grip_key="right_hand")
        observed = []

        def pose_wait(self, *args):
            observed.append(self.profile.preshape.copy())
            yield {}

        with patch.object(FeedbackPour, "wait_pose", pose_wait):
            list(expert.wait_pose(arm, "target", np.zeros(3), Rotation.identity()))
        np.testing.assert_array_equal(observed[0], np.zeros(20))
        self.assertIs(expert.profile, original)

    def test_power_wrap_uses_cylinder_reference_and_rejects_inward_palm(self):
        from scripts.dexhands.bench.prop_probe import screw_grasp_frame
        from scripts.dexhands.cup_grasp_demo import HANDS, side_grasp

        rotation, reference = side_grasp(HANDS["g1d_wuji_hand2_2"], -1, 0.05235)
        proposal = dict(pinch_midpoint_hand_frame_m=[0.03, -0.065, -0.12])
        frame = dict(orientation_xyzw=rotation.as_quat().tolist(), grasp_reference_hand_frame_m=reference.tolist())
        actual, reach = screw_grasp_frame(proposal, np.array([0, -0.42, 0.845]), "left", frame)
        np.testing.assert_allclose(actual.as_matrix(), rotation.as_matrix())
        np.testing.assert_allclose(reach, reference)
        tilt = Rotation.from_euler("x", 8, degrees=True)
        aligned, aligned_reach = screw_grasp_frame(proposal, np.zeros(3), "left", frame, object_rotation_delta=tilt)
        np.testing.assert_allclose(aligned.as_matrix(), (tilt * rotation).as_matrix())
        np.testing.assert_array_equal(aligned_reach, reference)
        right_frame = dict(
            orientation_xyzw=[-0.1096529036839275, 0.44452359320132484, -0.8126399473676081, 0.36054310663697015],
            grasp_reference_hand_frame_m=[0.007778876405143121, 0.090817391434704, -0.08523299529157147],
            forehand_required=True,
            finger_direction_world=[-0.4987564942892933, 0.643406061673634, -0.580750031602133],
        )
        source_right = Rotation.from_quat(right_frame["orientation_xyzw"])
        right_frame["grasp_reference_hand_frame_m"] = (
            np.asarray(right_frame["grasp_reference_hand_frame_m"]) - source_right.inv().apply([0.02, 0, 0])
        ).tolist()
        cap_tilt = Rotation.from_rotvec([0.043, -0.137, -0.025])
        tilted_right, right_reach = screw_grasp_frame(
            proposal, np.zeros(3), "right", right_frame, object_rotation_delta=cap_tilt
        )
        np.testing.assert_allclose(
            tilted_right.as_matrix(), (cap_tilt * Rotation.from_quat(right_frame["orientation_xyzw"])).as_matrix()
        )
        self.assertGreater((-tilted_right.apply(right_reach))[0], 0)
        self.assertGreater(np.linalg.norm(reach - proposal["pinch_midpoint_hand_frame_m"]), 0.02)
        with self.assertRaisesRegex(ValueError, "outer side"):
            screw_grasp_frame(proposal, np.zeros(3), "right", frame)
        with self.assertRaisesRegex(ValueError, "Unit finite"):
            screw_grasp_frame(proposal, np.zeros(3), "left", frame | dict(orientation_xyzw=[0, 0, 0, 0]))
        with self.assertRaisesRegex(ValueError, "reference"):
            screw_grasp_frame(
                proposal, np.zeros(3), "left", frame | dict(grasp_reference_hand_frame_m=[0, float("nan"), 0])
            )

    def test_cap_palm_stays_outside_and_uses_each_hands_own_normal(self):
        from scripts.dexhands.bench.prop_probe import outer_palm_target

        point = np.array([0.15, -0.42, 0.935])
        for side, sign in [("left", -1), ("right", 1)]:
            proposal = dict(
                pinch_midpoint_hand_frame_m=[0.03, sign * 0.065, -0.12],
                pinch_axis_hand_frame=[-1, 0, 0],
            )
            position, rotation = outer_palm_target(proposal, point, side)
            self.assertGreater(sign * (position[0] - point[0]), 0.06)
            self.assertGreater(np.dot(rotation.apply([0, sign, 0]), [-sign, 0, 0]), 0.8)
            for swivel in [0, -15, -30] if side == "left" else [0, 15, 30]:
                root, turned = outer_palm_target(proposal, point, side, swivel)
                self.assertGreater(sign * (root[0] - point[0]), 0.06)
                self.assertGreater(np.dot(turned.apply([0, sign, 0]), [-sign, 0, 0]), 0.8)
            np.testing.assert_allclose(position + rotation.apply(proposal["pinch_midpoint_hand_frame_m"]), point)
        with self.assertRaises(ValueError):
            outer_palm_target(proposal, point, "unknown")
        for yaw in [-45, -30, 30, 45]:
            root, turned = outer_palm_target(proposal, point, "right", 30, yaw)
            self.assertGreater(root[0], point[0])
            self.assertAlmostEqual(turned.apply(proposal["pinch_axis_hand_frame"])[2], 0.0)
        with self.assertRaisesRegex(ValueError, "Lateral"):
            outer_palm_target(proposal | dict(pinch_axis_hand_frame=[0, 0, -1]), point, "right")
        with self.assertRaises(ValueError):
            outer_palm_target(proposal, point, "right", 75)

    def test_screw_body_wrap_and_two_digit_cap_keep_distinct_contact_scopes(self):
        from scripts.dexhands.bench.prop_probe import SCREW_GRASP_DIGITS

        self.assertEqual(SCREW_GRASP_DIGITS["left"], {"thumb", "index", "middle", "ring", "little"})
        self.assertEqual(SCREW_GRASP_DIGITS["right"], {"thumb", "index"})
        self.assertNotIn("palm", set.union(*SCREW_GRASP_DIGITS.values()))
        self.assertNotIn("wrist", set.union(*SCREW_GRASP_DIGITS.values()))

    def test_bimanual_recorder_reads_bodies_from_one_registered_assembly(self):
        from types import SimpleNamespace

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

        corners = np.array([[x, y, z] for x in [-0.016, 0.016] for y in [-0.016, 0.016] for z in [-0.009, 0.009]])
        cap = np.array([0.15, -0.42, 0.936])
        expert = SimpleNamespace(
            telemetry=SimpleNamespace(
                bodies=lambda: {"bottle": (cap - [0, 0, 0.1], Rotation.identity()), "cap": (cap, Rotation.identity())},
                body_corners={"target": corners, "bottle": corners * 2},
            )
        )
        target = BimanualScrewProbe.object(expert, "target")
        bottle = BimanualScrewProbe.object(expert, "bottle")
        np.testing.assert_allclose(target[0], cap)
        np.testing.assert_allclose(bottle[0], cap - [0, 0, 0.1])
        self.assertAlmostEqual(target[3], 0.927)
        self.assertAlmostEqual(target[4], 0.945)

    def test_unconfirmed_left_body_grasp_prevents_right_cap_approach(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

        names = ["l_thumb_cmc_flex", "l_index_finger_mcp_flex"]
        left = SimpleNamespace(
            key=SimpleNamespace(data=SimpleNamespace(joint_pos=np.zeros((1, 2)))),
            arm_key="left",
            grip_key="left_hand",
            robot=SimpleNamespace(
                gripper_joints_name=names,
                gripper_joint_indices=[0, 1],
                hand_limits=lambda: np.array([[-1, 2], [-1, 2]]),
            ),
        )
        right = SimpleNamespace(arm_key="right", grip_key="right_hand")
        proposal = dict(pinch_midpoint_hand_frame_m=[0.03, -0.065, -0.12], pinch_axis_hand_frame=[-1, 0, 0])
        telemetry = SimpleNamespace(
            bodies=lambda: {"bottle": (np.array([0.15, -0.42, 0.825]), Rotation.identity())},
            sample=lambda: {"bottle": dict(fingers=["thumb", "index"], sensor_error=None)},
        )
        move = Mock(side_effect=lambda *args: iter(()))

        def align(arm, label, point, rotation, hand):
            yield from move(arm, point, rotation, hand, 90, "align_" + label)
            return point, rotation

        expert = SimpleNamespace(
            hold={"left": np.zeros(7)},
            hand={"left_hand": np.zeros(2)},
            grasp_hand={},
            grasp_closures={},
            telemetry=telemetry,
            contact_centre=lambda side: telemetry.bodies()["bottle" if side == "left" else "cap"][0],
            table=0.715,
            case={
                "cap_grasp_frames": {
                    "left": {
                        "allow_intended_precontact": True,
                        "closure_mode": "cylindrical_contact_latched",
                        "stop_on_first_contact": True,
                    }
                }
            },
            arm_by_side=dict(left=left, right=right),
            set_contact_scope=Mock(),
            refresh_screw_scene_geometry=Mock(),
            align_first_contact=Mock(side_effect=align),
            proposals={"left": {"open": proposal}},
            open_by_side={"left": np.zeros(2)},
            closed_by_side={"left": np.ones(2)},
            profile=SimpleNamespace(_replace=lambda **kwargs: None),
            planners={"left": SimpleNamespace(preferred_seeds=[])},
            arm_mesh_guard=SimpleNamespace(planning_hand_targets={}),
            move=move,
            wait_pose=lambda *args: iter(()),
            check_held=lambda: None,
            command=lambda *args: {},
            wait_for_grasp=Mock(side_effect=GraspFailure("left_body_not_stable")),
        )
        with self.assertRaisesRegex(GraspFailure, "left_body_not_stable"):
            list(BimanualScrewProbe.actions(expert))
        self.assertEqual(expert.align_first_contact.call_count, 1)
        self.assertEqual(move.call_count, 3)
        self.assertTrue(all(call.args[0] is left for call in move.call_args_list))

        self.assertEqual(expert.set_contact_scope.call_count, 3)
        self.assertEqual(expert.set_contact_scope.call_args_list[0].args, ())
        self.assertTrue(all(call.args == ("left",) for call in expert.set_contact_scope.call_args_list[1:]))

    def test_first_native_contact_stops_alignment_before_another_forward_command(self):
        from types import SimpleNamespace

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

        row = dict(fingers=[])
        contact_point = np.array([-0.02, -0.42, 0.845])
        arm = SimpleNamespace(grasp_point=lambda: contact_point.copy(), pose=lambda: (np.zeros(3), Rotation.identity()))

        def move(*args):
            yield {"first": 1}
            raise AssertionError("Alignment advanced after native contact")

        def settle(*args):
            yield from ()

        expert = SimpleNamespace(
            move=move,
            wait_pose=settle,
            telemetry=SimpleNamespace(sample=lambda: {"bottle": row}),
            env=SimpleNamespace(take_action_cnt=[10]),
            planning_reports={},
        )
        actions = BimanualScrewProbe.align_first_contact(
            expert, arm, "bottle", np.zeros(3), Rotation.identity(), np.zeros(2)
        )
        self.assertEqual(next(actions), {"first": 1})
        row["fingers"] = ["index"]
        with self.assertRaises(StopIteration) as stopped:
            next(actions)
        np.testing.assert_array_equal(stopped.exception.value[0], contact_point)
        self.assertEqual(expert.planning_reports["bottle_first_contact"]["fingers"], ["index"])

    def test_body_velocity_must_settle_before_right_cap_motion(self):
        from types import SimpleNamespace

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

        row = dict(linear_velocity_m_s=[0, 0, 0], angular_velocity_rad_s=[0, 0, 0.3])
        expert = SimpleNamespace(
            check_held=lambda: None,
            telemetry=SimpleNamespace(sample=lambda: {"bottle": row}),
            gate=SimpleNamespace(hold_frames=2),
            grasp_hand={"left": np.zeros(2)},
            command=lambda *args: {},
        )
        arm = SimpleNamespace(arm_key="left")
        with self.assertRaisesRegex(GraspFailure, "stability_not_confirmed"):
            list(BimanualScrewProbe.wait_for_bottle_stability(expert, arm, np.zeros(3), Rotation.identity(), frames=3))
        row["angular_velocity_rad_s"] = [0, 0, 0.1]
        self.assertEqual(
            len(
                list(
                    BimanualScrewProbe.wait_for_bottle_stability(
                        expert, arm, np.zeros(3), Rotation.identity(), frames=3
                    )
                )
            ),
            1,
        )

    def test_precontact_scope_preserves_established_left_body_hold_only(self):
        from types import SimpleNamespace

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

        expert = SimpleNamespace(
            gate=SimpleNamespace(acquired=set()),
            arm_mesh_guard=SimpleNamespace(),
            telemetry=SimpleNamespace(
                mapping={"left": {"l_thumb": "thumb"}, "right": {"r_index": "index", "r_wrist": "wrist"}}
            ),
        )
        expert.grasp_groups = {"left": {"thumb", "index"}, "right": {"thumb", "index"}}
        BimanualScrewProbe.set_contact_scope(expert)
        self.assertEqual(expert.arm_mesh_guard.scene_allowed_pairs, ())
        BimanualScrewProbe.set_contact_scope(expert, "left")
        self.assertEqual(expert.arm_mesh_guard.scene_allowed_pairs, (("l_thumb", "target"),))
        expert.gate.acquired.add("bottle")
        BimanualScrewProbe.set_contact_scope(expert)
        self.assertEqual(expert.arm_mesh_guard.scene_allowed_pairs, (("l_thumb", "target"),))
        BimanualScrewProbe.set_contact_scope(expert, "right")
        self.assertEqual(set(expert.arm_mesh_guard.scene_allowed_pairs), {("l_thumb", "target"), ("r_index", "target")})

    def test_pour_pose_keeps_a_rigid_grasp_and_requested_lip(self):
        tree = ast.parse(Path(__file__).with_name("wuji22_pinch_pour.py").read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compound_pour_pose")
        namespace = dict(np=np, Rotation=Rotation)
        exec(compile(ast.Module(body=[function], type_ignores=[]), "pour-rigid-grasp", "exec"), namespace)
        centre = np.array([-0.12, -0.33, 0.87])
        cup = Rotation.from_euler("xyz", [3, 2, 10], degrees=True)
        hand = Rotation.from_euler("xyz", [30, -10, 50], degrees=True)
        tcp = centre + [0.01, 0.02, 0.04]
        rim, lip = np.array([0.036, 0, 0.0475]), np.array([0, -0.4, 0.93])
        for angle, spin in [(0, 0), (45, -30), (105, -60)]:
            p, r, c, cr = namespace["compound_pour_pose"](centre, cup, tcp, hand, rim, lip, angle, spin)
            np.testing.assert_allclose(r.inv().apply(p - c), hand.inv().apply(tcp - centre), atol=1e-12)
            self.assertLess(float(((cr.inv() * r) * (cup.inv() * hand).inv()).magnitude()), 1e-12)
            tilt = Rotation.from_rotvec(cup.apply([0, 1, 0]) * np.radians(angle))
            np.testing.assert_allclose(c + tilt.apply(cup.apply(rim)), lip, atol=1e-12)

    def test_tilted_folder_keeps_whole_shape_release_clearance(self):
        tree = ast.parse(Path(__file__).with_name("wuji22_folder.py").read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "placement_transform")
        namespace = dict(np=np, Rotation=Rotation)
        exec(compile(ast.Module(body=[function], type_ignores=[]), "folder-placement", "exec"), namespace)
        points = np.array([[x, y, z] for x in [-0.1175, 0.1175] for y in [-0.16, 0.16] for z in [-0.008, 0.008]])
        home = np.array([0.3, -0.4, 0.71675])
        for angles in [[0, 0, 0], [-10, 0, 0], [0, 20, 0]]:
            centre, rotation = namespace["placement_transform"](points, home, Rotation.identity(), angles)
            self.assertAlmostEqual(float((rotation.apply(points) + centre)[:, 2].min()), home[2] + 0.00075 + 0.03)
        with self.assertRaises(ValueError):
            namespace["placement_transform"](points, home, Rotation.identity(), [40, 0, 0])

    def test_probe_recorder_always_marks_full_task_and_qa_false(self):
        source = Path(__file__).with_name("prop_probe.py").read_text()
        tree = ast.parse(source)
        updates = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "update"
        ]
        scope = next(node for node in updates if any(k.arg == "validation_scope" for k in node.keywords))
        fields = {
            keyword.arg: ast.literal_eval(keyword.value)
            for keyword in scope.keywords
            if keyword.arg in {"native_task_success", "standard_qa_passed", "collection_qualified"}
        }
        self.assertEqual(fields, dict(native_task_success=False, standard_qa_passed=False, collection_qualified=False))

    def test_signed_axis_keeps_the_wrist_above_a_flat_prop(self):
        from scripts.g1d.dexterous_prop_adapter import wrist_target

        proposal = dict(pinch_axis_hand_frame=[0, 0, -1], pinch_midpoint_hand_frame_m=[0.06, 0, -0.12])
        above, _ = wrist_target(proposal, [0, 0, 0.715], [0, 0, -1], [0, 1, 0], [0, 1, 0])
        below, _ = wrist_target(proposal, [0, 0, 0.715], [0, 0, 1], [0, 1, 0], [0, 1, 0])
        self.assertGreater(above[2], 0.715)
        self.assertLess(below[2], 0.715)

    def test_swivel_search_preserves_the_thickness_axis_and_orthogonality(self):
        tree = ast.parse(Path(__file__).with_name("prop_search.py").read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "candidate_tangents")
        namespace = dict(np=np, Rotation=Rotation)
        exec(compile(ast.Module(body=[function], type_ignores=[]), "candidate-frame", "exec"), namespace)
        candidates = namespace["candidate_tangents"]([0, 0, 1], [0, 1, 0])
        self.assertEqual(len(candidates), 8)
        for _, tangent in candidates:
            self.assertAlmostEqual(float(np.linalg.norm(tangent)), 1.0)
            self.assertAlmostEqual(float(tangent[2]), 0.0)

    def test_cap_probe_returns_before_any_lift_or_twist(self):
        tree = ast.parse(Path(__file__).with_name("prop_probe.py").read_text())
        actions = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "actions")
        cap_gate = next(
            node
            for node in actions.body
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "cap_probe"
            and any(isinstance(child, ast.Return) for child in node.body)
        )
        self.assertIsInstance(cap_gate.body[-1], ast.Return)


class PhonePivotTests(unittest.TestCase):
    def test_pivot_preserves_measured_contact_in_hand_material_frame(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_phone import pivot_pose

        tcp = np.array([0.15, -0.45, 0.9])
        anchor = np.array([0.16, -0.44, 0.87])
        reach = np.array([0.03, 0.06, -0.12])
        r = Rotation.from_euler("xyz", [20, 30, 40], degrees=True)
        point, rot = pivot_pose(tcp, r, anchor, r.apply([1, 0, 0]), 45)
        old = r.inv().apply(anchor - (tcp - r.apply(reach)))
        new = rot.inv().apply(anchor - (point - rot.apply(reach)))
        np.testing.assert_allclose(new, old, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(point - anchor), np.linalg.norm(tcp - anchor), atol=1e-12)

    def test_cartesian_transfer_keeps_whole_phone_above_guard_height(self):
        from types import SimpleNamespace

        from scipy.spatial.transform import Rotation

        from scripts.datagen.original_phone_geometry import profiles
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        state = {"centre": np.array([0.15, -0.45, 0.86]), "rotation": Rotation.identity()}
        offset = np.array([0.02, 0.01, 0.1])
        samples = []
        points = np.asarray(profiles()[0]["points_local"])
        arm = SimpleNamespace(
            arm_key="right",
            q=lambda: np.zeros(7),
            grasp_point=lambda: state["centre"] + state["rotation"].apply(offset),
            pose=lambda: (np.zeros(3), state["rotation"]),
        )
        planner = SimpleNamespace(goal_cache={})

        def move(arm, point, rotation, *args):
            state["centre"] = point - rotation.apply(offset)
            state["rotation"] = rotation
            samples.append((state["centre"].copy(), rotation))
            return iter(())

        expert = SimpleNamespace(
            object=lambda label: (state["centre"].copy(), state["rotation"], None),
            table=0.715,
            closed_hand=np.zeros(20),
            planners={"right": planner},
            move=move,
            wait_pose=lambda *args, **kwargs: iter(()),
        )
        goal = np.array([0.30, -0.40, 0.85])
        desired = Rotation.from_euler("x", 85, degrees=True)
        list(PhoneTask.transfer_phone(expert, arm, goal, desired))
        self.assertGreater(len(samples), 8)
        for centre, rotation in samples:
            self.assertGreaterEqual((rotation.apply(points) + centre)[:, 2].min(), 0.715 + 0.07 - 1e-12)
        np.testing.assert_allclose(samples[-1][0][:2], goal[:2], atol=1e-12)
        self.assertLess((samples[-1][1] * desired.inv()).magnitude(), 1e-12)

    def test_measured_tipping_offset_stays_bounded_by_phone_length(self):
        from scripts.dexhands.bench.wuji22_phone import upright_release_target

        points = np.array(
            [[x, y, z] for x in [-0.03945, 0.03945] for y in [-0.08175, 0.08175] for z in [-0.0066, 0.0066]]
        )
        centre = np.array([0.35, -0.4, 0.746])
        rotation = Rotation.from_euler("x", 88, degrees=True)
        goal = upright_release_target(centre, 0.776, points, rotation, 0.01, [1, 0, 0], 0.022)
        np.testing.assert_allclose(goal[:2], [0.328, -0.4])
        self.assertAlmostEqual(float((rotation.apply(points) + goal)[:, 2].min()), 0.786)
        for offset in [-0.001, 0.09, float("nan")]:
            with self.assertRaises(ValueError):
                upright_release_target(centre, 0.776, points, rotation, 0.01, [1, 0, 0], offset)

    def test_box_descent_retains_contact_and_slip_checks_after_verified_lift(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        row = dict(fingers=["thumb", "index"], height=0.01)
        gate = SimpleNamespace(
            acquired={"target"},
            required_digits={"target": {"thumb", "index"}},
            require_present=Mock(),
            require_held=Mock(),
        )
        expert = SimpleNamespace(
            native_safety=lambda: None,
            telemetry=SimpleNamespace(sample=lambda: {"target": row}),
            gate=gate,
            released=False,
            verified_lift=True,
            placement_descent=True,
        )
        expert.grasp_digits = ("thumb", "index", "middle")
        PhoneTask.check_held(expert)
        gate.require_held.assert_called_once_with("target", row, airborne=False)
        gate.require_held.side_effect = GraspFailure("measured slip")
        with self.assertRaisesRegex(GraspFailure, "measured slip"):
            PhoneTask.check_held(expert)
        row["fingers"] = ["index"]
        with self.assertRaisesRegex(GraspFailure, "opposed_phone_contact_lost"):
            PhoneTask.check_held(expert)

    def test_thumb_first_release_keeps_index_closed_until_thumb_detaches(self):
        from types import SimpleNamespace

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        arm = SimpleNamespace(
            grip_key="hand",
            robot=SimpleNamespace(
                gripper_joints_name=[digit + "_joint" for digit in ["thumb", "index", "middle", "ring", "little"]]
            ),
        )
        actions = []
        expert = SimpleNamespace(
            case=dict(phone_release_frames=15, phone_release_order="thumb_first"),
            hand={"hand": np.ones(5)},
            open_hand=np.zeros(5),
            check_held=lambda: None,
        )

        def command(arm, point, rotation, hand):
            expert.hand["hand"] = hand.copy()
            actions.append(hand.copy())
            return {"hand": hand.copy()}

        expert.command = command
        expert.telemetry = SimpleNamespace(
            sample=lambda: {"target": {"fingers": ["thumb"] if expert.hand["hand"][0] > 0.05 else []}}
        )
        list(PhoneTask.release_phone(expert, arm, np.zeros(3), Rotation.identity()))
        self.assertEqual(len(actions), 30)
        self.assertTrue(all(row[1] == 1 for row in actions[:15]))
        np.testing.assert_array_equal(actions[-1], np.zeros(5))
        expert.hand["hand"] = np.ones(5)
        expert.telemetry.sample = lambda: {"target": {"fingers": ["thumb"]}}
        with self.assertRaisesRegex(RuntimeError, "thumb_release_not_confirmed"):
            list(PhoneTask.release_phone(expert, arm, np.zeros(3), Rotation.identity()))
        self.assertEqual(expert.hand["hand"][1], 1)

    def test_phone_pregrasp_motion_refreshes_scene_sweep(self):
        from unittest.mock import Mock, patch

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        expert = PhoneTask.__new__(PhoneTask)
        expert.expected_task = "g1d_put_phone_into_the_box"
        expert.verified_lift = False
        expert.pinch_plan = dict(precurled_index=True)
        expert.refresh_phone_guard = Mock()
        arm = object()
        with patch("scripts.dexhands.bench.joint_segments.JointSegments.move", return_value=iter(())):
            list(expert.move(arm, None, None, None, 90, "approach_phone_edge"))
            self.assertFalse(getattr(expert, "inserting_phone", False))
            list(expert.move(arm, None, None, None, 90, "align_phone_pinch"))
            self.assertTrue(expert.inserting_phone)
        self.assertEqual(expert.refresh_phone_guard.call_count, 2)

    def test_phone_pickup_uses_certified_cartesian_lift_feedback(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        expert = PhoneTask.__new__(PhoneTask)
        expert.expected_task = "g1d_put_phone_into_the_box"
        expert.pinch_plan = {}
        expert.gate = SimpleNamespace(min_lift=0.05)
        expert.refresh_phone_guard = Mock()
        expert.feedback_lift = Mock(return_value=iter(()))
        arm = object()
        point = np.array([0.15, -0.42, 0.80])
        hand = np.zeros(20)
        list(expert.move(arm, point, Rotation.identity(), hand, 120, "lift_verified_phone"))
        expert.refresh_phone_guard.assert_called_once_with(arm)
        args = expert.feedback_lift.call_args.args
        self.assertIs(args[0], arm)
        np.testing.assert_array_equal(args[1], point)
        self.assertIs(args[2], hand)
        self.assertEqual(args[3:5], ("lift_verified_phone", "target"))
        self.assertAlmostEqual(args[6], 0.06)

    def test_phone_initial_lift_retains_only_its_cradle_support(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        arm = SimpleNamespace(
            arm_key="right", robot=SimpleNamespace(ee_link_name="hand"), pose=lambda: (np.zeros(3), Rotation.identity())
        )
        vertices = np.array([[0.3, 0, 0.03], [0.5, 0, 0.03], [0.3, 0.04, 0.04], [0.3, 0, 0.04]])
        phone = dict(name="phone", vertices=vertices, lo=vertices.min(0), hi=vertices.max(0))
        cradle = dict(name="cradle", hi=np.array([0.5, 0.04, 0.03]))
        guard = SimpleNamespace(geometry=SimpleNamespace(colliders=[], margin=0.003))
        expert = PhoneTask.__new__(PhoneTask)
        expert.arm_mesh_guard = guard
        expert.table_hull = dict(name="table", hi=np.array([1, 1, 0]))
        expert.grasp_hand = {"right": np.zeros(20)}
        expert.released = expert.verified_lift = False
        expert.grasp_digits = ("thumb", "index", "middle")
        expert.telemetry = SimpleNamespace(mapping={"right": {}})
        expert.case = {}

        def hull(expert, label, separate=False):
            return phone if label == "phone" else [cradle] if label == "cradle" else [dict(name="box")]

        with patch("scripts.dexhands.bench.hand_mesh_screen.object_hull", side_effect=hull):
            expert.refresh_phone_guard(arm)
            supports = guard.scene_carried[0]["support_contacts"]
            self.assertEqual(set(supports), {"cradle"})
            self.assertAlmostEqual(supports["cradle"]["initial_bottom_z"], 0.03)
            self.assertAlmostEqual(supports["cradle"]["until_bottom_z"], 0.036)
            np.testing.assert_allclose(supports["cradle"]["initial_center_xy"], vertices.mean(0)[:2])
            self.assertEqual(guard.scene_allowed_pairs, [])
            near_vertices = vertices - [0, 0, 0.029]
            phone.update(vertices=near_vertices, lo=near_vertices.min(0), hi=near_vertices.max(0))
            expert.refresh_phone_guard(arm)
            supports = guard.scene_carried[0]["support_contacts"]
            self.assertEqual(set(supports), {"cradle", "table"})
            self.assertAlmostEqual(supports["table"]["initial_bottom_z"], 0.001)
            self.assertAlmostEqual(supports["table"]["until_bottom_z"], 0.006)
            phone["lo"][2] = -0.001
            expert.refresh_phone_guard(arm)
            self.assertNotIn("table", guard.scene_carried[0]["support_contacts"])
            expert.verified_lift = True
            expert.refresh_phone_guard(arm)
            self.assertNotIn("support_contacts", guard.scene_carried[0])

    def test_phone_box_contact_is_planned_only_for_verified_placement_descent(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        arm = SimpleNamespace(
            arm_key="right", robot=SimpleNamespace(ee_link_name="hand"), pose=lambda: (np.zeros(3), Rotation.identity())
        )
        guard = SimpleNamespace(geometry=SimpleNamespace(colliders=[("r_thumb_tip",), ("r_wrist",)], margin=0.003))
        expert = SimpleNamespace(
            arm_mesh_guard=guard,
            table_hull=dict(name="table", hi=np.array([1, 1, 0])),
            grasp_hand={"right": np.zeros(20)},
            released=False,
            verified_lift=True,
            case=dict(phone_box_placement_contact=True),
        )

        def hull(expert, label, separate=False):
            value = dict(name=label, vertices=np.zeros((4, 3)), lo=np.zeros(3), hi=np.zeros(3))
            return [value] if separate else value

        with patch("scripts.dexhands.bench.hand_mesh_screen.object_hull", side_effect=hull):
            expert.telemetry = SimpleNamespace(mapping={"right": {"r_thumb_tip": "thumb"}})
            expert.grasp_digits = ("thumb", "index")
            PhoneTask.refresh_phone_guard(expert, arm)
            self.assertNotIn(("phone", "box"), guard.scene_allowed_pairs)
            expert.placement_descent = True
            expert.telemetry = SimpleNamespace(mapping={"right": {"r_thumb_tip": "thumb"}})
            expert.grasp_digits = ("thumb", "index")
            PhoneTask.refresh_phone_guard(expert, arm)
            self.assertIn(("phone", "box"), guard.scene_allowed_pairs)
            self.assertNotIn(("r_wrist", "box"), guard.scene_allowed_pairs)
            expert.verified_lift = False
            expert.telemetry = SimpleNamespace(mapping={"right": {"r_thumb_tip": "thumb"}})
            expert.grasp_digits = ("thumb", "index")
            PhoneTask.refresh_phone_guard(expert, arm)
            self.assertNotIn(("phone", "box"), guard.scene_allowed_pairs)

    def test_pivot_rejects_unknown_axis(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_phone import pivot_pose

        with self.assertRaises(ValueError):
            pivot_pose(np.zeros(3), Rotation.identity(), np.zeros(3), [0, 0, 0], 15)


class FolderFollowingTests(unittest.TestCase):
    def test_folder_guard_uses_the_configured_opposing_fingers(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench.wuji22_folder import FolderTask

        folder = dict(name="folder", vertices=np.zeros((8, 3)))
        guard = SimpleNamespace(
            geometry=SimpleNamespace(
                colliders=[
                    ("r_thumb_distal",),
                    ("r_index_finger_middle",),
                    ("r_middle_finger_middle",),
                    ("r_ring_finger_middle",),
                    ("r_palm",),
                ]
            )
        )
        arm = SimpleNamespace(arm_key="right")
        expert = FolderTask.__new__(FolderTask)
        expert.arm_mesh_guard = guard
        expert.active_arm = arm
        expert.grasp_hand = {}
        expert.table_hull = dict(name="table", hi=np.array([1, 1, 0]))
        expert.released = False
        expert.inserting_index = True
        expert.grasp_digits = ("thumb", "index", "middle")
        expert.telemetry = SimpleNamespace(
            mapping={
                "right": {
                    "r_thumb_distal": "thumb",
                    "r_index_finger_middle": "index",
                    "r_middle_finger_middle": "middle",
                    "r_ring_finger_middle": "ring",
                }
            }
        )
        with patch("scripts.dexhands.bench.hand_mesh_screen.object_hull", return_value=folder):
            expert.refresh_folder_guard(arm)
            self.assertEqual(
                set(guard.scene_allowed_pairs),
                {
                    ("r_thumb_distal", "folder"),
                    ("r_index_finger_middle", "folder"),
                    ("r_middle_finger_middle", "folder"),
                },
            )
            expert.grasp_digits = ("thumb", "index")
            expert.refresh_folder_guard(arm)
            self.assertNotIn(("r_middle_finger_middle", "folder"), guard.scene_allowed_pairs)
            expert.inserting_index = False
            expert.refresh_folder_guard(arm)
            self.assertEqual(guard.scene_allowed_pairs, [])

    def test_wrist_follow_keeps_contact_material_point_and_bounds_turn(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_folder import following_lift_pose

        tcp = np.array([0.22, -0.63, 0.86])
        anchor = np.array([0.24, -0.62, 0.84])
        r = Rotation.from_euler("xyz", [10, 20, 30], degrees=True)
        desired = Rotation.from_euler("x", -20, degrees=True) * r
        pt, rr = following_lift_pose(tcp, r, 0.004, anchor, desired)
        np.testing.assert_allclose(rr.inv().apply(anchor + [0, 0, 0.004] - pt), r.inv().apply(anchor - tcp), atol=1e-12)
        self.assertLessEqual(np.degrees((rr * r.inv()).magnitude()), 0.5 + 1e-10)


class SerialCupRouteTests(unittest.TestCase):
    def test_route_requires_finite_single_arm_segments_and_an_interior_entry(self):
        from scripts.dexhands.bench.wuji22_pinch_pour import serial_cup_route

        values = np.zeros((4, 14))
        values[1:, 0] = 0.1
        values[2:, 7] = 0.2
        values[3, 0] = 0.3
        route, entry = serial_cup_route(dict(joint_waypoints_rad=values.tolist(), entry_index=1))
        self.assertEqual(entry, 1)
        np.testing.assert_array_equal(route, values)
        for bad, entry in [(np.full((4, 14), np.nan), 1), (np.zeros((4, 13)), 1), (values, 0), (values, 3)]:
            with self.assertRaises(ValueError):
                serial_cup_route(dict(joint_waypoints_rad=bad.tolist(), entry_index=entry))
        values[1, 7] = 0.1
        with self.assertRaisesRegex(ValueError, "one arm"):
            serial_cup_route(dict(joint_waypoints_rad=values.tolist(), entry_index=1))


class CupUprightPoseTests(unittest.TestCase):
    def test_upright_compensation_reduces_tilt_and_keeps_cup_centroid_material_offset(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_pinch_pour import upright_lift_pose

        tcp = np.array([0.13, -0.34, 0.88])
        centre = np.array([0.128, -0.338, 0.87])
        hand = Rotation.from_euler("xyz", [10, 20, 30], degrees=True)
        cup = Rotation.from_euler("y", 17, degrees=True)
        point, orientation = upright_lift_pose(tcp, hand, centre, cup, 0.001)
        turn = orientation * hand.inv()
        self.assertLess(np.degrees((turn * cup).magnitude()), 17)
        self.assertLessEqual(np.degrees(turn.magnitude()), 3 + 1e-10)
        np.testing.assert_allclose(
            orientation.inv().apply(centre + [0, 0, 0.001] - point), hand.inv().apply(centre - tcp), atol=1e-12
        )


class CupUprightDeadbandTests(unittest.TestCase):
    def test_already_valid_cup_is_not_continuously_rotated(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_pinch_pour import upright_lift_pose

        tcp = np.array([0.1, -0.3, 0.9])
        centre = np.array([0.1, -0.3, 0.85])
        hand = Rotation.from_euler("xyz", [10, 20, 30], degrees=True)
        for tilt in [0, 5, 10]:
            point, rotation = upright_lift_pose(tcp, hand, centre, Rotation.from_euler("y", tilt, degrees=True), 0.001)
            np.testing.assert_allclose(point, tcp + [0, 0, 0.001], atol=1e-12)
            self.assertLess((rotation * hand.inv()).magnitude(), 1e-12)


class PinchFrameTests(unittest.TestCase):
    def test_closed_pad_midpoint_lands_on_material_point_despite_open_tcp(self):
        from scripts.dexhands.bench.wuji22_phone import pinch_tcp_target

        opened = dict(pinch_midpoint_hand_frame_m=[0.03, 0.08, -0.12], pinch_axis_hand_frame=[1, 0, 0])
        closed = dict(pinch_midpoint_hand_frame_m=[0.033, 0.079, -0.118], pinch_axis_hand_frame=[0.8, 0.6, 0])
        material = np.array([0.22, -0.637, 0.7255])
        tcp, rotation = pinch_tcp_target(opened, closed, material, [0, 0, -1], [1, 0, 0])
        root = tcp - rotation.apply(opened["pinch_midpoint_hand_frame_m"])
        np.testing.assert_allclose(root + rotation.apply(closed["pinch_midpoint_hand_frame_m"]), material, atol=1e-12)
        np.testing.assert_allclose(rotation.apply(closed["pinch_axis_hand_frame"]), [0, 0, -1], atol=1e-12)
        old_tcp, _ = pinch_tcp_target(opened, opened, material, [0, 0, -1], [1, 0, 0])
        np.testing.assert_array_equal(old_tcp, material)


class PhoneReleaseFeedbackTests(unittest.TestCase):
    def test_release_target_uses_real_half_length_and_preserves_rim_clearance(self):
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_phone import upright_release_target

        points = np.array([[x, y, z] for x in [-0.04, 0.04] for y in [-0.08175, 0.08175] for z in [-0.0066, 0.0066]])
        rotation = Rotation.from_euler("x", -90, degrees=True)
        box = np.array([0.3, -0.4, 0.7475])
        point = upright_release_target(box, 0.7775, points, rotation, 0.01, [1, 0, 0])
        self.assertAlmostEqual(point[0] + 0.08175, 0.303)
        self.assertAlmostEqual((rotation.apply(points) + point)[:, 2].min(), 0.7875)
        np.testing.assert_array_equal(box, [0.3, -0.4, 0.7475])

    def test_failed_measured_recentering_never_reports_arrival(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        arm = SimpleNamespace(
            arm_key="right",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.array([0.35, -0.4, 0.9]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        move = Mock(side_effect=lambda *args: iter(()))
        expert = SimpleNamespace(
            check_held=lambda: None,
            object=lambda label: (np.array([0.35, -0.4, 0.86]),),
            planners={"right": SimpleNamespace(goal_cache={})},
            closed_hand=np.zeros(20),
            move=move,
            wait_pose=lambda *args, **kw: iter(()),
        )
        with self.assertRaisesRegex(GraspFailure, "measured_phone_centroid_stalled"):
            list(PhoneTask.recentre_phone(expert, arm, np.array([0.22, -0.4, 0.86]), "release"))
        self.assertEqual(move.call_count, 12)

    def test_measured_recentering_continues_past_twelve_actual_progress_steps(self):
        from types import SimpleNamespace

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        position = np.zeros(3)
        moves = []
        arm = SimpleNamespace(
            arm_key="right",
            q=lambda: np.zeros(7),
            grasp_point=lambda: position.copy(),
            pose=lambda: (position.copy(), Rotation.identity()),
        )

        def move(arm, goal, *args):
            delta = goal - position
            position[:] += delta * min(1.0, 0.001 / np.linalg.norm(delta))
            moves.append(position.copy())
            yield {}

        expert = SimpleNamespace(
            check_held=lambda: None,
            object=lambda label: (position.copy(),),
            planners={"right": SimpleNamespace(goal_cache={})},
            closed_hand=np.zeros(20),
            move=move,
            wait_pose=lambda *args, **kw: iter(()),
        )
        list(PhoneTask.recentre_phone(expert, arm, np.array([0, 0, 0.025]), "descent"))
        self.assertGreater(len(moves), 12)
        self.assertLessEqual(abs(position[2] - 0.025), 0.003)

    def test_unused_reset_is_applied_to_every_closure_waypoint(self):
        import inspect
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench.contact_control import ClosureTrajectory
        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        # Exercise the production setup with an explicit stale unused-digit path.
        source = inspect.getsource(PhoneTask.__init__)
        block = source[source.index('        waypoints = self.case.get("closure_path_rad")') :]
        block = block[: block.index("        self.hand_mesh_screen")]
        opened, closed = np.zeros(20), np.r_[np.ones(8) * 0.2, np.zeros(12)]
        old_path = np.array([opened, closed])
        old_path[:, 8:] = 0.3
        expert = SimpleNamespace(case={"closure_path_rad": old_path.tolist()}, open_hand=opened, closed_hand=closed)
        contract = {"hands": {"right": {"joints": [str(i) for i in range(20)]}}}
        with patch(
            "scripts.g1d.dexterous_prop_adapter.validate_hand_target", side_effect=lambda row, _: row["positions_rad"]
        ):
            exec(
                inspect.cleandoc(block),
                {
                    "self": expert,
                    "np": np,
                    "contract": contract,
                    "ClosureTrajectory": ClosureTrajectory,
                    "unused": list(range(8, 20)),
                },
            )
        np.testing.assert_array_equal(expert.closure_path.values[:, 8:], 0)
        np.testing.assert_array_equal(old_path[:, 8:], 0.3)
        np.testing.assert_array_equal(expert.closure_path.target(1), closed)

    def test_phone_release_lean_follows_the_intended_landing_direction(self):
        from scripts.dexhands.bench.wuji22_phone import release_lean_rotation

        for direction in [[-1, 0, 0], [0, 1, 0]]:
            tilted = release_lean_rotation(Rotation.identity(), direction, 15)
            vertical = tilted.apply([0, 0, 1])
            self.assertGreater(np.dot(vertical, direction), 0)
            self.assertAlmostEqual(np.degrees(tilted.magnitude()), 15)
        original = Rotation.from_euler("z", 0.2)
        self.assertIs(release_lean_rotation(original, None, 0), original)
        for direction, angle in [([0, 0, 0], 15), ([0, 0, 1], 15), ([-1, 0, 0], 31)]:
            with self.assertRaises(ValueError):
                release_lean_rotation(original, direction, angle)

    def test_phone_withdrawal_reuses_verified_above_pose(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        arm = SimpleNamespace(
            arm_key="right", grasp_point=lambda: np.zeros(3), pose=lambda: (np.zeros(3), Rotation.identity())
        )
        above, above_rotation = np.array([0.42, -0.4, 0.93]), Rotation.from_euler("z", 0.1)

        def completed(value):
            yield from []
            return value

        expert = PhoneTask.__new__(PhoneTask)
        expert.grip_actions = lambda: completed((arm, np.zeros(3), Rotation.identity()))
        expert.transfer_phone = lambda *args: completed((above.copy(), above_rotation))
        expert.recentre_phone = lambda *args: completed((above - [0, 0, 0.08], Rotation.from_euler("z", 0.12)))
        expert.case = {"phone_cartesian_descent": True}
        expert.object = lambda label: (np.zeros(3), Rotation.identity(), np.ones(3), 0, 0.8)
        expert.env = SimpleNamespace(phone_monitor=SimpleNamespace(phone={"points_local": [[0, 0, 0]]}))
        expert.planning_reports = {}
        expert.refresh_phone_guard = Mock()
        expert.gate = SimpleNamespace(acquired={"target"}, lifted={"target"})
        expert.grasp_hand = {"right": np.zeros(20)}
        expert.open_hand = np.zeros(20)
        expert.release_phone = lambda *args: iter(())
        expert.move = Mock(side_effect=RuntimeError("withdrawal planned"))
        with patch("scripts.datagen.original_phone_geometry.resting_support", return_value=(Rotation.identity(), {})):
            with self.assertRaisesRegex(RuntimeError, "withdrawal planned"):
                list(expert.actions())
        np.testing.assert_array_equal(expert.move.call_args.args[1], above)
        self.assertLess((expert.move.call_args.args[2] * above_rotation.inv()).magnitude(), 1e-12)

    def test_phone_descent_routes_to_measured_centroid_correction(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_phone import PhoneTask

        expert = PhoneTask.__new__(PhoneTask)
        arm = SimpleNamespace(
            arm_key="right", grasp_point=lambda: np.zeros(3), pose=lambda: (np.zeros(3), Rotation.identity())
        )

        def grip():
            yield from []
            return arm, np.zeros(3), Rotation.identity()

        def transfer(*args):
            yield from []
            return np.array([0, 0, 1]), Rotation.identity()

        expert.grip_actions = grip
        expert.transfer_phone = transfer
        expert.case = {"phone_cartesian_descent": True}
        expert.planning_reports = {}
        expert.refresh_phone_guard = Mock()
        expert.object = lambda label: (np.zeros(3), Rotation.identity(), np.ones(3), 0, 0.8)
        expert.env = SimpleNamespace(phone_monitor=SimpleNamespace(phone={"points_local": [[0, 0, 0]]}))
        expert.recentre_phone = Mock(side_effect=RuntimeError("measured descent"))
        with patch("scripts.datagen.original_phone_geometry.resting_support", return_value=(Rotation.identity(), {})):
            with self.assertRaisesRegex(RuntimeError, "measured descent"):
                list(expert.actions())
            np.testing.assert_allclose(expert.recentre_phone.call_args.args[1], [0, 0, 0.84])
            self.assertEqual(expert.recentre_phone.call_args.args[2], "lower_phone_clear_of_box_rim")
            expert.case = {}
            expert.closed_hand = np.zeros(20)
            expert.move = Mock(side_effect=RuntimeError("original descent"))
            with self.assertRaisesRegex(RuntimeError, "original descent"):
                list(expert.actions())


if __name__ == "__main__":
    unittest.main()


def test_screw_scene_preserves_original_collision_pieces():
    from types import SimpleNamespace
    from unittest.mock import patch

    from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

    expert = BimanualScrewProbe.__new__(BimanualScrewProbe)
    expert.case = {"screw_asset_label": "bottle"}
    expert.arm_mesh_guard = SimpleNamespace()
    expert.planning_reports = {}
    table = {"name": "native_table"}
    bottle = {"name": "bottle", "vertices": [[0, 0, 0]]}
    cap = {"name": "bottle", "vertices": [[0, 0, 1]]}
    with (
        patch("scripts.dexhands.bench.hand_mesh_screen.native_table", return_value=(table, [])),
        patch("scripts.dexhands.bench.hand_mesh_screen.object_hull", return_value=[bottle, cap]) as source,
    ):
        expert.refresh_screw_scene_geometry()
    source.assert_called_once_with(expert, "bottle", separate=True)
    assert expert.arm_mesh_guard.scene_obstacles == (table, bottle, cap)
    assert bottle["name"] == cap["name"] == "target"
    assert expert.planning_reports["screw_scene_geometry"]["collision_pieces"] == 2


def test_phone_lift_follows_measured_turn_about_the_grasp_feature():
    from types import SimpleNamespace

    import pytest

    from scripts.dexhands.bench.wuji22_phone import PhoneTask

    expert = PhoneTask.__new__(PhoneTask)
    expert.case = {"phone_lift_follow_gain": 1.0}
    expert.phone_lift_reference = (Rotation.identity(), Rotation.identity())
    object_rotation = Rotation.from_euler("x", 12, degrees=True)
    expert.object = lambda label: (np.array([0, 0, 1]), object_rotation)
    expert.telemetry = SimpleNamespace(sample=lambda: {"target": {"grasp_feature_local_m": [0, 0.05, 0]}})
    tcp = np.array([0, 0.05, 1.02])
    arm = SimpleNamespace(grasp_point=lambda: tcp.copy(), pose=lambda: (tcp.copy(), Rotation.identity()))
    point, rotation = expert.lift_pose_target(arm, tcp + [0, 0, 0.001], Rotation.identity())
    assert rotation.magnitude() == pytest.approx(np.radians(0.5))
    anchor = np.array([0, 0, 1]) + object_rotation.apply([0, 0.05, 0])
    assert np.allclose(point - [0, 0, 0.001], anchor + rotation.apply(tcp - anchor))
    expert.case = {}
    point, rotation = expert.lift_pose_target(arm, tcp + [0, 0, 0.001], Rotation.identity())
    assert np.allclose(point, tcp + [0, 0, 0.001])
    assert rotation.magnitude() == 0
    expert.case = {"phone_lift_hand_orientation_xyzw": Rotation.from_euler("x", -5, degrees=True).as_quat()}
    point, rotation = expert.lift_pose_target(arm, tcp + [0, 0, 0.001], Rotation.identity())
    assert rotation.as_rotvec()[0] == pytest.approx(-np.radians(0.5))
    expert.case = {"phone_lift_hand_orientation_xyzw": [0, 0, 0, 2]}
    with pytest.raises(ValueError, match="unit phone lift"):
        expert.lift_pose_target(arm, tcp, Rotation.identity())
    expert.case = {"phone_lift_follow_gain": float("nan")}
    with pytest.raises(ValueError, match="wrist-follow"):
        expert.lift_pose_target(arm, tcp, Rotation.identity())


def test_screw_contact_height_moves_with_the_cap_axis_only():
    from types import SimpleNamespace

    import pytest

    from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

    expert = BimanualScrewProbe.__new__(BimanualScrewProbe)
    rotation = Rotation.from_euler("y", 20, degrees=True)
    centre = np.array([0.1, -0.4, 0.9])
    expert.telemetry = SimpleNamespace(bodies=lambda: {"bottle": (centre, rotation), "cap": (centre, rotation)})
    expert.case = {"cap_grasp_raise_m": 0.004}
    assert np.allclose(expert.contact_centre("right"), centre + rotation.apply([0, 0, 0.004]))
    assert np.allclose(expert.contact_centre("left"), centre)
    expert.case = {}
    assert np.allclose(expert.contact_centre("right"), centre)
    expert.case = {"cap_grasp_raise_m": 0.004, "cap_grasp_offset_m": [0.01, -0.002, 0]}
    assert np.allclose(expert.contact_centre("right"), centre + rotation.apply([0.01, -0.002, 0.004]))
    expert.case = {"cap_grasp_raise_m": float("nan")}
    with pytest.raises(ValueError, match="contact height"):
        expert.contact_centre("right")


def test_phone_normal_entry_plans_the_configured_closed_hand_lift_pose():
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    import pytest

    from scripts.dexhands.bench.wuji22_phone import PhoneTask

    guard = SimpleNamespace(planning_hand_targets={})
    calls = []
    clearance_obstacles = []

    def solve(point, rotation):
        calls.append((point.copy(), rotation, guard.planning_hand_targets["right_hand"].copy()))
        return np.zeros(7)

    planner = SimpleNamespace(solve=solve, last_report={})
    arm = SimpleNamespace(arm_key="right_arm", grip_key="right_hand", q=lambda: np.zeros(7))
    lift_rotation = Rotation.from_euler("x", 5, degrees=True)
    expert = SimpleNamespace(
        active_arm=arm,
        hold={"right_arm": np.zeros(7)},
        hand={"right_hand": np.zeros(20)},
        prop_label="phone",
        expected_task="g1d_put_phone_into_the_box",
        object=lambda label: (np.zeros(3), Rotation.identity(), np.ones(3), 0, 1),
        pinch_plan={
            "axis_sign": 1,
            "yaw_deg": 0,
            "frame": "closed_pad",
            "object_point_local_m": [0, 0, 0],
            "approach_offset_m": [0.03, 0, 0.04],
            "hover_height_m": 0.01,
            "lift_height_m": 0.08,
        },
        case={
            "hand_proposal": {},
            "closed_proposal": {},
            "forehand_grasp_frame": {"orientation_xyzw": [0, 0, 0, 1], "grasp_reference_hand_frame_m": [0, 0, 0]},
            "phone_lift_hand_orientation_xyzw": lift_rotation.as_quat(),
        },
        open_hand=np.zeros(20),
        closed_hand=np.ones(20),
        table_hull={},
        grasp_digits={"thumb", "index", "middle"},
        hand_mesh_screen=SimpleNamespace(
            clear=lambda *args, **kwargs: (clearance_obstacles.append(args[3]) or True, None)
        ),
        arm_mesh_guard=guard,
        planners={"right_arm": planner},
        planning_reports={},
        check_held=Mock(side_effect=RuntimeError("stop after planning")),
    )
    with (
        patch(
            "scripts.dexhands.bench.hand_mesh_screen.object_hull",
            side_effect=lambda expert, label, *, separate: [{"name": label, "part": 0}, {"name": label, "part": 1}],
        ),
        patch("scripts.g1d.dexterous_prop_adapter.validate_forehand_frame", return_value={}),
    ):
        actions = PhoneTask.grip_actions(expert)
        next(actions)
        with pytest.raises(RuntimeError, match="stop after planning"):
            next(actions)
    assert len(calls) == 4
    assert all(rotation.magnitude() == 0 for _, rotation, _ in calls[:3])
    assert (calls[-1][1] * lift_rotation.inv()).magnitude() < 1e-12
    assert calls[-1][0][2] == 0.08
    assert np.all(calls[-1][2] == 1)
    assert all(np.all(hand == 0) for _, _, hand in calls[:3])

    assert clearance_obstacles
    assert all(len(obstacles) == 7 for obstacles in clearance_obstacles)
    assert all(sum(hull.get("name") == "cradle" for hull in obstacles) == 2 for obstacles in clearance_obstacles)


def test_cup_outward_shoulder_bound_is_optional_and_stays_inside_native_limits():
    from types import SimpleNamespace

    from scripts.dexhands.bench.wuji22_pinch_pour import set_shoulder_roll_upper

    planner = SimpleNamespace(lower=np.full(7, -1.5), upper=np.full(7, 1.5))
    set_shoulder_roll_upper(planner, {})
    np.testing.assert_array_equal(planner.upper, np.full(7, 1.5))
    set_shoulder_roll_upper(planner, {"shoulder_roll_upper_rad": -0.1})
    assert planner.upper[1] == -0.1
    for value in [float("nan"), -2.0, 1.6]:
        try:
            set_shoulder_roll_upper(planner, {"shoulder_roll_upper_rad": value})
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid shoulder planning bound accepted")
    assert planner.upper[1] == -0.1


def test_above_cap_route_translates_at_height_before_descent():
    import pytest

    from scripts.dexhands.bench.prop_probe import screw_approach_offsets

    route = screw_approach_offsets("right", {"approach_mode": "above_then_lower", "hover_m": 0.1}, [0.08, 0, 0])
    np.testing.assert_allclose(route[0][0], [0.08, 0, 0.1])
    np.testing.assert_allclose(route[1][0], [0, 0, 0.1])
    assert [phase for _, phase in route] == ["hover", "above"]
    for vertical in [-0.02, 0.015]:
        level = screw_approach_offsets(
            "right", {"approach_mode": "above_then_lower", "hover_m": 0.1}, [0.04, 0, vertical]
        )
        assert level[0][0][2] == level[1][0][2]
        assert level[0][0][2] >= 0.1

    legacy = screw_approach_offsets("left", {}, [-0.08, 0, 0])
    np.testing.assert_allclose(legacy[1][0], [-0.08, 0, 0])
    with pytest.raises(ValueError, match="right cap hand"):
        screw_approach_offsets("left", {"approach_mode": "above_then_lower"}, [-0.08, 0, 0])
    with pytest.raises(ValueError, match="Unknown"):
        screw_approach_offsets("right", {"approach_mode": "unknown"}, [0.08, 0, 0])


def test_tracked_closure_follows_small_motion_and_retains_slip_guard():
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest

    from scripts.dexhands.bench.grasp_gate import GraspFailure
    from scripts.dexhands.bench.wuji22_phone import PhoneTask

    expert = PhoneTask.__new__(PhoneTask)
    names = ["r_thumb_" + str(i) for i in range(4)] + ["r_index_" + str(i) for i in range(4)]
    arm = SimpleNamespace(arm_key="right", grip_key="right_hand", robot=SimpleNamespace(gripper_joints_name=names))
    expert.hand = {"right_hand": np.zeros(8)}
    expert.open_hand, expert.closed_hand = np.zeros(8), np.full(8, 0.4)
    expert.pinch_plan = {"follow_object_pose_during_close": True}
    expert.closure_path = None
    expert.env = SimpleNamespace(take_action_cnt=[0])
    expert.gate = SimpleNamespace(sample=Mock(return_value=False))
    expert.check_held = Mock()
    expert.telemetry = SimpleNamespace(sample=lambda: {"target": dict(fingers=[], sensor_error=None)})
    centre = np.zeros(3)
    expert.object = lambda label: (centre.copy(), Rotation.identity())
    expert.command = lambda arm, point, rotation, hand: point.copy()
    actions = expert.close_pinch(arm, np.zeros(3), Rotation.identity())
    np.testing.assert_allclose(next(actions), [0, 0, 0])
    centre[1] = 0.005
    np.testing.assert_allclose(next(actions), [0, 0.005, 0])
    centre[1] = 0.011
    with pytest.raises(GraspFailure, match="displaced_during_close"):
        next(actions)


def test_prop_timing_scales_reference_frames_without_changing_goal():
    from unittest.mock import patch

    from scripts.dexhands.bench.joint_segments import JointSegments
    from scripts.dexhands.bench.wuji22_phone import PhoneTask

    expert = PhoneTask.__new__(PhoneTask)
    expert.expected_task = "g1d_folder_return_to_rack"
    expert.prop_motion_time_scale = 0.5
    goal, rotation, hand = object(), object(), object()
    with patch.object(JointSegments, "move", return_value=iter(["action"])) as move:
        assert list(expert.move("arm", goal, rotation, hand, 120, "transfer")) == ["action"]
    assert move.call_args.args == ("arm", goal, rotation, hand, 60, "transfer")


def test_phone_follow_rotates_fixed_reachable_lift_reference():
    from types import SimpleNamespace
    from unittest.mock import patch

    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.wuji22_phone import PhoneTask

    identity = Rotation.identity()
    turn = Rotation.from_euler("y", 20, degrees=True)
    hint = Rotation.from_euler("y", 10, degrees=True)
    expert = PhoneTask.__new__(PhoneTask)
    expert.case = {"phone_lift_follow_gain": 1.0, "phone_lift_hand_orientation_xyzw": hint.as_quat().tolist()}
    expert.phone_lift_reference = (identity, identity)
    expert.object = lambda _: (np.zeros(3), turn)
    expert.telemetry = SimpleNamespace(sample=lambda: {"target": {"grasp_feature_local_m": [0, 0, 0]}})
    arm = SimpleNamespace(pose=lambda: (np.zeros(3), identity), grasp_point=lambda: np.zeros(3))
    with patch("scripts.dexhands.bench.wuji22_phone.pivot_pose", return_value=(np.zeros(3), identity)) as pivot:
        expert.lift_pose_target(arm, np.array([0.0, 0.0, 0.01]), identity)
    desired = Rotation.from_rotvec(pivot.call_args.args[3])
    assert np.degrees((desired * (turn * hint).inv()).magnitude()) < 1e-8


class CupMeasuredPoseTests(unittest.TestCase):
    def test_feedback_moves_about_measured_cup_centre_with_bounded_steps(self):
        from scripts.dexhands.bench.wuji22_pinch_pour import bounded_cup_pose_target

        centre = np.array([0.1, 0.2, 0.8])
        tcp = centre + [0.04, 0, 0]
        goal = Rotation.from_euler("y", 17, degrees=True)
        point, rotation, errors = bounded_cup_pose_target(
            centre, Rotation.identity(), tcp, Rotation.identity(), centre + [0, 0, 0.02], goal
        )
        self.assertAlmostEqual(np.degrees(rotation.magnitude()), 3)
        np.testing.assert_allclose(point - rotation.apply(tcp - centre), centre + [0, 0, 0.003])
        self.assertAlmostEqual(errors["rotation_error_deg"], 17)

    def test_feedback_preserves_a_correct_measured_pose(self):
        from scripts.dexhands.bench.wuji22_pinch_pour import bounded_cup_pose_target

        centre = np.array([0, 0, 0.8])
        cup = Rotation.from_euler("y", 95, degrees=True)
        hand = Rotation.from_euler("xyz", [0.2, 0.3, 0.4])
        tcp = centre + [0.02, -0.03, 0.04]
        point, rotation, errors = bounded_cup_pose_target(centre, cup, tcp, hand, centre, cup)
        np.testing.assert_allclose(point, tcp)
        self.assertLess((rotation * hand.inv()).magnitude(), 1e-12)
        self.assertEqual(errors["position_error_m"], 0)


def test_phone_can_keep_loaded_grasp_orientation_while_retaining_ik_hint():
    from types import SimpleNamespace

    from scripts.dexhands.bench.wuji22_phone import PhoneTask, phone_lift_rotation

    identity = Rotation.identity()
    hint = Rotation.from_euler("y", 17.5, degrees=True)
    expert = PhoneTask.__new__(PhoneTask)
    expert.case = dict(
        phone_lift_follow_gain=1.0,
        phone_lift_hand_orientation_xyzw=hint.as_quat().tolist(),
        phone_lift_preserve_measured_orientation=True,
    )
    expert.phone_lift_reference = (identity, identity)
    expert.object = lambda _: (np.zeros(3), identity)
    expert.telemetry = SimpleNamespace(sample=lambda: {"target": {"grasp_feature_local_m": [0, 0, 0]}})
    arm = SimpleNamespace(pose=lambda: (np.zeros(3), identity), grasp_point=lambda: np.zeros(3))
    point, orientation = expert.lift_pose_target(arm, np.array([0.0, 0.0, 0.01]), identity)
    np.testing.assert_allclose(point, [0, 0, 0.01])
    assert orientation.magnitude() < 1e-12
    assert (phone_lift_rotation(expert.case, identity) * hint.inv()).magnitude() < 1e-12


def test_cup_feedback_ik_is_tighter_than_its_small_correction_and_restores_limits():
    from types import SimpleNamespace

    import pytest

    from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

    expert = OpposedPinchPour.__new__(OpposedPinchPour)
    planner = SimpleNamespace(position_tolerance_m=0.004, angle_tolerance_deg=4)
    arm = SimpleNamespace(arm_key="left")
    expert.planners = {"left": planner}

    def correction(*args):
        assert planner.position_tolerance_m == 0.0005
        assert planner.angle_tolerance_deg == 0.5
        yield {"motor": "corrected"}
        raise RuntimeError("native stop")

    expert._settle_measured_cup_pose = correction
    actions = expert.settle_measured_cup_pose(arm, None, None)
    assert next(actions) == {"motor": "corrected"}
    with pytest.raises(RuntimeError, match="native stop"):
        next(actions)
    assert (planner.position_tolerance_m, planner.angle_tolerance_deg) == (0.004, 4)
