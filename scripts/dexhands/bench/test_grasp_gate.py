"""Missed, tossed or slipping cups must never admit the pour phase."""

from types import SimpleNamespace
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.beans_demo import CupPour
from scripts.dexhands.bench.grasp_gate import GraspFailure, GraspGate


def row(height=0.0, fingers=None, relative=None):
    return dict(
        height=height,
        fingers=["thumb", "index"] if fingers is None else fingers,
        relative=[0, 0, 0.065] if relative is None else relative,
        upright_deg=0.0,
        sensor_error=None,
    )


class GateTests(unittest.TestCase):
    def test_persistent_contact_hold_requires_prior_loaded_acquisition(self):
        gate = GraspGate(
            hold_frames=2, held_contact_field="contact_fingers", required_digits={"target": ["thumb", "index"]}
        )
        passive = dict(row(fingers=[]), contact_fingers=["thumb", "index"])
        for step in range(2):
            self.assertFalse(gate.sample("target", step, passive, "grip"))
        with self.assertRaisesRegex(GraspFailure, "loaded_grasp_not_confirmed"):
            gate.require_held("target", passive)
        loaded = dict(row(), contact_fingers=["thumb", "index"])
        for step in range(2, 4):
            gate.sample("target", step, loaded, "grip")
        gate.require_held("target", passive)
        self.assertEqual(passive["fingers"], [])
        for invalid in [
            dict(passive, contact_fingers=["thumb"]),
            dict(passive, contact_fingers=[]),
            dict(passive, sensor_error="missing native report"),
        ]:
            with self.assertRaisesRegex(GraspFailure, "native_finger_contact_lost"):
                gate.require_held("target", invalid)
        with self.assertRaisesRegex(GraspFailure, "measured_cup_slip"):
            gate.require_held("target", dict(passive, relative=[0.02, 0, 0.065]))
        with self.assertRaises(ValueError):
            GraspGate(held_contact_field="unverified_contact")

    def test_opt_in_carry_load_transfer_preserves_contact_opposition_and_slip(self):
        gate = GraspGate(
            hold_frames=2,
            required_digits={"target": ["thumb", "index", "middle"]},
            held_contact_field="contact_fingers",
            allow_finger_load_transfer=True,
        )
        loaded = dict(row(fingers=["thumb", "index", "middle"]), contact_fingers=["thumb", "index", "middle"])
        transferred = dict(loaded, fingers=["thumb", "middle"], height=0.06)
        self.assertFalse(gate.sample("target", 0, transferred, "grip"))
        self.assertFalse(gate.sample("target", 1, loaded, "grip"))
        self.assertTrue(gate.sample("target", 2, loaded, "grip"))
        gate.require_held("target", transferred)
        self.assertFalse(gate.sample("target", 3, transferred, "lift"))
        self.assertTrue(gate.sample("target", 4, transferred, "lift"))
        for invalid in [
            dict(transferred, fingers=["thumb"]),
            dict(transferred, fingers=["index", "middle"]),
            dict(transferred, contact_fingers=["thumb", "middle"]),
            dict(transferred, sensor_error="missing report"),
        ]:
            with self.assertRaisesRegex(GraspFailure, "native_finger_contact_lost"):
                gate.require_held("target", invalid)
            self.assertFalse(gate.sample("target", 5, invalid, "lift"))
            gate.last_step.clear()
        with self.assertRaisesRegex(GraspFailure, "measured_cup_slip"):
            gate.require_held("target", dict(transferred, relative=[0.02, 0, 0.065]))
        with self.assertRaisesRegex(GraspFailure, "measured_lift_lost"):
            gate.require_held("target", dict(transferred, height=0.01), airborne=True)

    def test_registered_two_digit_requirement_can_allow_a_supplemental_contact(self):
        required = {"target": ["thumb", "index"]}
        allowed = {"target": ["thumb", "index", "middle"]}
        gate = GraspGate(hold_frames=2, required_digits=required, allowed_digits=allowed)
        self.assertFalse(gate.sample("target", 1, row(), "grip"))
        self.assertTrue(gate.sample("target", 2, row(), "grip"))
        with self.assertRaises(GraspFailure):
            gate.require_held("target", row(fingers=["index", "middle"]))
        with self.assertRaises(ValueError):
            GraspGate(required_digits={"target": ["thumb", "ring"]}, allowed_digits=allowed)

    def test_selected_three_finger_group_requires_every_loaded_digit(self):
        gate = GraspGate(hold_frames=1, required_digits={"target": ["thumb", "index", "middle"]})
        row = dict(fingers=["thumb", "index"], sensor_error=None, upright_deg=0, height=0.1, relative=[0, 0, 0])
        self.assertFalse(gate.sample("target", 1, row, "grip"))
        row["fingers"].append("middle")
        self.assertTrue(gate.sample("target", 2, row, "grip"))
        row["fingers"].remove("middle")
        with self.assertRaises(GraspFailure):
            gate.require_held("target", row)

    def test_folder_can_hang_during_lift_but_contacts_and_clearance_still_required(self):
        folder = GraspGate(hold_frames=3, max_upright_deg=None)
        cup = GraspGate(hold_frames=3)
        for gate in [folder, cup]:
            for step in range(3):
                gate.sample("target", step, row(), "grip")
        hanging = row(height=0.06)
        hanging["upright_deg"] = 80
        for step in range(3, 6):
            accepted = folder.sample("target", step, hanging, "lift")
            self.assertFalse(cup.sample("target", step, hanging, "lift"))
        self.assertTrue(accepted)
        self.assertEqual(hanging["upright_deg"], 80)
        weak = GraspGate(hold_frames=1, max_upright_deg=None)
        weak.acquired.add("target")
        self.assertFalse(weak.sample("target", 0, row(height=0.01), "lift"))
        self.assertFalse(weak.sample("target", 1, row(height=0.06, fingers=["thumb"]), "lift"))

    def test_close_anchors_arm_and_rejects_a_displaced_cup(self):
        centres = iter([np.zeros(3), np.zeros(3), np.array([0.02, 0, 0])])
        points = []
        expert = SimpleNamespace(
            phase="initial",
            hand={"hand": np.zeros(20)},
            check_held=lambda: None,
            object=lambda _: (next(centres), None, None, 0.0, None),
            command=lambda arm, point, *args: points.append(point.copy()) or {},
        )
        actions = CupPour.close_live(
            expert, SimpleNamespace(grip_key="hand"), "source_cup", Rotation.identity(), np.ones(20), 3, "close"
        )
        next(actions)
        with self.assertRaisesRegex(GraspFailure, "cup_displaced_during_close"):
            next(actions)
        np.testing.assert_allclose(points[0], [0, 0, 0.065])

    def test_fallen_or_tipped_unheld_cup_stops_immediately(self):
        gate = GraspGate()
        with self.assertRaisesRegex(GraspFailure, "cup_fallen"):
            gate.require_present("target_cup", row(-0.1))
        tipped = row()
        tipped["upright_deg"] = 45
        with self.assertRaisesRegex(GraspFailure, "unheld_cup_tipped"):
            gate.require_present("target_cup", tipped)
        gate.require_present("source_cup", row(0.13))

    def test_position_servo_settles_without_limit_relaxation(self):
        expert = SimpleNamespace(hold={"arm": np.zeros(7)}, hand={}, velocity={"arm": np.zeros(7)})
        arm = SimpleNamespace(
            arm_key="arm",
            grip_key="hand",
            cols=list(range(7)),
            key=SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-3.0, 3.0]] * 7]))),
            ik=lambda *args: np.ones(7) * 0.3,
        )
        previous_velocity = np.zeros(7)
        for _ in range(300):
            CupPour.command(expert, arm, np.zeros(3), Rotation.identity(), np.zeros(20))
            velocity = expert.velocity["arm"]
            self.assertLessEqual(np.abs(velocity).max(), 0.4 + 1e-9)
            self.assertLessEqual(np.abs(velocity - previous_velocity).max(), 0.6 / 30 + 1e-9)
            self.assertLessEqual(expert.hold["arm"].max(), 0.3 + 1e-9)
            previous_velocity = velocity.copy()
        np.testing.assert_allclose(expert.hold["arm"], 0.3, atol=1e-5)

    def test_thumb_first_profile_keeps_vendor_joint_targets_unchanged(self):
        from scripts.dexhands.bench.beans_thumbfirst import profile_for
        from scripts.dexhands.cup_grasp_demo import HANDS

        for model in ["g1d_wuji_hand2_1", "g1d_wuji_hand2_2"]:
            original = HANDS[model]
            variant = profile_for(model, original)
            self.assertEqual(variant.thumb_first, 4)
            self.assertEqual(original.thumb_first, 0)
            np.testing.assert_array_equal(variant.closed, original.closed)
            np.testing.assert_array_equal(variant.preshape, original.preshape)
        self.assertIs(profile_for("g1d_sharpa_wave", HANDS["g1d_sharpa_wave"]), HANDS["g1d_sharpa_wave"])

    def test_hand_pose_must_converge_before_closing(self):
        expert = SimpleNamespace(
            phase="initial",
            check_held=lambda: None,
            profile=SimpleNamespace(preshape=np.zeros(20)),
            hand={"right_hand": np.zeros(20)},
            command=lambda *args: {},
        )
        arm = SimpleNamespace(
            grip_key="right_hand", grasp_point=lambda: np.zeros(3), pose=lambda: (np.zeros(3), Rotation.identity())
        )
        with self.assertRaisesRegex(GraspFailure, "grasp_pose_not_reached"):
            list(CupPour.wait_pose(expert, arm, "source_cup", np.ones(3) * 0.1, Rotation.identity(), frames=3))
        self.assertEqual(expert.phase, "verify_pose_source_cup")
        actions = list(CupPour.wait_pose(expert, arm, "source_cup", np.zeros(3), Rotation.identity(), frames=3))
        self.assertEqual(len(actions), 2)
        arm.grasp_point = lambda: np.array([0.003, 0, 0])
        arm.pose = lambda: (np.zeros(3), Rotation.from_euler("z", 2, degrees=True))
        self.assertEqual(len(list(CupPour.wait_pose(expert, arm, "folder", np.zeros(3), Rotation.identity(), 3))), 2)
        expert.pose_position_tolerance_m = 0.001
        expert.pose_angle_tolerance_deg = 1.0
        with self.assertRaisesRegex(GraspFailure, "grasp_pose_not_reached"):
            list(CupPour.wait_pose(expert, arm, "folder", np.zeros(3), Rotation.identity(), 3))

    def test_airborne_cup_without_contact_is_not_a_grasp(self):
        gate = GraspGate()
        for step in range(30):
            self.assertFalse(gate.sample("source_cup", step, row(0.15, fingers=[]), "grip"))
        self.assertFalse(gate.acquired)
        with self.assertRaises(GraspFailure):
            gate.require_pour({"source_cup": row(0.15), "target_cup": row(0.15)})

    def test_duplicate_measurements_do_not_create_a_stable_window(self):
        gate = GraspGate()
        for _ in range(30):
            self.assertFalse(gate.sample("source_cup", 0, row(), "grip"))
        self.assertFalse(gate.acquired)

    def test_both_native_holds_and_measured_lifts_are_required(self):
        gate = GraspGate()
        for label in ["source_cup", "target_cup"]:
            for step in range(15):
                gate.sample(label, step, row(), "grip")
            for step in range(15, 30):
                gate.sample(label, step, row(0.06), "lift")
            if label == "source_cup":
                with self.assertRaises(GraspFailure):
                    gate.require_pour({label: row(0.06)})
        gate.require_pour({label: row(0.06) for label in gate.lifted})
        with self.assertRaises(GraspFailure):
            gate.require_held("source_cup", row(0.06, fingers=[]), airborne=True)
        with self.assertRaises(GraspFailure):
            gate.require_held("source_cup", row(0.06, relative=[0.02, 0, 0.065]), airborne=True)

    def test_contact_sensor_failure_and_insufficient_lift_are_rejected(self):
        gate = GraspGate()
        bad = row()
        bad["sensor_error"] = "missing native callbacks"
        for step in range(20):
            self.assertFalse(gate.sample("source_cup", step, bad, "grip"))
        for step in range(20, 40):
            gate.sample("source_cup", step, row(), "grip")
        for step in range(40, 70):
            self.assertFalse(gate.sample("source_cup", step, row(0.003), "lift"))
        self.assertFalse(gate.lifted)


if __name__ == "__main__":
    unittest.main()
