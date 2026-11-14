"""Probe admission cannot be promoted into a full-task certificate."""

import ast
from pathlib import Path
import unittest

import numpy as np
from scipy.spatial.transform import Rotation


class PropScopeTests(unittest.TestCase):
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
