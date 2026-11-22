import unittest

import numpy as np

from scripts.dexhands.bench.joint_segments import JointSegments, lift_reference, segment_references


class JointSegmentsTests(unittest.TestCase):
    def test_precontact_scope_only_allows_selected_digits_on_the_assigned_cup(self):
        import inspect
        from types import SimpleNamespace

        from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

        source = inspect.getsource(OpposedPinchPour.refresh_scene_guard)
        source = source[source.index("        allowed = []") :]
        guard = SimpleNamespace(
            geometry=SimpleNamespace(
                colliders=[(name,) for name in ["l_thumb_tip", "l_middle_tip", "l_wrist", "r_index_tip", "r_wrist"]]
            )
        )
        expert = SimpleNamespace(
            arms=[SimpleNamespace(arm_key="left"), SimpleNamespace(arm_key="right")],
            objects=["source_cup", "target_cup"],
            grasp_hand={},
            precontact_label="source_cup",
            case={
                "precontact_group_contacts": True,
                "grasp_contact_groups": {"source_cup": ["thumb", "index", "middle"]},
            },
            telemetry=SimpleNamespace(
                mapping={"left": {"l_thumb_tip": "thumb", "l_middle_tip": "middle"}, "right": {"r_index_tip": "index"}}
            ),
        )
        exec(inspect.cleandoc(source), {"self": expert, "guard": guard})
        self.assertEqual(
            set(guard.scene_allowed_pairs), {("l_thumb_tip", "source_cup"), ("l_middle_tip", "source_cup")}
        )
        expert.case["precontact_group_contacts"] = False
        exec(inspect.cleandoc(source), {"self": expert, "guard": guard})
        self.assertEqual(guard.scene_allowed_pairs, [])

    def test_cup_constructor_preserves_native_table_height_for_pour_stage(self):
        import json
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts.dexhands.bench import wuji22_pinch_pour as cup

        def initialize(expert, env):
            expert.model = "g1d_wuji_hand2_2"
            expert.telemetry = SimpleNamespace(
                table=0.715,
                mapping={"left": {}, "right": {}},
                robot_root="/robot",
                paths={"source_cup": "/source", "target_cup": "/target"},
            )
            expert.arms = []

        with (
            patch.object(cup.FeedbackPour, "__init__", initialize),
            patch.dict(
                cup.os.environ,
                {
                    "ROBORSR_CASE_JSON": json.dumps(
                        dict(
                            cup_pinch_proposals={
                                side: {"closed": {"contact_digits": ["thumb", "index", "middle"]}}
                                for side in ("left", "right")
                            },
                            grasp_contact_groups={"source_cup": ["thumb", "index", "middle"]},
                            required_grasp_digits={"source_cup": ["thumb", "index"]},
                        )
                    ),
                },
            ),
            patch.object(cup, "native_table", return_value=(None, [])),
            patch("scripts.dexhands.bench.arm_mesh_guard.ArmMeshGuard"),
        ):
            expert = cup.OpposedPinchPour(SimpleNamespace())
        self.assertEqual(expert.table, expert.telemetry.table)
        self.assertEqual(expert.gate.required_digits, {"source_cup": {"thumb", "index"}})

    def test_cup_retargets_required_fingers_in_the_measured_wrist_frame(self):
        import json
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

        names = ["left_" + str(index) for index in range(8)]
        contract = dict(joints=names, limits={name: dict(lower=-1, upper=1) for name in names})
        surface = np.array([[-0.02, 0, 0], [0.02, 0, 0], [0, 0.02, 0]])
        normals = np.array([[1, 0, 0], [-1, 0, 0], [0, -1, 0]])
        source = dict(
            contact_digits=["thumb", "index", "middle"],
            surface_targets_hand_frame_m=surface,
            contact_normals_hand_frame=normals,
        )
        current = np.array([0.03, 0.02, 0])
        turn = Rotation.from_euler("z", 90, degrees=True)
        position = np.array([0.1, 0.2, 0.3])
        rotation = Rotation.from_euler("z", 30, degrees=True)
        arm = SimpleNamespace(arm_key="left_arm", REACH=np.zeros(3), pose=lambda: (position, rotation))
        expert = SimpleNamespace(
            proposals={"left": {"closed": source}},
            gate=SimpleNamespace(required_digits={"source_cup": {"thumb", "index"}}),
            object=lambda *args: (current, turn),
            refresh_scene_guard=Mock(),
            case={},
            model="g1d_wuji_hand2_2",
            closed_by_arm={},
            closure_paths={},
        )
        fit = Mock(return_value=dict(positions_rad=[0.2] * 8, closure_start_positions_rad=[0] * 8))
        with (
            patch("scripts.dexhands.bench.contact_control.certified_contact_closure", fit),
            patch.object(Path, "read_text", return_value=json.dumps({"hands": {"left": contract}})),
        ):
            OpposedPinchPour.retarget_cup_closure(
                expert, arm, "source_cup", np.zeros(3), Rotation.identity(), np.zeros(3), Rotation.identity()
            )
        self.assertEqual(fit.call_args.args[2]["contact_digits"], ["thumb", "index"])
        np.testing.assert_allclose(
            fit.call_args.args[3], rotation.inv().apply(current + turn.apply(surface) - position)[:2]
        )
        np.testing.assert_allclose(fit.call_args.args[4], rotation.inv().apply(turn.apply(normals))[:2], atol=1e-12)
        np.testing.assert_allclose(expert.closure_paths["left_arm"].target(0), np.zeros(8))
        np.testing.assert_allclose(expert.closure_paths["left_arm"].target(1), np.full(8, 0.2))

    def test_cup_stops_on_approach_contact_without_chasing_the_object(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure
        from scripts.dexhands.bench.wuji22_pinch_pour import OpposedPinchPour

        contact_point = np.array([0.08, 0, 0.1])
        arm = SimpleNamespace(
            arm_key="left_arm",
            grip_key="left_hand",
            q=lambda: np.zeros(7),
            grasp_point=lambda: contact_point.copy(),
            pose=lambda: (contact_point.copy(), Rotation.identity()),
        )
        row = {"fingers": []}
        calls = []

        def move(*args):
            calls.append(args)
            if len(calls) == 2:
                row["fingers"] = ["thumb"]
            yield {}

        def wait_pose(*args):
            yield from ()

        expert = SimpleNamespace(
            arms=[arm],
            hold={},
            objects=["source_cup"],
            plan=lambda *args: (np.zeros(3), Rotation.identity(), np.array([0.1, 0, 0.1])),
            object=lambda *args: (np.zeros(3), Rotation.identity(), np.ones(3), 0, 1),
            case_frames={"source_cup": {"stop_on_first_contact": True}},
            case={"follow_cup_pose_before_close": True},
            rotations=[Rotation.identity()],
            open_by_arm={"left_arm": np.zeros(8)},
            hand={"left_hand": np.zeros(8)},
            env=SimpleNamespace(take_action_cnt=[1]),
            planning_reports={},
            check_held=Mock(),
            command=Mock(return_value={}),
            move=move,
            wait_pose=wait_pose,
            telemetry=SimpleNamespace(sample=lambda: {"source_cup": row}),
            close_pinch=Mock(side_effect=GraspFailure("pinch_boundary")),
        )
        with self.assertRaisesRegex(GraspFailure, "pinch_boundary"):
            list(OpposedPinchPour.actions(expert))
        self.assertEqual(len(calls), 2)
        np.testing.assert_allclose(expert.close_pinch.call_args.args[2], contact_point)
        self.assertEqual(expert.planning_reports["source_cup_first_contact"]["approach_stage"], "approach")

    def test_reference_arrives_without_exceeding_existing_conservative_rates(self):
        start, goal = np.zeros(7), np.array([1.5, -0.8, 0.2, -2.0, 0.4, -0.4, 0.1])
        samples = np.array([start, *[q for q, _ in segment_references(start, goal, 60)]])
        velocity = np.diff(samples, axis=0) * 30
        acceleration = np.diff(velocity, axis=0) * 30
        np.testing.assert_allclose(samples[-1], goal)
        self.assertLessEqual(float(np.abs(velocity).max()), 0.4)
        self.assertLessEqual(float(np.abs(acceleration).max()), 0.6)

    def test_small_segment_retimes_without_relaxing_motion_bounds(self):
        start, goal = np.zeros(7), np.array([0.02, -0.01, 0, 0, 0, 0, 0])
        samples = np.array([start, *[q for q, _ in segment_references(start, goal, 12)]])
        self.assertLess(len(samples), 20)
        self.assertLessEqual(float(np.abs(np.diff(samples, axis=0) * 30).max()), 0.4)
        self.assertLessEqual(float(np.abs(np.diff(samples, n=2, axis=0) * 900).max()), 0.6)

    def test_blocked_path_preserves_actual_geometry_rejection(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        guard = SimpleNamespace(report={"passed": False, "rejections": [{"kind": "scene_clearance", "b": "table"}]})
        guard.path = Mock(side_effect=RuntimeError("No source-mesh-clear arm path"))
        arm = SimpleNamespace(arm_key="right", grip_key="hand", q=lambda: np.zeros(7))
        planner = SimpleNamespace(solve=lambda *args: np.ones(7) * 0.1, last_report={})
        expert = SimpleNamespace(
            planners={"right": planner}, planning_reports={}, hand={"hand": np.zeros(20)}, arm_mesh_guard=guard
        )
        with self.assertRaises(RuntimeError):
            next(JointSegments.move(expert, arm, None, None, np.zeros(20), 12, "lift"))
        self.assertEqual(expert.planning_reports["lift_mesh_sweep"], guard.report)

    def test_feedback_lift_never_moves_after_native_contact_failure(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scipy.spatial.transform import Rotation

        from scripts.dexhands.bench.grasp_gate import GraspFailure

        arm = SimpleNamespace(
            arm_key="right", grasp_point=lambda: np.array([0, 0, 0.8]), pose=lambda: (np.zeros(3), Rotation.identity())
        )
        expert = SimpleNamespace(
            planners={"right": object()},
            arm_mesh_guard=object(),
            grasp_hand={},
            check_held=Mock(side_effect=GraspFailure("lost contact")),
        )
        with self.assertRaisesRegex(GraspFailure, "lost contact"):
            next(
                JointSegments.feedback_lift(
                    expert, arm, np.array([0, 0, 1]), np.zeros(20), "lift", "target", Mock(), 0.04
                )
            )

    def test_settling_height_fluctuation_does_not_restart_initial_stall_detection(self):
        from types import SimpleNamespace

        from scipy.spatial.transform import Rotation

        samples = {"count": 0}

        def sample():
            samples["count"] += 1
            height = 0.1001 if samples["count"] in [1, 102] else 0.0999
            return {"target": {"height": height}}

        arm = SimpleNamespace(
            arm_key="right",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.array([0, 0, 0.8]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        planner = SimpleNamespace(
            lower=np.full(7, -2.0),
            upper=np.full(7, 2.0),
            solution_filter=None,
            goal_cache={},
            last_report={},
            solve=lambda *args: np.zeros(7),
        )
        guard = SimpleNamespace(report={}, certify_direct=lambda *args: True)
        expert = SimpleNamespace(
            planners={"right": planner},
            arm_mesh_guard=guard,
            grasp_hand={},
            telemetry=SimpleNamespace(sample=sample),
            check_held=lambda: None,
            lift_ready=lambda *args: samples["count"] >= 102,
            command=lambda *args, **kwargs: {"right": np.zeros(7)},
            planning_reports={},
            hold={},
            hand={},
            bias={},
            velocity={},
        )
        actions = list(
            JointSegments.feedback_lift(
                expert, arm, np.array([0, 0, 1.2]), np.zeros(20), "lift", "target", lambda arm: None, 0.1
            )
        )
        self.assertEqual(len(actions), 101)
        self.assertIn("target", expert.lift_hold_poses)

    def test_feedback_lift_optimizes_a_lead_smaller_than_the_goal_reuse_tolerance(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from scipy.spatial.transform import Rotation

        arm = SimpleNamespace(
            arm_key="right",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.array([0.0, 0.0, 0.8]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        planner = SimpleNamespace(
            lower=np.full(7, -2.0),
            upper=np.full(7, 2.0),
            solution_filter=None,
            goal_cache={},
            last_report={},
        )

        def solve(point, rotation):
            self.assertGreater(point[2], 0.8)
            self.assertLess(point[2] - 0.8, 0.004)
            np.testing.assert_array_equal(planner.previous_goal, np.zeros(7))
            # Mirrors PosePlanner's direct reuse of an approximately valid
            # preferred goal, which would otherwise return the measured pose.
            return np.zeros(7) if planner.preferred_seeds else np.full(7, 0.0001)

        planner.solve = solve
        expert = SimpleNamespace(
            planners={"right": planner},
            arm_mesh_guard=SimpleNamespace(report={}, certify_direct=lambda *args: True),
            grasp_hand={},
            telemetry=SimpleNamespace(sample=lambda: {"target": {"height": 0.0}}),
            check_held=Mock(),
            command=lambda *args, **kwargs: {"right": kwargs["joint_target"].copy()},
            planning_reports={},
            hold={},
            hand={},
            bias={},
            velocity={},
        )
        actions = JointSegments.feedback_lift(
            expert, arm, np.array([0.0, 0.0, 1.0]), np.zeros(20), "lift", "target", lambda arm: None, 0.05
        )
        np.testing.assert_array_equal(next(actions)["right"], np.full(7, 0.0001))
        actions.close()

    def test_feedback_lift_retries_ik_branches_against_actual_motor_sweeps(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from scipy.spatial.transform import Rotation

        arm = SimpleNamespace(
            arm_key="right",
            q=lambda: np.zeros(7),
            grasp_point=lambda: np.array([0.0, 0.0, 0.8]),
            pose=lambda: (np.zeros(3), Rotation.identity()),
        )
        original_filter = object()
        planner = SimpleNamespace(
            lower=np.full(7, -2.0),
            upper=np.full(7, 2.0),
            solution_filter=original_filter,
            last_report={},
            goal_cache={},
        )
        unsafe, safe = np.full(7, 0.01), np.full(7, -0.01)
        checked = []

        def solve(point, rotation):
            for candidate in [unsafe, safe]:
                checked.append(candidate.copy())
                if planner.solution_filter(candidate):
                    return candidate
            return None

        planner.solve = solve
        guard = SimpleNamespace(report={}, certify_direct=lambda arm, start, goal: goal[0] < 0)
        expert = SimpleNamespace(
            planners={"right": planner},
            arm_mesh_guard=guard,
            grasp_hand={},
            check_held=Mock(),
            telemetry=SimpleNamespace(sample=lambda: {"target": {"height": 0.0}}),
            planning_reports={},
            hold={},
            hand={},
            bias={},
            velocity={},
        )

        def preview(expert, arm, point, rotation, hand, target):
            return {"right": target.copy()}, SimpleNamespace(hold={}, hand={}, bias={}, velocity={})

        with patch("scripts.dexhands.bench.joint_segments.preview_motor_command", side_effect=preview):
            actions = JointSegments.feedback_lift(
                expert,
                arm,
                np.array([0.0, 0.0, 1.0]),
                np.zeros(20),
                "lift",
                "target",
                lambda arm: None,
                0.05,
            )
            np.testing.assert_array_equal(next(actions)["right"], safe)
            actions.close()
        self.assertEqual(len(checked), 2)
        self.assertIs(planner.solution_filter, original_filter)
        np.testing.assert_array_equal(planner.lower, np.full(7, -2.0))
        np.testing.assert_array_equal(planner.upper, np.full(7, 2.0))

    def test_feedback_lift_moves_vertically_with_bounded_lead_and_ceiling(self):
        current = np.array([0.2, -0.6, 0.8])
        point = lift_reference(current, [0.2, -0.6], 0.801, 2)
        np.testing.assert_allclose(point, [0.2, -0.6, 0.801])
        self.assertLessEqual(lift_reference(current, current[:2], 1.2, 1)[2] - current[2], 0.04 / 1.5 + 1e-12)
        with self.assertRaises(ValueError):
            lift_reference([0, 0, float("nan")], [0, 0], 1, 1)

    def test_vertical_reference_accounts_for_existing_position_servo_gain(self):
        position = np.array([0.2, -0.6, 0.8])
        for index in range(180):
            target = lift_reference(position, position[:2], 1.16, (index + 1) / 30)
            position += 1.5 * (target - position) / 30
        self.assertGreater(position[2] - 0.8, 0.20)
        self.assertLess(position[2], 1.16)

    def test_nonfinite_or_wrong_dimension_is_rejected(self):
        for goal in [np.ones(6), np.full(7, np.nan)]:
            with self.assertRaises(ValueError):
                list(segment_references(np.zeros(7), goal, 60))


if __name__ == "__main__":
    unittest.main()


def test_cup_planning_and_execution_share_configured_heights():
    from scripts.dexhands.bench.wuji22_pinch_pour import grasp_motion_heights

    np.testing.assert_allclose(grasp_motion_heights({}), [0.07, 0.12])
    np.testing.assert_allclose(grasp_motion_heights({"hover_m": 0.02, "lift_m": 0.14}), [0.02, 0.14])
    for frame in [{"hover_m": -1}, {"lift_m": 0}, {"lift_m": 0.06}, {"lift_m": 0.105}, {"hover_m": float("nan")}]:
        try:
            grasp_motion_heights(frame)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid cup motion heights admitted")


def test_pose_wait_preserves_the_last_commanded_hand_shape():
    from types import SimpleNamespace

    from scipy.spatial.transform import Rotation

    from scripts.dexhands.bench.beans_demo import CupPour

    expert = CupPour.__new__(CupPour)
    commanded = np.full(20, 0.23)
    expert.hand = {"right_hand": commanded}
    expert.profile = SimpleNamespace(preshape=np.zeros(20))
    expert.planners = {}
    expert.check_held = lambda: None
    expert.command = lambda arm, point, rotation, hand, target: hand.copy()
    arm = SimpleNamespace(
        arm_key="right_arm",
        grip_key="right_hand",
        grasp_point=lambda: np.zeros(3),
        pose=lambda: (np.zeros(3), Rotation.identity()),
    )
    motion = expert.wait_pose(arm, "target_cup", np.ones(3), Rotation.identity())
    np.testing.assert_array_equal(next(motion), commanded)
    motion.close()
