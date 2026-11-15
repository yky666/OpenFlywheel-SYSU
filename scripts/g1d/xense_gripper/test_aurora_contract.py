"""Fixed mounts share one rigid assembly while active jaw pairs still collide."""

from pathlib import Path
import unittest

from env.robot_manager.aurora_contract import fixed_assembly_pairs


class FixedAssemblyTests(unittest.TestCase):
    def test_registered_mounts_and_active_jaws(self):
        root = Path(__file__).resolve().parents[3]
        urdf = root / "real2sim/robot/g1d_aurora_lite_ws/g1d_aurora_lite_ws.urdf"
        pairs = {frozenset(pair) for pair in fixed_assembly_pairs(urdf.read_text())}
        for side in ("left", "right"):
            self.assertIn(frozenset((side + "_wrist_yaw_link", side + "_aurora_base_link")), pairs)
            self.assertNotIn(frozenset((side + "_aurora_positive_gel_link", side + "_aurora_negative_gel_link")), pairs)
            self.assertNotIn(frozenset((side + "_wrist_roll_link", side + "_wrist_yaw_link")), pairs)
        self.assertNotIn(frozenset(("left_aurora_base_link", "right_aurora_base_link")), pairs)


if __name__ == "__main__":
    unittest.main()
