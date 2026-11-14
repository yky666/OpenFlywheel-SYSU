"""Probe admission cannot be promoted into a full-task certificate."""

import ast
from pathlib import Path
import unittest

import numpy as np
from scipy.spatial.transform import Rotation


class PropScopeTests(unittest.TestCase):
    def test_folder_lift_clears_support_before_any_lateral_transfer(self):
        tree = ast.parse(Path(__file__).with_name("wuji22_folder.py").read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "vertical_lift_waypoints")
        namespace = dict(np=np)
        exec(compile(ast.Module(body=[function], type_ignores=[]), "folder-lift", "exec"), namespace)
        start, goal = np.array([0.1, -0.6, 0.73]), np.array([0.102, -0.598, 0.83])
        waypoints = namespace["vertical_lift_waypoints"](start, goal)
        np.testing.assert_allclose(np.array(waypoints[:-1])[:, :2], np.tile(start[:2], (4, 1)))
        np.testing.assert_allclose(waypoints[-1], goal)
        self.assertTrue(np.all(np.diff([start[2], *[p[2] for p in waypoints]]) > 0))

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


if __name__ == "__main__":
    unittest.main()
