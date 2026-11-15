"""Measured hand state must not be substituted by commanded joint targets."""

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np


class MeasuredHands(unittest.TestCase):
    def test_dexterous_arrays_and_dex1_scale_use_native_joints(self):
        path = Path(__file__).resolve().parents[3] / "env/observation_manager/obs_manager.py"
        tree = ast.parse(path.read_text())
        methods = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name in ["_measured_grippers", "_to_gripper_scale"]
        ]
        cls = ast.ClassDef(name="Observer", bases=[], keywords=[], body=methods, decorator_list=[])
        namespace = {"np": np}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(path), "exec"), namespace)
        for dim in [20, 22]:
            hand = SimpleNamespace(type="target", ee_type="dexhand", gripper_name="hand")
            dex1 = SimpleNamespace(
                type="target",
                ee_type="gripper",
                gripper_name="dex1",
                gripper_joints_name=["first", "mimic"],
                gripper_move={"mimic": ["mimic", 1, 0], "sign": 1},
                gripper_scale=[0, 0.04],
            )
            values = {"hand": {0: np.linspace(0.1, 0.7, dim)}, "dex1": {0: np.array([0.02, 0.02])}}
            observer = namespace["Observer"]()
            observer.robot_manager = SimpleNamespace(
                robot_list=[hand, dex1],
                get_end_effector_real_val=lambda robot, env_idx_list: values[robot.gripper_name],
            )
            measured = observer._measured_grippers([0])
            np.testing.assert_array_equal(measured["hand"][0], values["hand"][0])
            self.assertEqual(measured["dex1"][0], 0.5)
            measured["hand"][0][0] = -9
            self.assertEqual(values["hand"][0][0], 0.1)


if __name__ == "__main__":
    unittest.main()
