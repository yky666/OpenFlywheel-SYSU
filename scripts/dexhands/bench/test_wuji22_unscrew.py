"""Registered hand contacts and release never replace the original screw criteria."""

import copy
import math
import unittest

from scripts.dexhands.bench.wuji22_unscrew import assigned_contacts, registered_metrics
from scripts.g1d.unscrew_runtime.judge import Judge
from scripts.g1d.unscrew_runtime.tabletop_screw import task_spec


def fixture():
    def body(z):
        return dict(pose=[0, -0.42, z, 1, 0, 0, 0], linear_velocity=[0, 0, 0], angular_velocity=[0, 0, 0])

    mapping = {
        "left": {"l_thumb": "thumb", "l_middle": "middle"},
        "right": {"r_thumb": "thumb", "r_index": "index", "r_palm": "palm"},
    }
    raw = dict(
        hand_model="g1d_wuji_hand2_2",
        finger_link_mapping=mapping,
        mechanism_profile="nongfu_original_pitch_v1",
        bodies={"bottle": body(0.82925), "slider": body(0.9407), "rotor": body(0.9407), "cap": body(0.9407)},
        native_screw_joint_positions={"thread_lift": 0.0054},
        unwrapped_angle_rad=4 * math.pi,
        release_events=[dict(step=1, angle_rad=4 * math.pi, rise_m=0.0054)],
        cap_coupler_enabled=False,
        zone_pose=[0.3, -0.4, 0.717, 1, 0, 0, 0],
        finger_positions=[0, 0],
        gripper_pairs=[
            ("/robot/l_thumb", "bottle"),
            ("/robot/l_middle", "bottle"),
            ("/robot/r_thumb", "cap"),
            ("/robot/r_index", "cap"),
        ],
        max_forbidden_impulse=0,
        contact_sensor_error=None,
        table_top_m=0.715,
        base_pose=[0, 0, 0, 1, 0, 0, 0],
        initial_base_pose=[0, 0, 0, 1, 0, 0, 0],
        moving_side="right",
        arm_joint_velocity=[[0] * 7] * 2,
        arm_joint_acceleration=[[0] * 7] * 2,
        arm_positions={"left": [0] * 7, "right": [0] * 7},
        arm_targets={"left": [0] * 7, "right": [0] * 7},
        finger_joint_positions={"left": [0.5] * 20, "right": [0.5] * 20},
        right_fingertip_positions_world_m=[[0, 0, 1], [0.053, 0, 1]],
    )
    geometry = {
        name: dict(points_body_local=[[x, y, z] for x in [-0.01, 0.01] for y in [-0.01, 0.01] for z in [-0.008, 0.008]])
        for name in ["bottle", "cap"]
    }
    return raw, geometry


class NativeWujiScrewTests(unittest.TestCase):
    def test_native_hold_tracks_the_measured_cap_after_verified_grasp(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        expert = ScrewTask.__new__(ScrewTask)
        arm = SimpleNamespace(
            arm_key="right",
            grasp_point=lambda: np.array([0.1, -0.4, 0.9]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        expert.gate = SimpleNamespace(acquired={"target"})
        expert.empty_cap_reset = False
        expert.arm_by_side = {"right": arm}
        expert.grasp_hand = {"right": np.zeros(20)}
        expert.hold, expert.hand = {"left": np.zeros(7)}, {"left_hand": np.zeros(20)}
        expert.check_held = Mock()
        expert.grasp_command = Mock(return_value={"tracked": True})
        self.assertEqual(list(expert.hold_native(2, "verify_bimanual_body_and_cap_hold")), [{"tracked": True}] * 2)
        self.assertEqual(expert.grasp_command.call_count, 2)
        expert.gate.acquired.clear()
        fallback = list(expert.hold_native(1, "empty_reset_settle"))[0]
        self.assertEqual(set(fallback), {"left", "left_hand"})
        self.assertEqual(expert.grasp_command.call_count, 2)

    def test_cap_planning_scope_includes_configured_middle_without_expanding_neck_scope(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        expert = ScrewTask.__new__(ScrewTask)
        geometry = SimpleNamespace(hull=lambda name, vertices: {"name": name, "vertices": vertices})
        expert.arm_mesh_guard = SimpleNamespace(geometry=geometry)
        expert.telemetry = SimpleNamespace(
            bodies=lambda: {"cap": (np.zeros(3), Rotation.identity())},
            mapping={
                "left": {},
                "right": {"r_thumb": "thumb", "r_index": "index", "r_middle": "middle", "r_ring": "ring"},
            },
        )
        expert.env = SimpleNamespace(
            unscrew_world={
                "colliders": [
                    {"name": "cap_hull", "native_body": "cap", "label": "cap", "vertices_body_local": [[0, 0, 0]]}
                ]
            }
        )
        expert.grasp_groups = {"left": {"thumb", "index"}, "right": {"thumb", "index", "middle"}}
        expert.gate = SimpleNamespace(acquired=set())
        expert.screw_new_side = "right"
        expert.empty_cap_reset = expert.cap_carried = False
        expert.screw_static_obstacles = []
        expert.planning_reports = {}
        with patch(
            "scripts.g1d.unscrew_runtime.tabletop_screw.allowed_contact_pairs",
            side_effect=lambda *args: [("r_index", "neck")],
        ):
            expert.refresh_screw_geometry()
            allowed = set(expert.arm_mesh_guard.scene_allowed_pairs)
            self.assertIn(("r_middle", "cap_hull"), allowed)
            self.assertIn(("r_index", "neck"), allowed)
            self.assertNotIn(("r_middle", "neck"), allowed)
            self.assertNotIn(("r_ring", "cap_hull"), allowed)
            expert.screw_new_side = None
            expert.refresh_screw_geometry()
            self.assertNotIn(("r_middle", "cap_hull"), expert.arm_mesh_guard.scene_allowed_pairs)

    def test_registered_three_finger_cap_requires_middle_contact(self):
        raw, geometry = fixture()
        raw["grasp_contact_groups"] = {"target": ["thumb", "index", "middle"]}
        raw["finger_link_mapping"]["right"]["r_middle"] = "middle"
        self.assertFalse(registered_metrics(raw, geometry)["cap"]["held"])
        raw["gripper_pairs"].append(("/robot/r_middle", "cap"))
        self.assertTrue(registered_metrics(raw, geometry)["cap"]["held"])

    def test_configured_short_stroke_reaches_the_native_twist_entry(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        expert = ScrewTask.__new__(ScrewTask)
        expert.case = {"thread_stroke_deg": 15}
        expert.arm_by_side = {"right": SimpleNamespace(pose=lambda: (np.zeros(3), Rotation.identity()))}
        expert.hold_native = lambda *args: iter(())
        expert.thread_velocity_limit, expert.thread_acceleration_limit = 0.8, 1.5
        expert.thread_position_gain, expert.thread_lead_rad = 3, np.radians(10)
        expert.planning_reports = {}
        expert.env = SimpleNamespace(take_action_cnt=[0], step_lim=1)
        expert.telemetry = SimpleNamespace(obj=SimpleNamespace(angle=0, release_events=[]))
        expert.thread_stroke = Mock(side_effect=RuntimeError("captured native stroke"))
        with patch.object(BimanualScrewProbe, "actions", return_value=iter(())):
            with self.assertRaisesRegex(RuntimeError, "captured native stroke"):
                list(expert.actions())
        self.assertAlmostEqual(expert.thread_stroke.call_args.args[1], np.radians(15))
        expert.case["thread_stroke_deg"] = float("nan")
        with self.assertRaises(ValueError):
            next(expert.actions())

    def test_cap_grasp_servo_slews_measured_pose_and_requires_motor_clearance(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        cap = [np.array([0.01, 0, 0]), Rotation.identity()]
        arm = SimpleNamespace(arm_key="right_arm", ik=Mock(return_value=np.zeros(7)), q=lambda: np.zeros(7))
        guard = SimpleNamespace(certify_direct=Mock(return_value=True), report=dict(passed=True))
        expert = SimpleNamespace(
            planners={
                "right_arm": SimpleNamespace(
                    preferred_seeds=[np.ones(7)], previous_goal=None, goal_cache={"old": np.ones(7)}
                )
            },
            cap_grasp_servo=None,
            telemetry=SimpleNamespace(bodies=lambda: {"cap": cap}),
            refresh_screw_geometry=Mock(),
            arm_mesh_guard=guard,
            planning_reports={},
        )
        action = {"right_arm": np.zeros(7)}
        trial = SimpleNamespace(hold={}, hand={}, bias={}, velocity={})
        with patch("scripts.dexhands.bench.joint_segments.preview_motor_command", return_value=(action, trial)):
            ScrewTask.grasp_command(expert, arm, np.zeros(3), Rotation.identity(), np.zeros(20))
            np.testing.assert_allclose(arm.ik.call_args.args[0], [0.001, 0, 0])
            self.assertEqual(expert.planners["right_arm"].preferred_seeds, [])
            self.assertEqual(expert.planners["right_arm"].goal_cache, {})
            cap[1] = Rotation.from_euler("z", 0.02)
            ScrewTask.grasp_command(expert, arm, np.zeros(3), Rotation.identity(), np.zeros(20))
            np.testing.assert_allclose(arm.ik.call_args.args[0], [0.002, 0, 0])
            self.assertLessEqual(arm.ik.call_args.args[1].magnitude(), 0.005 + 1e-12)
            guard.certify_direct.return_value = False
            with self.assertRaisesRegex(GraspFailure, "no_source_clear_cap_grasp_servo"):
                ScrewTask.grasp_command(expert, arm, np.zeros(3), Rotation.identity(), np.zeros(20))

    def test_cap_closure_retargets_surfaces_after_early_wrist_contact(self):
        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_unscrew import cap_closure_targets

        reference = np.array([0.01, 0.08, -0.12])
        surface = reference + [[-0.015, 0, 0], [0.015, 0, 0]]
        normal = np.array([[1, 0, 0], [-1, 0, 0]])
        turn = Rotation.from_euler("z", 30, degrees=True)
        cap = np.array([0, -0.42, 0.936])
        offset = np.array([0.028, 0, 0.013])
        hand = cap - turn.apply(reference) + offset
        points, normals = cap_closure_targets(
            dict(surface_targets_hand_frame_m=surface, contact_normals_hand_frame=normal),
            dict(orientation_xyzw=Rotation.identity().as_quat(), grasp_reference_hand_frame_m=reference),
            turn,
            cap,
            hand,
            turn,
        )
        np.testing.assert_allclose(turn.apply(points) + hand, cap + turn.apply(surface - reference))
        np.testing.assert_allclose(points, surface - turn.inv().apply(offset))
        np.testing.assert_allclose(normals, normal, atol=1e-12)

    def test_contact_servo_preserves_planned_offset_in_both_alignment_modes(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        for stopped in (False, True):
            with self.subTest(stop_on_first_contact=stopped):
                cap = [np.array([0.01, 0, 0]), Rotation.identity()]
                arm = SimpleNamespace(arm_key="right_arm", ik=Mock(return_value=np.zeros(7)), q=lambda: np.zeros(7))
                expert = SimpleNamespace(
                    case={
                        "cap_grasp_frames": {
                            "right": {"stop_on_first_contact": stopped, "independent_contact_reference": True}
                        }
                    },
                    planners={
                        "right_arm": SimpleNamespace(
                            preferred_seeds=[np.ones(7)], previous_goal=None, goal_cache={"old": np.ones(7)}
                        )
                    },
                    cap_grasp_servo=None,
                    telemetry=SimpleNamespace(bodies=lambda: {"cap": cap}),
                    refresh_screw_geometry=Mock(),
                    arm_mesh_guard=SimpleNamespace(certify_direct=Mock(return_value=True), report={}),
                    planning_reports={},
                )
                trial = SimpleNamespace(hold={}, hand={}, bias={}, velocity={})
                with patch(
                    "scripts.dexhands.bench.joint_segments.preview_motor_command",
                    return_value=({"right_arm": np.zeros(7)}, trial),
                ):
                    ScrewTask.grasp_command(expert, arm, np.zeros(3), Rotation.identity(), np.zeros(20))
                    np.testing.assert_allclose(arm.ik.call_args.args[0], np.zeros(3))
                    cap[0] += [0, 0.0005, 0]
                    cap[1] = Rotation.from_euler("z", 0.02)
                    ScrewTask.grasp_command(expert, arm, np.zeros(3), Rotation.identity(), np.zeros(20))
                    np.testing.assert_allclose(arm.ik.call_args.args[0], cap[0] + cap[1].apply([-0.01, 0, 0]))

    def test_thread_stroke_uses_live_cap_orbit_and_actual_motor_clearance(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        obj = SimpleNamespace(angle=0.0, release_events=[])
        cap = np.array([0.0, 0.0, 0.94])
        planner = SimpleNamespace(
            lower=-np.ones(7),
            upper=np.ones(7),
            solution_filter=object(),
            preferred_seeds=[np.ones(7)],
            previous_goal=None,
            goal_cache={1: np.ones(7)},
            solve=Mock(return_value=np.zeros(7)),
            last_report={},
        )
        original_filter = planner.solution_filter
        arm = SimpleNamespace(
            arm_key="right_arm",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.array([0.001, 0.0, 0.94]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        guard = SimpleNamespace(certify_direct=Mock(return_value=True), report={"passed": True})
        expert = SimpleNamespace(
            env=SimpleNamespace(step_lim=5400, take_action_cnt=[0]),
            telemetry=SimpleNamespace(
                obj=obj,
                bodies=lambda: {
                    "cap": (cap.copy(), Rotation.from_euler("z", obj.angle)),
                    "bottle": (np.zeros(3), Rotation.identity()),
                },
            ),
            planners={"right_arm": planner},
            grasp_hand={"right_arm": np.zeros(20)},
            check_held=Mock(),
            refresh_screw_geometry=Mock(),
            arm_mesh_guard=guard,
            planning_reports={},
        )
        trial = SimpleNamespace(hold={}, hand={}, bias={}, velocity={})
        action = {"right_arm": np.zeros(7)}
        with patch("scripts.dexhands.bench.joint_segments.preview_motor_command", return_value=(action, trial)):
            motion = ScrewTask.thread_stroke(expert, arm, np.radians(1), "twist")
            next(motion)
            first = planner.solve.call_args.args[0].copy()
            obj.angle = np.radians(0.5)
            cap[0] = 0.002
            next(motion)
            second = planner.solve.call_args.args[0].copy()
            np.testing.assert_allclose(np.linalg.norm(first[:2]), 0.001, atol=1e-12)
            np.testing.assert_allclose(np.linalg.norm(second[:2] - cap[:2]), 0.001, atol=1e-12)
            self.assertLess(abs(second[2] - cap[2]), 0.00001)
            self.assertEqual(planner.preferred_seeds, [])
            self.assertIs(planner.solution_filter, original_filter)
            self.assertEqual(guard.certify_direct.call_count, 2)
            obj.angle = np.radians(1)
            with self.assertRaises(StopIteration):
                next(motion)
            guard.certify_direct.return_value = False
            with self.assertRaisesRegex(GraspFailure, "no_certified_native_thread_step"):
                next(ScrewTask.thread_stroke(expert, arm, np.radians(1), "rejected_twist"))
            self.assertIs(planner.solution_filter, original_filter)

            guard.certify_direct.return_value = True
            obj.angle = 0
            expert.env.step_lim = 500
            controls = 0
            for _ in ScrewTask.thread_stroke(expert, arm, np.radians(60), "progressing_twist"):
                obj.angle += np.radians(0.2)
                expert.env.take_action_cnt[0] += 1
                controls += 1
            self.assertGreater(controls, 270)
            self.assertLess(controls, 500)
            obj.angle = 0
            expert.env.take_action_cnt[0] = 0
            motion = ScrewTask.thread_stroke(expert, arm, np.radians(60), "loaded_endpoint")
            for _ in range(20):
                next(motion)
                obj.angle += np.radians(2.875)
            next(motion)
            endpoint_lead = expert.planning_reports["loaded_endpoint_feedback"]["desired_lead_rad"]
            self.assertGreater(endpoint_lead, np.radians(60) - obj.angle)
            self.assertLessEqual(endpoint_lead, np.radians(10))
            self.assertAlmostEqual(endpoint_lead, np.radians(10))
            expert.env.step_lim, expert.env.take_action_cnt[0], obj.angle = 2, 0, 0
            with self.assertRaisesRegex(GraspFailure, "native_control_budget_exhausted"):
                list(ScrewTask.thread_stroke(expert, arm, np.radians(60), "global_limit"))
            expert.env.step_lim, obj.angle = 5400, 4 * np.pi
            self.assertEqual(list(ScrewTask.thread_stroke(expert, arm, np.radians(60), "at_thread_end")), [])

    def test_regrasp_retains_selected_closure_pressure(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        arm = SimpleNamespace(
            grip_key="right_hand",
            arm_key="right_arm",
            robot=SimpleNamespace(
                gripper_joints_name=["r_thumb_flex", "r_index_flex"],
            ),
        )
        expert = SimpleNamespace(
            motion_time_scale=1.0,
            case={"cap_grasp_frames": {"right": {"closure_preload_rad": 0.06, "closure_recovery_step_rad": 0.002}}},
            arm_by_side={"right": arm},
            hand={"right_hand": np.zeros(2)},
            grasp_closures={},
            set_contact_scope=Mock(),
            prepare_native_closure=Mock(),
            check_held=Mock(side_effect=RuntimeError("stop before motor")),
        )
        with self.assertRaisesRegex(RuntimeError, "stop before motor"):
            next(ScrewTask.close_cap(expert, np.zeros(3), Rotation.identity()))
        expert.prepare_native_closure.assert_called_once_with(arm, "target", None)
        closure = expert.grasp_closures["right_arm"]
        self.assertEqual(closure.preload_rad, 0.06)
        self.assertEqual(closure.recovery_step_rad, 0.002)

    def test_finger_adjustment_does_not_count_as_idle_arm_motion(self):
        import numpy as np

        from scripts.dexhands.bench.wuji22_unscrew import moving_arm_sides

        keys = {"left_arm_joint_state", "right_arm_joint_state"}
        previous = {key: np.zeros(7) for key in keys}
        previous.update(left_ee_joint_state=np.zeros(20), right_ee_joint_state=np.zeros(20))
        targets = {key: value.copy() for key, value in previous.items()}
        targets["left_ee_joint_state"] += 0.001
        targets["right_ee_joint_state"] += 0.001
        targets["right_arm_joint_state"] += 0.01
        self.assertEqual(moving_arm_sides(targets, previous, keys), {"right"})
        targets["left_arm_joint_state"] += 0.01
        self.assertEqual(moving_arm_sides(targets, previous, keys), {"left", "right"})

    def test_force_feedback_has_bounded_headroom_after_initial_grip_goal_saturates(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np

        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        arm = SimpleNamespace(
            arm_key="left_arm",
            grip_key="left_hand",
            robot=SimpleNamespace(gripper_joint_indices=[0, 1]),
            key=SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-0.1, 0.1], [-0.1, 0.1]]]))),
        )
        expert = SimpleNamespace(
            case={"bottle_force_target_n": 0.5, "bottle_force_closed_positions_rad": [0.004, 0.004]},
            gate=SimpleNamespace(acquired={"bottle"}),
            env=SimpleNamespace(dt=1 / 600, take_action_cnt=[12]),
            telemetry=SimpleNamespace(
                sample=Mock(),
                native_payload=dict(sensor_error=None, batches=[dict(contacts=[]) for _ in range(20)]),
                paths={"bottle": "/bottle"},
                robot_root="/robot",
                mapping={"left": {}},
            ),
            arm_by_side={"left": arm},
            grasp_closures={"left_arm": SimpleNamespace(indices={"thumb": [0], "index": [1]})},
            grasp_hand={"left_arm": np.zeros(2)},
            hand={"left_hand": np.zeros(2)},
            closed_by_side={"left": np.zeros(2)},
            planning_reports={},
        )
        ScrewTask.maintain_grip_force(expert)
        np.testing.assert_array_equal(expert.hand["left_hand"], [0.001, 0.001])
        for invalid in [[float("nan"), 0.004], [0.2, 0.004], [0.004]]:
            expert.env.take_action_cnt[0] += 1
            expert.case["bottle_force_closed_positions_rad"] = invalid
            with self.assertRaisesRegex(ValueError, "native finger joint bounds"):
                ScrewTask.maintain_grip_force(expert)
            np.testing.assert_array_equal(expert.hand["left_hand"], [0.001, 0.001])

    def test_bottle_force_feedback_uses_native_impulses_once_per_control(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        contacts = [
            dict(actor0="/robot/l_thumb", actor1="/bottle", impulses=[[0, 0, 0.005]]),
            dict(actor0="/bottle", actor1="/robot/l_index", impulses=[[0, 0, 0.002]]),
        ]
        payload = dict(sensor_error=None, batches=[dict(contacts=contacts) for _ in range(20)])
        expert = SimpleNamespace(
            case={"bottle_force_target_n": 2.5},
            gate=SimpleNamespace(acquired={"bottle"}),
            env=SimpleNamespace(dt=1 / 600, take_action_cnt=[12]),
            telemetry=SimpleNamespace(
                contacts=SimpleNamespace(
                    sample=Mock(side_effect=AssertionError("contact events must not be drained twice"))
                ),
                sample=Mock(),
                native_payload=payload,
                paths={"bottle": "/bottle"},
                robot_root="/robot",
                mapping={"left": {"l_thumb": "thumb", "l_index": "index"}},
            ),
            arm_by_side={"left": SimpleNamespace(arm_key="left_arm", grip_key="left_hand")},
            grasp_closures={"left_arm": SimpleNamespace(indices={"thumb": [0], "index": [1]})},
            grasp_hand={"left_arm": np.zeros(2)},
            hand={"left_hand": np.zeros(2)},
            closed_by_side={"left": np.ones(2)},
            planning_reports={},
        )
        ScrewTask.maintain_grip_force(expert)
        np.testing.assert_array_equal(expert.hand["left_hand"], [0, 0.001])
        measured = expert.planning_reports["bottle_grip_force_feedback"]["measured_force_n"]
        self.assertAlmostEqual(measured["thumb"], 3)
        self.assertAlmostEqual(measured["index"], 1.2)
        ScrewTask.maintain_grip_force(expert)
        np.testing.assert_array_equal(expert.hand["left_hand"], [0, 0.001])
        expert.gate.acquired.add("target")
        expert.case["cap_force_target_n"] = 2.0
        expert.arm_by_side["right"] = SimpleNamespace(arm_key="right_arm", grip_key="right_hand")
        expert.grasp_closures["right_arm"] = SimpleNamespace(indices={"thumb": [0], "index": [1]})
        expert.grasp_hand["right_arm"] = np.zeros(2)
        expert.hand["right_hand"] = np.zeros(2)
        expert.closed_by_side["right"] = np.ones(2)
        expert.telemetry.paths["target"] = "/cap"
        expert.telemetry.mapping["right"] = {"r_thumb": "thumb", "r_index": "index"}
        contacts.extend(
            [
                dict(actor0="/robot/r_thumb", actor1="/cap", impulses=[[0, 0, 0.005]]),
                dict(actor0="/robot/r_index", actor1="/cap", impulses=[[0, 0, 0.001]]),
            ]
        )
        ScrewTask.maintain_grip_force(expert, "right", "target", "cap_force_target_n")
        np.testing.assert_array_equal(expert.hand["right_hand"], [0, 0.001])
        ScrewTask.maintain_grip_force(expert, "right", "target", "cap_force_target_n")
        np.testing.assert_array_equal(expert.hand["right_hand"], [0, 0.001])
        expert.env.take_action_cnt[0] += 1
        expert.case["balance_grip_force"] = True
        expert.case["cap_force_target_n"] = 5.0
        ScrewTask.maintain_grip_force(expert, "right", "target", "cap_force_target_n")
        # Both digits are below the requested force. Advancing only the weaker
        # opposing digit avoids pushing the cap away with the stronger thumb.
        np.testing.assert_array_equal(expert.hand["right_hand"], [0, 0.002])
        self.assertEqual(expert.planning_reports["cap_grip_force_feedback"]["advancing_digits"], ["index"])
        ScrewTask.maintain_grip_force(expert)
        np.testing.assert_array_equal(expert.hand["left_hand"], [0, 0.002])
        expert.env.take_action_cnt[0] += 1
        contacts[1]["impulses"] = [[float("nan"), 0, 0]]
        with self.assertRaisesRegex(GraspFailure, "nonfinite_native_bottle_grip_force"):
            ScrewTask.maintain_grip_force(expert)
        np.testing.assert_array_equal(expert.hand["left_hand"], [0, 0.002])
        expert.case = {}
        expert.telemetry.sample.reset_mock()
        ScrewTask.maintain_grip_force(expert)
        expert.telemetry.sample.assert_not_called()

    def test_scaled_preshape_retains_mesh_certificates_and_reaches_full_target(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe

        names = ["r_" + digit + "_joint" for digit in ["thumb", "index", "middle", "ring", "pinky"]]
        geometry = SimpleNamespace(
            clear=Mock(return_value=(True, None)), certify_segment=Mock(return_value=(True, {"passed": True}))
        )
        guard = SimpleNamespace(
            snapshot=lambda arm: (dict.fromkeys(names, 0), [0, 0, 0, 1, 0, 0, 0]),
            geometry=geometry,
            scene_obstacles=(),
            scene_allowed_pairs=(),
        )
        arm = SimpleNamespace(arm_key="right", grip_key="hand", robot=SimpleNamespace(gripper_joints_name=names))
        expert = SimpleNamespace(
            arm_mesh_guard=guard,
            planning_reports={},
            hand={"hand": np.zeros(5)},
            hold={"right": np.zeros(7)},
            check_held=Mock(),
            motion_time_scale=1 / 3,
        )
        order = ["middle", "ring", "little", "thumb", "index"]
        actions = list(BimanualScrewProbe.preshape_hand(expert, arm, np.ones(5), [order], "target"))
        self.assertEqual(len(actions), 50)
        self.assertEqual(geometry.certify_segment.call_count, 5)
        np.testing.assert_array_equal(actions[-1]["hand"], np.ones(5))

    def test_thread_braking_preserves_reference_acceleration_and_source_clearance(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        expert = ScrewTask.__new__(ScrewTask)
        arm = SimpleNamespace(
            arm_key="right",
            grip_key="hand",
            cols=list(range(7)),
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.zeros(3),
            pose=lambda: (np.zeros(3), Rotation.identity()),
            key=SimpleNamespace(
                data=SimpleNamespace(joint_pos=np.zeros((1, 7)), soft_joint_pos_limits=np.array([[[-3, 3]] * 7]))
            ),
        )
        expert.hold, expert.hand, expert.bias = {"right": np.zeros(7)}, {"hand": np.zeros(20)}, {"right": np.zeros(7)}
        expert.velocity = {"right": np.array([0.4, -0.2, 0, 0, 0, 0, 0])}
        expert.grasp_hand = {"right": np.zeros(20)}
        expert.command_velocity_limit, expert.command_acceleration_limit = 0.8, 1.5
        expert.check_held, expert.refresh_screw_geometry = Mock(), Mock()
        expert.arm_mesh_guard = SimpleNamespace(certify_direct=Mock(return_value=True), report={"passed": True})
        expert.planning_reports = {}
        previous_position = np.zeros(7)
        previous_velocity = expert.velocity["right"].copy()
        actions = []
        for action in expert.brake_thread_arm(arm, "brake"):
            velocity = (action["right"] - previous_position) * 30
            self.assertLessEqual(np.max(np.abs(velocity - previous_velocity)), 1.5 / 30 + 1e-10)
            self.assertLessEqual(np.max(np.abs(velocity)), np.max(np.abs(previous_velocity)) + 1e-10)
            previous_position, previous_velocity = action["right"].copy(), velocity
            actions.append(action)
        self.assertEqual(len(actions), 8)
        np.testing.assert_allclose(expert.velocity["right"], 0, atol=1e-8)
        expert.velocity["right"][0] = 0.3
        before = expert.hold["right"].copy()
        expert.arm_mesh_guard.certify_direct.return_value = False
        with self.assertRaisesRegex(GraspFailure, "no_source_clear_thread_braking_step"):
            next(expert.brake_thread_arm(arm, "rejected_brake"))
        np.testing.assert_array_equal(expert.hold["right"], before)

    def test_unlimited_debug_horizon_copies_only_instance_deadline(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        for unlimited in [False, True]:
            original_spec = {"max_steps": 5400, "stages": [{"contact": "required"}]}
            native = SimpleNamespace(judge=SimpleNamespace(spec=original_spec), intended_colliders=set())
            env = SimpleNamespace(
                task_name="g1d_bimanual_unscrew",
                ensure_measurements=lambda: native,
                step_lim=sys.maxsize if unlimited else 5400,
                unscrew_world={"colliders": []},
            )

            def initialize(expert, env):
                from scripts.dexhands.bench.grasp_gate import GraspGate

                expert.gate = GraspGate()
                expert.model = "g1d_wuji_hand2_2"
                expert.case = {"control_step_limit": "unlimited"} if unlimited else {}
                expert.planning_reports = {}
                expert.telemetry = SimpleNamespace()
                expert.arm_mesh_guard = SimpleNamespace(geometry=None, scene_obstacles=[{}])

            with (
                patch.object(BimanualScrewProbe, "__init__", initialize),
                patch.object(ScrewTask, "refresh_screw_geometry", Mock()),
            ):
                expert = ScrewTask(env)
            self.assertEqual(original_spec["max_steps"], 5400)
            self.assertEqual(native.judge.spec["stages"], original_spec["stages"])
            self.assertEqual(native.judge.spec["max_steps"], sys.maxsize if unlimited else 5400)
            self.assertEqual("native_horizon" in expert.planning_reports, unlimited)

    def test_open_cap_requires_fresh_grip_evidence_and_preserves_bottle_hold(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspGate
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        gate = GraspGate(hold_frames=3)
        row = dict(fingers=["thumb", "index"], upright_deg=0, relative=[0, 0, 0])
        for label in ["bottle", "target"]:
            for step in range(3):
                gate.sample(label, step, row, "grip")
        arm = SimpleNamespace(
            arm_key="right",
            grip_key="hand",
            grasp_point=lambda: np.zeros(3),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        expert = SimpleNamespace(
            gate=gate,
            arm_by_side={"right": arm},
            grasp_hand={"right": np.zeros(20)},
            hand={"hand": np.zeros(20)},
            open_by_side={"right": np.zeros(20)},
            motion_time_scale=1.0,
            check_held=Mock(),
            command=Mock(return_value={}),
        )
        next(ScrewTask.open_cap(expert, "open_for_test"))
        self.assertEqual(gate.acquired, {"bottle"})
        self.assertIn(("bottle", "grip"), gate.history)
        self.assertNotIn(("target", "grip"), gate.history)
        self.assertNotIn("target", gate.reference)
        self.assertFalse(gate.sample("target", 100, row, "grip"))
        self.assertFalse(gate.sample("target", 101, row, "grip"))
        self.assertTrue(gate.sample("target", 102, row, "grip"))

    def test_bimanual_telemetry_reuses_frozen_native_contact_payload(self):
        from io import StringIO
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.prop_probe import BimanualScrewTelemetry

        payload = dict(sensor_error=None, batches=[dict(contacts=[]) for _ in range(20)])
        contacts = SimpleNamespace(sample=Mock(return_value=payload), active={}, robot_paths=[])
        arm = SimpleNamespace(pose=lambda: (np.zeros(3), Rotation.identity()), grasp_point=lambda: np.zeros(3))
        telemetry = BimanualScrewTelemetry.__new__(BimanualScrewTelemetry)
        telemetry.expert = SimpleNamespace(
            env=SimpleNamespace(take_action_cnt=[1]),
            arm_by_side={"left": arm, "right": arm},
            table=0,
            case={"expert_variant": "wuji22_unscrew_full_v1"},
        )
        telemetry.contacts = contacts
        telemetry.paths = {"bottle": "/bottle", "target": "/cap"}
        telemetry.mapping = {"left": {}, "right": {}}
        telemetry.robot_root = "/robot"
        telemetry.intended_pairs = set()
        telemetry.baseline, telemetry.step, telemetry.rows, telemetry.native_payload = None, None, None, None
        telemetry.bodies = lambda: {name: (np.zeros(3), Rotation.identity()) for name in ["bottle", "cap"]}
        telemetry.obj = SimpleNamespace(
            names=["bottle", "cap"],
            body_view=SimpleNamespace(
                get_velocities=lambda: np.zeros((2, 6)),
            ),
        )
        telemetry.log = StringIO()
        with patch("scripts.dexhands.bench.grasp_telemetry.cup_forbidden_impulse", return_value=(0, None)):
            first = telemetry.sample()
            self.assertIs(telemetry.native_payload, payload)
            self.assertIs(telemetry.sample(), first)
            self.assertEqual(contacts.sample.call_count, 1)
            telemetry.expert.env.take_action_cnt[0] += 1
            second_payload = dict(sensor_error=None, batches=[dict(contacts=[]) for _ in range(20)])
            contacts.sample.return_value = second_payload
            telemetry.sample()
            self.assertIs(telemetry.native_payload, second_payload)
            self.assertEqual(contacts.sample.call_count, 2)

    def test_position_gain_increases_response_with_bounded_motor_reference(self):
        from types import SimpleNamespace

        import numpy as np

        from scripts.dexhands.bench.beans_demo import CupPour

        arm = SimpleNamespace(
            arm_key="right_arm",
            grip_key="right_hand",
            cols=list(range(7)),
            key=SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-2, 2]] * 7]))),
        )

        def expert(gain):
            return SimpleNamespace(
                hold={"right_arm": np.zeros(7)},
                velocity={"right_arm": np.zeros(7)},
                hand={},
                command_position_gain=gain,
            )

        slow, fast = expert(1.5), expert(4.5)
        arguments = (arm, np.zeros(3), None, np.zeros(20))
        a = CupPour.command(slow, *arguments, joint_target=np.ones(7) * 0.001)
        b = CupPour.command(fast, *arguments, joint_target=np.ones(7) * 0.001)
        np.testing.assert_allclose(b["right_arm"], 3 * a["right_arm"])
        before_velocity = fast.velocity["right_arm"].copy()
        for _ in range(150):
            CupPour.command(fast, *arguments, joint_target=np.ones(7))
            self.assertLessEqual(np.max(np.abs(fast.velocity["right_arm"])), 0.4 + 1e-12)
            self.assertLessEqual(np.max(np.abs(fast.velocity["right_arm"] - before_velocity)) * 30, 0.6 + 1e-12)
            before_velocity = fast.velocity["right_arm"].copy()

    def test_motion_timing_scales_references(self):
        from unittest.mock import Mock, patch

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        expert = ScrewTask.__new__(ScrewTask)
        expert.motion_time_scale = 0.5
        expert.refresh_screw_geometry = Mock()
        with patch.object(BimanualScrewProbe, "move", return_value=iter([])) as move:
            list(expert.move(None, None, None, None, 90, "transit"))
        self.assertEqual(move.call_args.args[4], 45)

    def test_empty_reset_falls_back_only_before_motor_motion(self):
        from types import SimpleNamespace

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        for mode in ["success", "plan_failure", "partial_failure"]:
            calls = []
            env = SimpleNamespace(take_action_cnt=[0])

            def move(arm, point, rotation, hand, frames, phase):
                calls.append(phase)
                if phase == "right_empty_reset_in_place" and mode == "plan_failure":
                    raise GraspFailure("segment_endpoint_unreachable_reset")
                env.take_action_cnt[0] += 1
                yield {}
                if phase == "right_empty_reset_in_place" and mode == "partial_failure":
                    raise RuntimeError("No source-mesh-clear arm path")

            def close(point, rotation):
                calls.append("close")
                yield {}

            arm = SimpleNamespace(grasp_point=lambda: np.zeros(3), pose=lambda: (np.zeros(3), Rotation.identity()))
            expert = SimpleNamespace(
                case={"in_place_reset": True},
                contact_centre=lambda side: np.zeros(3),
                env=env,
                planning_reports={},
                move=move,
                open_by_side={"right": np.zeros(20)},
                close_cap=close,
                wait_pose=lambda *args: iter([]),
                telemetry=SimpleNamespace(
                    bodies=lambda: {
                        "cap": (np.zeros(3), Rotation.identity()),
                        "bottle": (np.zeros(3), Rotation.identity()),
                    }
                ),
            )
            if mode == "partial_failure":
                with self.assertRaisesRegex(RuntimeError, "No source-mesh-clear arm path"):
                    list(ScrewTask.regrasp_cap(expert, arm, Rotation.identity()))
                self.assertEqual(calls, ["right_empty_reset_in_place"])
            else:
                list(ScrewTask.regrasp_cap(expert, arm, Rotation.identity()))
                self.assertEqual(calls[-1], "close")
                self.assertEqual(len(calls), 2 if mode == "success" else 5)

    def test_native_turn_end_routes_to_physical_release_pull(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import numpy as np
        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        expert = ScrewTask.__new__(ScrewTask)
        expert.case = {}
        obj = SimpleNamespace(angle=4 * np.pi - 0.001, release_events=[])
        right = SimpleNamespace(
            arm_key="right", pose=lambda: (np.zeros(3), Rotation.identity()), grasp_point=lambda: np.zeros(3)
        )
        expert.grasp_hand = {"right": np.zeros(20)}
        expert.arm_by_side = {"right": right}
        expert.telemetry = SimpleNamespace(
            obj=obj,
            bodies=lambda: {
                "cap": (np.zeros(3), Rotation.identity()),
                "bottle": (np.zeros(3), Rotation.identity()),
            },
        )
        expert.env = SimpleNamespace(step_lim=2, take_action_cnt=[0])
        expert.hold_native = lambda *args: iter([])
        expert.thread_position_gain, expert.thread_lead_rad = 1.5, np.radians(10)
        expert.thread_velocity_limit, expert.thread_acceleration_limit = 0.8, 1.5
        expert.planning_reports = {}

        def stroke(*args):
            obj.angle = 4 * np.pi
            yield {}

        expert.thread_stroke = stroke
        expert.brake_thread_arm = lambda *args: iter([])
        expert.move = Mock(side_effect=RuntimeError("bounded pull requested"))
        with patch.object(BimanualScrewProbe, "actions", return_value=iter([])):
            with self.assertRaisesRegex(RuntimeError, "bounded pull requested"):
                list(expert.actions())
        self.assertEqual(expert.move.call_args.args[-1], "finish_native_thread_lift")

    def test_contact_ledger_checks_actual_native_substeps_and_frame_identity(self):
        from types import SimpleNamespace

        from scripts.g1d.unscrew_runtime.tabletop_unscrew import ScrewContacts

        for hz, count, wrong_frame in [(300, 10, False), (600, 20, False), (600, 19, False), (600, 20, True)]:
            ledger = ScrewContacts.__new__(ScrewContacts)
            ledger.env = SimpleNamespace(take_action_cnt=[1], dt=1 / hz)
            ledger.pending = [dict(control_step=0) for _ in range(count)]
            if wrong_frame:
                ledger.pending[-1]["control_step"] = 1
            ledger.frozen, ledger.rows, ledger.error = -2, [], None
            self.assertEqual(len(ledger.freeze()), count)
            self.assertEqual(ledger.error is None, count == hz // 30 and not wrong_frame)

    def test_full_native_uses_original_bottle_motion_rules(self):
        from scripts.dexhands.bench.prop_probe import BimanualScrewProbe
        from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

        self.assertEqual(BimanualScrewProbe.bottle_displacement_limit_m, 0.01)
        self.assertIsNone(ScrewTask.bottle_displacement_limit_m)
        raw, geometry = fixture()
        for body in raw["bodies"].values():
            body["pose"][0] += 0.02
        judge = Judge(task_spec())
        judge.update(registered_metrics(raw, geometry), 0)
        self.assertFalse(judge.terminal)
        self.assertFalse(judge.success)

    def test_full_grasp_gate_rejects_unloaded_contact_events(self):
        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.prop_probe import loaded_screw_contacts

        contacts = {
            "empty": dict(impulses=[]),
            "zero": dict(impulses=[[0, 0, 0]]),
            "below": dict(impulses=[[0, 0, 0.0000009]]),
            "loaded": dict(impulses=[[0, 0, 0.000002]]),
        }
        self.assertEqual(set(loaded_screw_contacts(contacts)), {"loaded"})
        pair = ("/finger", "/object")
        zero = dict(collider0=pair[0], collider1=pair[1], impulses=[[0, 0, 0]])
        loaded = dict(zero, event="persists", impulses=[[0.002, 0, 0]])
        empty = dict(zero, event="persists")
        active = {pair: zero}
        self.assertEqual(set(loaded_screw_contacts(active, [dict(contacts=[loaded, empty])])), {pair})
        self.assertEqual(loaded_screw_contacts(active, []), {})
        self.assertEqual(loaded_screw_contacts({}, [dict(contacts=[loaded])]), {})
        lost = dict(zero, event="lost")
        found = dict(zero, event="found")
        self.assertEqual(loaded_screw_contacts(active, [dict(contacts=[loaded, lost, found])]), {})
        self.assertEqual(loaded_screw_contacts(active, [dict(contacts=[empty])]), {})
        with self.assertRaises(GraspFailure):
            loaded_screw_contacts(active, [dict(contacts=[dict(loaded, impulses=[[float("nan"), 0, 0]])])])
        with self.assertRaises(GraspFailure):
            loaded_screw_contacts({"bad": dict(impulses=[[float("nan"), 0, 0]])})

    def test_faster_references_fit_original_motion_limits(self):
        import numpy as np

        from scripts.dexhands.bench.joint_segments import segment_references

        start, end = np.zeros(7), np.ones(7)
        baseline = list(segment_references(start, end, 1))
        fast = list(segment_references(start, end, 1, 0.8, 1.5))
        self.assertLess(len(fast), len(baseline))
        positions = np.vstack([start] + [q for q, _ in fast])
        velocity = np.diff(positions, axis=0) * 30
        acceleration = np.diff(np.vstack([np.zeros(7), velocity, np.zeros(7)]), axis=0) * 30
        self.assertLessEqual(np.max(np.abs(velocity)), 0.8)
        self.assertLessEqual(np.max(np.abs(acceleration)), 1.5)
        for speed, accel in [(0, 1), (1.3, 1), (0.8, 4.1)]:
            with self.assertRaises(ValueError):
                list(segment_references(start, end, 1, speed, accel))

    def test_registered_hands_reuse_original_source_neck_contact_region(self):
        from scripts.g1d.unscrew_runtime.tabletop_screw import allowed_contact_pairs

        raw, geometry = fixture()
        geometry["cap"]["reference_pose"] = [0, 0, 0.22, 1, 0, 0, 0]
        world = dict(
            body_geometry=geometry,
            colliders=[
                dict(name="neck", label="bottle", vertices=[[-0.01, -0.01, 0.21], [0.01, 0.01, 0.22]]),
                dict(name="barrel", label="bottle", vertices=[[-0.03, -0.03, 0], [0.03, 0.03, 0.15]]),
                dict(name="cap", label="cap", vertices=[[-0.01, -0.01, 0.212], [0.01, 0.01, 0.228]]),
            ],
        )
        pairs = set(allowed_contact_pairs(["l_thumb", "r_index", "r_palm"], world, raw["finger_link_mapping"]))
        self.assertIn(("l_thumb", "barrel"), pairs)
        self.assertIn(("r_index", "neck"), pairs)
        self.assertIn(("r_index", "cap"), pairs)
        self.assertNotIn(("r_index", "barrel"), pairs)
        self.assertFalse(any(name == "r_palm" for name, _ in pairs))

    def test_reset_wrapper_forwards_layout_joint_configuration(self):
        import ast
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock

        source = Path(__file__).resolve().parents[3] / "task/RoboDojo/tasks/g1d_bimanual_unscrew.py"
        tree = ast.parse(source.read_text())
        method = next(
            node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "restore_reset_pose"
        )
        original = Mock()
        positions, velocities = object(), object()
        key = SimpleNamespace(
            data=SimpleNamespace(
                joint_pos_target=SimpleNamespace(clone=lambda: positions),
                joint_vel_target=SimpleNamespace(clone=lambda: velocities),
            ),
            write_joint_state_to_sim=Mock(),
        )
        namespace = dict(
            original_reset=original, self=SimpleNamespace(robot_manager=SimpleNamespace(robot_key=[key, key]))
        )
        exec(
            compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(source), "exec"),
            namespace,
        )
        layout_joints = [{"left_arm": [0] * 7}]
        namespace["restore_reset_pose"](layout_joints, preserve=True)
        original.assert_called_once_with(layout_joints, preserve=True)
        key.write_joint_state_to_sim.assert_called_once_with(positions, velocities)

    def test_judge_uses_the_reporting_coverage_of_its_bound_native_measurement(self):
        from pathlib import Path
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scripts.g1d.unscrew_runtime.telemetry import RawTelemetry

        with tempfile.TemporaryDirectory() as directory:
            for bound, legacy in [(True, False), (False, True)]:
                judge = Mock(success=False, terminal=False)
                judge.result.return_value = {}
                expert = SimpleNamespace(
                    env=SimpleNamespace(take_action_cnt=[1], rsr_contacts=SimpleNamespace(seen=legacy), success=[True]),
                    last=-1,
                    judge=judge,
                    frames=[],
                    stream=Path(directory) / ("measure_" + str(bound)),
                    measure=lambda: dict(raw=dict(contact_reporting_seen=bound)),
                )
                RawTelemetry.update(expert)
                if bound:
                    judge.fail.assert_not_called()
                else:
                    judge.fail.assert_called_once_with("contact_sensor_unverified")

    def test_only_assigned_opposing_digits_count_and_swapping_hands_fails(self):
        raw, geometry = fixture()
        self.assertEqual(
            assigned_contacts(raw["gripper_pairs"], raw["finger_link_mapping"]), {"bottle": True, "cap": True}
        )
        self.assertFalse(assigned_contacts(raw["gripper_pairs"][:-1], raw["finger_link_mapping"])["cap"])
        raw["gripper_pairs"] = [(path, "cap" if body == "bottle" else "bottle") for path, body in raw["gripper_pairs"]]
        metrics = registered_metrics(raw, geometry)
        self.assertFalse(metrics["mechanism"]["different_hands"])

    def test_release_requires_native_contact_clearance_and_measured_tip_separation(self):
        raw, geometry = fixture()
        self.assertFalse(registered_metrics(raw, geometry)["cap"]["released"])
        raw["gripper_pairs"] = raw["gripper_pairs"][:2]
        self.assertTrue(registered_metrics(raw, geometry)["cap"]["released"])
        raw["right_fingertip_positions_world_m"][1][0] = 0.032
        self.assertFalse(registered_metrics(raw, geometry)["cap"]["released"])
        raw["right_fingertip_positions_world_m"][1][0] = 0.053
        raw["gripper_pairs"].append(("/robot/r_palm", "cap"))
        self.assertFalse(registered_metrics(raw, geometry)["cap"]["released"])
        raw["finger_joint_positions"]["right"] = [0]
        with self.assertRaises(ValueError):
            registered_metrics(raw, geometry)

    def test_contact_threshold_and_original_thread_joint_checks_reject_unsafe_claims(self):
        raw, geometry = fixture()
        raw["max_forbidden_impulse"] = 0.000002
        self.assertTrue(registered_metrics(raw, geometry)["safety"]["robot_collision"])
        raw["max_forbidden_impulse"] = 0
        raw["native_screw_joint_positions"]["thread_lift"] = 0.005
        with self.assertRaisesRegex(ValueError, "joint/pose"):
            registered_metrics(raw, geometry)

    def test_original_stages_need_real_release_zone_and_stability(self):
        raw, geometry = fixture()
        judge = Judge(task_spec())
        metrics = registered_metrics(raw, geometry)
        for step in range(60):
            judge.update(metrics, step)
        self.assertFalse(judge.success)
        self.assertEqual(judge.stage, 2)
        separated = copy.deepcopy(raw)
        separated["bodies"]["cap"]["pose"][2] += 0.04
        for step in range(60, 90):
            judge.update(registered_metrics(separated, geometry), step)
        self.assertEqual(judge.stage, 3)
        released = copy.deepcopy(raw)
        released["gripper_pairs"] = raw["gripper_pairs"][:2]
        released["bodies"]["cap"]["pose"][:3] = [0.3, -0.4, 0.742]
        metrics = registered_metrics(released, geometry)
        for step in range(90, 180):
            judge.update(metrics, step)
        self.assertTrue(judge.success)
        for error in ["body_motion", "base_motion", "missing_finger"]:
            broken = copy.deepcopy(released)
            if error == "body_motion":
                broken["bodies"]["bottle"]["angular_velocity"] = [0, 0, 0.3]
            elif error == "base_motion":
                broken["base_pose"][0] = 0.002
            else:
                broken["gripper_pairs"] = broken["gripper_pairs"][:1]
            trial = Judge(task_spec())
            frame = registered_metrics(broken, geometry)
            for step in range(150):
                trial.update(frame, step)
            self.assertFalse(trial.success)


if __name__ == "__main__":
    unittest.main()


def test_bottle_closure_projects_onto_native_outer_wall_at_each_pad_height():
    import itertools

    import numpy as np
    import pytest
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.wuji22_unscrew import bottle_closure_targets

    def box(radius, low, high):
        return dict(
            native_body="bottle",
            vertices_body_local=list(itertools.product([-radius, radius], [-radius, radius], [low, high])),
        )

    colliders = [box(0.03, -0.1, 0.02), box(0.02, 0.02, 0.1)]
    proposal = {"contact_points_hand_frame_m": [[0.025, 0, 0], [-0.025, 0, 0.05], [0, 0.025, 0.05]]}
    identity = Rotation.identity()
    targets, normals = bottle_closure_targets(colliders, proposal, np.zeros(3), identity, np.zeros(3), identity)
    assert np.allclose(targets, [[0.03, 0, 0], [-0.02, 0, 0.05], [0, 0.02, 0.05]])
    assert np.allclose(normals, [[-1, 0, 0], [1, 0, 0], [0, -1, 0]])
    turn = Rotation.from_euler("xyz", [15, -20, 35], degrees=True)
    offset = np.array([0.1, -0.4, 0.8])
    moved_targets, moved_normals = bottle_closure_targets(colliders, proposal, offset, turn, offset, turn)
    assert np.allclose(moved_targets, targets)
    assert np.allclose(moved_normals, normals)
    overlapping = [box(0.01, -0.1, 0.1), box(0.03, -0.1, 0.1)]
    targets, _ = bottle_closure_targets(overlapping, proposal, np.zeros(3), identity, np.zeros(3), identity)
    assert np.allclose(np.max(np.abs(targets[:, :2]), axis=1), 0.03)
    with pytest.raises(ValueError, match="height misses"):
        bottle_closure_targets(
            colliders, {"contact_points_hand_frame_m": [[0.03, 0, 0.2]]}, np.zeros(3), identity, np.zeros(3), identity
        )


def test_native_left_closure_callback_uses_current_bottle_wall_fit():
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

    source = {"contact_digits": ["thumb", "index", "middle"]}
    profile = SimpleNamespace(_replace=Mock(return_value="updated_profile"))
    expert = SimpleNamespace(
        case={"retarget_bottle_at_contact": True, "bottle_closure_inset_m": 0.001},
        proposals={"left": {"closed": source}},
        telemetry=SimpleNamespace(bodies=lambda: {"bottle": (np.zeros(3), Rotation.identity())}),
        env=SimpleNamespace(unscrew_world={"colliders": []}),
        refresh_screw_geometry=Mock(),
        closed_by_side={"left": np.zeros(20), "right": np.zeros(20)},
        profile=profile,
    )
    arm = SimpleNamespace(pose=lambda: (np.zeros(3), Rotation.identity()))
    points, normals = np.zeros((3, 3)), np.ones((3, 3))
    with (
        patch("scripts.dexhands.bench.wuji22_unscrew.bottle_closure_targets", return_value=(points, normals)),
        patch(
            "scripts.dexhands.bench.contact_control.certified_contact_closure",
            return_value={"positions_rad": np.ones(20)},
        ) as fit,
    ):
        ScrewTask.prepare_native_closure(expert, arm, "bottle", None)
    assert fit.call_args.args[2] is source
    assert fit.call_args.args[-2:] == ("native_bottle_wall_closure", 0.001)
    assert np.all(expert.closed_by_side["left"] == 1)
    assert np.all(expert.closed_by_side["right"] == 0)
    assert expert.profile == "updated_profile"


def test_cap_wall_projection_uses_same_assembly_cap_only():
    import itertools

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.wuji22_unscrew import bottle_closure_targets

    colliders = [
        dict(
            native_body=body,
            vertices_body_local=list(itertools.product([-radius, radius], [-radius, radius], [-0.01, 0.01])),
        )
        for body, radius in [("bottle", 0.04), ("cap", 0.015)]
    ]
    proposal = {"contact_points_hand_frame_m": [[0.025, 0, 0], [-0.025, 0, 0]]}
    identity = Rotation.identity()
    points, normals = bottle_closure_targets(
        colliders, proposal, np.zeros(3), identity, np.zeros(3), identity, body_label="cap"
    )
    np.testing.assert_allclose(points, [[0.015, 0, 0], [-0.015, 0, 0]])
    np.testing.assert_allclose(normals, [[-1, 0, 0], [1, 0, 0]])


def test_exact_screw_replay_preserves_actions_and_rejects_state_drift(tmp_path, monkeypatch):
    import hashlib
    import json
    from types import SimpleNamespace

    import h5py
    import numpy as np
    import pytest

    from scripts.dexhands.bench import beans_demo, native_trace_audit
    from scripts.dexhands.bench.grasp_gate import GraspFailure
    from scripts.dexhands.bench.wuji22_unscrew import ScrewTask

    task = "g1d_bimanual_unscrew"
    model = "g1d_wuji_hand2_2"
    result = dict(task=task, embodiment=model, frames=2, action_dimension=54, native_task_success=True)
    (tmp_path / "result.json").write_text(json.dumps(result))
    (tmp_path / "qa.json").write_text(json.dumps({"recording_integrity_passed": True}))
    source = tmp_path / "episode_000000.hdf5"
    keys = ("left_arm_joint_state", "left_ee_joint_state", "right_arm_joint_state", "right_ee_joint_state")
    with h5py.File(source, "w") as data:
        data.create_dataset("additional_info/case", data="{}")
        for key, width in zip(keys, (7, 20, 7, 20), strict=True):
            data.create_dataset("action/" + key + "s", data=np.stack([np.zeros(width), np.full(width, 0.05)]))
            data.create_dataset("state/" + key + "s", data=np.zeros((2, width)))
    receipt = dict(directory=str(tmp_path), sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    monkeypatch.setattr(beans_demo, "state_keys", lambda env: keys)
    monkeypatch.setattr(native_trace_audit, "audit", lambda *args: {"passed": True})
    expert = ScrewTask.__new__(ScrewTask)
    expert.model, expert.case, expert.planning_reports = model, {}, {}
    expert.env = SimpleNamespace(task_name=task)
    expert.native = SimpleNamespace(judge=Judge(task_spec()))
    expert.finish_check = lambda: None
    expert.replay_observed_state = {key: np.zeros(width) for key, width in zip(keys, (7, 20, 7, 20), strict=True)}
    actions = list(expert.replay_saved_actions(receipt))
    assert len(actions) == 2
    assert np.all(actions[1][keys[0]] == 0.05)
    assert expert.planning_reports["exact_screw_replay"]["source_hdf_sha256"] == receipt["sha256"]

    replay = expert.replay_saved_actions(receipt)
    next(replay)
    expert.replay_observed_state[keys[0]][0] = 0.002
    with pytest.raises(GraspFailure, match="exact_screw_replay_state_diverged_1"):
        next(replay)
