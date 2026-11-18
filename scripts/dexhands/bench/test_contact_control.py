import unittest

import numpy as np

from scripts.dexhands.bench.contact_control import (
    ClosureTrajectory,
    ContactClosure,
    contact_patch_anchor,
    grasp_feature_relative,
    tracking_bias,
)


class ContactControlTests(unittest.TestCase):
    def test_measured_stop_overshoot_never_becomes_an_out_of_range_motor_anchor(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        limits = np.array([[-1.047, 1.57]] * 5)
        closure = ContactClosure(names, confirmation_frames=1, balance_digits=("thumb", "index"), joint_limits=limits)
        measured = np.array([0, -1.047001600265503, 0, 0, 0])
        requested = np.zeros(5)
        actual = closure.update(requested, requested, ["index"], measured=measured)
        self.assertEqual(actual[1], -1.047)
        np.testing.assert_array_equal(measured, [0, -1.047001600265503, 0, 0, 0])
        with self.assertRaises(ValueError):
            closure.update(np.full(5, 2), requested, ["index"], measured=measured)
        for bad in [[[1, 0]] * 5, [[0, float("nan")]] * 5, [[0, 1]]]:
            with self.assertRaises(ValueError):
                ContactClosure(names, joint_limits=bad)

    def test_per_digit_preload_preserves_independent_contact_anchors(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(
            names, preload_rad=0.0075, confirmation_frames=1, preload_by_digit_rad={"middle": 0.012}
        )
        actual = np.array([0.1, 0.2, 0.3, 0, 0])
        target = closure.update(np.ones(5), actual, ["thumb", "index", "middle"], measured=actual)
        np.testing.assert_allclose(target[:3], actual[:3] + [0.0075, 0.0075, 0.012])
        np.testing.assert_allclose(target[3:], [1, 1])
        again = closure.update(np.ones(5), target, ["thumb", "index", "middle"], measured=actual + 0.05)
        np.testing.assert_array_equal(again, target)

    def test_per_digit_preload_waits_for_bilateral_contact(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(
            names,
            confirmation_frames=1,
            balance_digits=("thumb", "index"),
            preload_by_digit_rad={"thumb": 0.006, "middle": 0.012},
        )
        first = closure.update(np.ones(5), np.zeros(5), ["thumb"], measured=np.zeros(5))
        self.assertEqual(first[0], 0)
        for _ in range(2):
            held = closure.update(np.ones(5), first, ["thumb", "index", "middle"], measured=np.zeros(5))
        np.testing.assert_allclose(held[:3], [0.006, 0, 0.012])

    def test_per_digit_preload_rejects_unknown_or_invalid_values(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        for invalid in [
            {"palm": 0.01},
            {"middle": -0.01},
            {"middle": 0.09},
            {"middle": float("nan")},
            {"middle": [0.01]},
            [0.01],
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ContactClosure(names, preload_by_digit_rad=invalid)

    def test_balanced_closure_bridges_unloaded_contact_offset_in_small_steps(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(
            names, preload_rad=0.005, confirmation_frames=1, recovery_step_rad=0.003, balance_digits=("thumb", "index")
        )
        actual = np.zeros(5)
        first = closure.update(np.ones(5), actual, ["thumb", "index"], measured=actual, loaded_fingers=[])
        second = closure.update(np.ones(5), first, ["thumb", "index"], measured=actual, loaded_fingers=[])
        self.assertAlmostEqual(second[0], 0.008)
        third = closure.update(np.ones(5), second, ["thumb", "index"], measured=actual, loaded_fingers=["thumb"])
        self.assertAlmostEqual(third[0], second[0])
        self.assertAlmostEqual(third[1] - second[1], 0.003)

    def test_balanced_closure_reacquires_lost_proximity_without_pressing_the_leading_digit(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(
            names, confirmation_frames=1, recovery_step_rad=0.003, balance_digits=("thumb", "index")
        )
        requested = np.ones(5)
        first = closure.update(requested, np.zeros(5), ["index"], measured=np.zeros(5), loaded_fingers=[])
        held = closure.update(requested, first, ["index"], measured=np.zeros(5), loaded_fingers=[])
        self.assertEqual(held[1], 0)
        recovered = closure.update(requested, held, [], measured=np.zeros(5), loaded_fingers=[])
        self.assertAlmostEqual(recovered[1], 0.003)
        touching = closure.update(requested, recovered, ["index"], measured=np.zeros(5), loaded_fingers=[])
        self.assertAlmostEqual(touching[1], recovered[1])
        self.assertFalse(closure.balanced)

    def test_balanced_closure_does_not_preload_the_first_finger_alone(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(
            names, preload_rad=0.005, confirmation_frames=1, recovery_step_rad=0.003, balance_digits=("thumb", "index")
        )
        actual = np.array([0.1, 0.2, 0, 0, 0])
        first = closure.update(np.ones(5), actual, ["thumb"], measured=actual)
        self.assertAlmostEqual(first[0], actual[0])
        waiting = closure.update(np.ones(5), first, [], measured=actual)
        self.assertAlmostEqual(waiting[0], actual[0] + 0.003)
        both = closure.update(np.ones(5), waiting, ["thumb", "index"], measured=actual)
        self.assertFalse(closure.balanced)
        held = closure.update(np.ones(5), both, ["thumb", "index"], measured=actual)
        self.assertTrue(closure.balanced)
        np.testing.assert_allclose(held[:2], [waiting[0] + 0.005, actual[1] + 0.005])

    def test_lost_loaded_contact_recovers_with_a_bounded_optional_step(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(names, preload_rad=0.02, confirmation_frames=1, recovery_step_rad=0.003)
        first = closure.update(np.ones(5), np.zeros(5), ["thumb"], measured=np.zeros(5))
        next_target = closure.update(np.ones(5), first, [])
        self.assertAlmostEqual(next_target[0] - first[0], 0.003)
        self.assertLessEqual(next_target[0], 1)
        held = closure.update(np.ones(5), next_target, ["thumb"])
        self.assertAlmostEqual(held[0], next_target[0])
        for invalid in [-0.1, 0.02, float("nan")]:
            with self.assertRaises(ValueError):
                ContactClosure(names, recovery_step_rad=invalid)

    def test_ordered_preshape_tucks_unused_digits_before_the_pinch(self):
        from scripts.dexhands.bench.contact_control import preshape_waypoints

        names = ["thumb", "index", "middle", "ring", "pinky"]
        path = preshape_waypoints(np.zeros(5), np.ones(5), names, ["middle", "ring", "little", "thumb", "index"])
        np.testing.assert_array_equal(path[2], [0, 0, 1, 1, 1])
        np.testing.assert_array_equal(path[-1], np.ones(5))
        with self.assertRaises(ValueError):
            preshape_waypoints(np.zeros(5), np.ones(5), names, ["thumb"] * 5)

    def test_native_neck_exception_is_bound_to_the_registered_finger_and_source_collider(self):
        from scripts.dexhands.bench.grasp_telemetry import cup_forbidden_impulse

        def row(actor, collider):
            return dict(
                event="found",
                actor0=actor,
                actor1="/bottle",
                collider0=actor + "/shape",
                collider1=collider,
                impulses=[[0.01, 0, 0]],
            )

        robots = ["/robot/r_thumb", "/robot/r_wrist"]
        allowed = {(robots[0], "/bottle/neck")}
        for actor, collider, expected in [
            (robots[0], "/bottle/neck", 0),
            (robots[0], "/bottle/barrel", 0.01),
            (robots[1], "/bottle/neck", 0.01),
        ]:
            impulse, _ = cup_forbidden_impulse(
                [dict(contacts=[row(actor, collider)])], robots, {}, set(), intended_colliders=allowed
            )
            self.assertAlmostEqual(impulse, expected)

    def test_first_touch_latch_uses_native_state_instead_of_a_leading_motor_target(self):
        closure = ContactClosure(
            ["thumb", "index", "middle", "ring", "pinky"], preload_rad=0.005, confirmation_frames=1
        )
        measured = np.ones(5) * 0.20
        output = closure.update(np.ones(5) * 0.30, np.ones(5) * 0.28, ["little"], measured=measured)
        self.assertAlmostEqual(output[-1], 0.205)
        self.assertEqual(output[0], 0.30)
        later = closure.update(np.ones(5) * 0.50, output, ["little", "thumb"], measured=np.ones(5) * 0.25)
        self.assertAlmostEqual(later[-1], 0.205)
        self.assertAlmostEqual(later[0], 0.255)
        for bad in [[0], np.full(5, np.nan)]:
            with self.assertRaises(ValueError):
                closure.update(output, output, [], measured=bad)
        with self.assertRaises(ValueError):
            ContactClosure(["thumb"], confirmation_frames=0)

    def test_contact_geometry_survives_replay_and_malformed_frames_fail(self):
        from scripts.datagen.original_phone_contacts import replay_events

        event = dict(
            event="found",
            actor0="/phone",
            actor1="/robot/r_index",
            collider0="/phone/shape",
            collider1="/robot/r_index/shape",
            impulses=[[0, 0, 0.01]],
            positions_world_m=[[0, 0, 0.8]],
            normals_world=[[0, 0, 1]],
        )
        active, count = replay_events({}, [dict(callback_id=1, contacts=[event])])
        self.assertEqual(count, 1)
        self.assertEqual(next(iter(active.values()))["positions_world_m"], [[0, 0, 0.8]])
        with self.assertRaises(ValueError):
            replay_events({}, [dict(callback_id=1, contacts=[event | dict(positions_world_m=[])])])
        legacy = {k: v for k, v in event.items() if k not in ["positions_world_m", "normals_world"]}
        self.assertEqual(replay_events({}, [dict(callback_id=1, contacts=[legacy])])[1], 1)

    def test_native_contact_anchor_keeps_the_actual_edge_and_rejects_bad_positions(self):
        from scipy.spatial.transform import Rotation

        centre = np.array([0.2, -0.4, 0.8])
        mapping = {"r_thumb": "thumb", "r_index": "index"}
        active = {
            "a": dict(
                actor0="/folder", actor1="/robot/r_thumb", positions_world_m=[(centre + [0, -0.16, -0.008]).tolist()]
            ),
            "b": dict(
                actor0="/robot/r_index", actor1="/folder", positions_world_m=[(centre + [0, -0.16, 0.008]).tolist()]
            ),
        }
        anchor = contact_patch_anchor(active, "/folder", mapping, centre, Rotation.identity())
        np.testing.assert_allclose(anchor, [0, -0.16, 0], atol=1e-12)
        pivot = centre + anchor
        rotated = Rotation.from_euler("x", 90, degrees=True)
        moved_centre = pivot - rotated.apply(anchor)
        np.testing.assert_allclose(moved_centre + rotated.apply(anchor), pivot, atol=1e-12)
        self.assertIsNone(contact_patch_anchor({}, "/folder", mapping, centre, Rotation.identity()))
        active["a"]["positions_world_m"] = [[float("nan"), 0, 0]]
        with self.assertRaises(ValueError):
            contact_patch_anchor(active, "/folder", mapping, centre, Rotation.identity())

    def test_material_grasp_anchor_distinguishes_pivot_from_slip(self):
        from scipy.spatial.transform import Rotation

        local = np.array([0, -0.04, 0.002])
        hand = Rotation.from_euler("z", 35, degrees=True)
        point = np.array([0.1, -0.4, 0.8])
        initial = Rotation.identity()
        pivot = np.array([0.13, -0.39, 0.82])
        centre = pivot - local
        reference = grasp_feature_relative(centre, initial, local, point, hand)
        rotated = Rotation.from_euler("x", 25, degrees=True)
        rotated_centre = pivot - rotated.apply(local)
        np.testing.assert_allclose(
            grasp_feature_relative(rotated_centre, rotated, local, point, hand), reference, atol=1e-12
        )
        self.assertGreater(np.linalg.norm(rotated_centre - centre), 0.01)
        slipped = grasp_feature_relative(rotated_centre + [0.012, 0, 0], rotated, local, point, hand)
        self.assertAlmostEqual(float(np.linalg.norm(slipped - reference)), 0.012)

    def test_closure_trajectory_follows_intermediate_pose_not_endpoint_blend(self):
        contract = dict(
            joints=["thumb", "index"], limits={name: dict(lower=-1, upper=1) for name in ["thumb", "index"]}
        )
        path = ClosureTrajectory([[0, 0], [0.2, -0.4], [0.6, 0.2]], contract, [0, 0], [0.6, 0.2])
        np.testing.assert_allclose(path.target(0.5), [0.2, -0.4])
        np.testing.assert_allclose(path.target(0.75), [0.4, -0.1])
        np.testing.assert_allclose(path.target(1), [0.6, 0.2])
        for values in [[[0, 0], [2, 0.2]], [[0, 0], [float("nan"), 0.2]], [[0, 0]]]:
            with self.assertRaises(ValueError):
                ClosureTrajectory(values, contract, [0, 0], [0.6, 0.2])
        with self.assertRaises(ValueError):
            ClosureTrajectory([[0, 0], [0.6, 0.3]], contract, [0, 0], [0.6, 0.2])
        with self.assertRaises(ValueError):
            path.target(1.01)

    def test_load_error_compensation_converges_without_changing_drives(self):
        goal, load, bias = np.zeros(7), np.array([0, -0.14, 0, 0, 0, 0, 0]), np.zeros(7)
        commanded = goal.copy()
        for _ in range(60):
            measured = commanded - load
            bias = tracking_bias(bias, commanded, measured)
            commanded = goal + bias
        np.testing.assert_allclose(measured, goal, atol=1e-5)
        np.testing.assert_allclose(bias, load, atol=1e-5)

    def test_tracking_bias_is_bounded_and_rejects_nonfinite(self):
        np.testing.assert_allclose(tracking_bias(np.zeros(7), np.ones(7) * 20, np.zeros(7)), 0.22)
        with self.assertRaises(ValueError):
            tracking_bias(np.zeros(7), np.full(7, np.nan), np.zeros(7))

    def test_contacted_digit_stops_closing_while_thumb_continues(self):
        names = ["thumb", "index", "middle", "ring", "pinky"]
        closure = ContactClosure(names)
        previous = np.ones(5) * 0.2
        first = closure.update(np.ones(5) * 0.3, previous, ["little"])
        second = closure.update(np.ones(5) * 0.4, first, ["little"])
        self.assertEqual(second[-1], 0.3)
        self.assertEqual(second[0], 0.4)
        third = closure.update(np.ones(5) * 0.6, second, [])
        self.assertEqual(third[-1], 0.3)
        self.assertEqual(third[0], 0.6)
        with self.assertRaises(RuntimeError):
            closure.update(third, third, [], "missing")

    def test_optional_preload_stays_between_contact_latch_and_requested_target(self):
        closure = ContactClosure(["thumb", "index", "middle", "ring", "pinky"], preload_rad=0.06)
        first = closure.update(np.ones(5) * 0.3, np.ones(5) * 0.2, ["thumb", "index"])
        second = closure.update(np.ones(5) * 0.5, first, ["thumb", "index"])
        np.testing.assert_allclose(second[:2], 0.36)
        self.assertTrue(np.all(second <= 0.5))
        third = closure.update(np.ones(5) * 0.32, second, ["thumb", "index"])
        np.testing.assert_allclose(third[:2], 0.32)
        with self.assertRaises(ValueError):
            ContactClosure(["thumb"], preload_rad=0.2)

    def test_unknown_joint_is_rejected(self):
        with self.assertRaises(ValueError):
            ContactClosure(["palm_motor"])


class CupForbiddenContactTest(unittest.TestCase):
    def test_only_assigned_native_finger_cup_contacts_are_exempted(self):
        from scripts.dexhands.bench.grasp_telemetry import cup_forbidden_impulse

        def row(a, b):
            return dict(
                actor0=a,
                actor1=b,
                collider0=a + "/shape",
                collider1=b + "/shape",
                event="found",
                impulses=[[0.001, 0, 0]],
            )

        robots = ["/robot/left_thumb", "/robot/right_index", "/robot/r_ring", "/robot/r_pinky"]
        intended = {tuple(sorted((robots[0], "/cup/source"))), tuple(sorted((robots[1], "/cup/target")))}
        good = [row(robots[0], "/cup/source"), row(robots[1], "/cup/target")]
        self.assertEqual(cup_forbidden_impulse([dict(contacts=good)], robots, {}, intended)[0], 0.0)
        bad = good + [row(robots[0], "/cup/target"), row(robots[2], robots[3])]
        original = len(bad)
        self.assertGreater(cup_forbidden_impulse([dict(contacts=bad)], robots, {}, intended)[0], 1e-6)
        self.assertEqual(len(bad), original)

    def test_debug_horizon_supports_explicit_unlimited_and_preserves_default(self):
        import sys

        from scripts.dexhands.bench.beans_demo import control_step_limit

        self.assertEqual(control_step_limit(dict(control_step_limit="unlimited")), sys.maxsize)
        self.assertEqual(control_step_limit({}), 2700)
        self.assertEqual(control_step_limit(dict(control_step_limit=5400)), 5400)
        for value in [0, 5401, True, 2700.0]:
            with self.assertRaises(ValueError):
                control_step_limit(dict(control_step_limit=value))


class BalancedClosureTests(unittest.TestCase):
    def test_three_digit_closure_waits_for_the_configured_middle_finger(self):
        from scripts.dexhands.bench.contact_control import BalancedContactClosure

        names = [digit + "_joint" for digit in ["thumb", "index", "middle", "ring", "little"]]
        control = BalancedContactClosure(names, ["thumb", "index", "middle"])
        current = np.zeros(5)
        for _ in range(3):
            current = control.update(np.ones(5), current, ["thumb", "index"])
        self.assertFalse(control.bilateral)
        self.assertEqual(current[1], 0)
        self.assertEqual(current[2], 1)
        for _ in range(2):
            current = control.update(np.ones(5), current, ["thumb", "index", "middle"])
        self.assertTrue(control.bilateral)
        self.assertGreater(current[1], 0)
        self.assertLessEqual(current[1], 0.02)
        with self.assertRaisesRegex(ValueError, "Opposing"):
            BalancedContactClosure(names, ["index", "middle"])

    def test_thumb_applies_bounded_preload_before_index_closes(self):
        from scripts.dexhands.bench.contact_control import BalancedContactClosure

        names = [digit + "_joint" for digit in ["thumb", "index", "middle", "ring", "little"]]
        control = BalancedContactClosure(names)
        requested, current = np.array([1, 0, 0, 0, 0], float), np.zeros(5)
        for _ in range(100):
            previous = current.copy()
            current = control.update(requested, previous, ["thumb"])
            self.assertLessEqual(abs(current[0] - previous[0]), 0.02 + 1e-12)
            self.assertEqual(current[1], 0)
        self.assertAlmostEqual(current[0], 0.06)

    def test_first_digit_waits_for_real_opposing_contact_then_tightens_gradually(self):
        from scripts.dexhands.bench.contact_control import BalancedContactClosure

        names = [digit + "_joint" for digit in ["thumb", "index", "middle", "ring", "little"]]
        control = BalancedContactClosure(names)
        first = control.update(np.ones(5), np.zeros(5), ["index"])
        self.assertEqual(first[1], 0)
        self.assertEqual(first[0], 1)
        second = control.update(np.ones(5), first, ["index", "thumb"])
        self.assertEqual(second[1], 0)
        third = control.update(np.ones(5), second, ["index", "thumb"])
        self.assertAlmostEqual(third[1], 0.02)
        self.assertEqual(third[0], 1)
        current = third
        for _ in range(100):
            current = control.update(np.ones(5), current, ["index", "thumb"])
        self.assertAlmostEqual(current[1], 0.06)
        self.assertEqual(current[0], 1)
        with self.assertRaisesRegex(RuntimeError, "sensor"):
            control.update(np.ones(5), third, ["index", "thumb"], "disconnected")


if __name__ == "__main__":
    unittest.main()
