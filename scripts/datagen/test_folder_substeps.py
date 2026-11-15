import unittest

from scripts.g1d.folder_runtime.shape import verify_substeps


class NativeSubstepCoverage(unittest.TestCase):
    def raw(self):
        rows = []
        for i in range(10):
            rows.append(
                dict(
                    physics_index=i,
                    control_step=4,
                    target_net_impulse=[0, 0, 0.006 if i == 3 else 0],
                    robot_target_impulse=[0, 0, 0],
                    active_gripper_contacts=[],
                    max_forbidden_impulse=0.0,
                    target_max_impulse=0.006 if i >= 3 else 0.0,
                    contact_sensor_error=None,
                )
            )
        return dict(
            physics_dt=1 / 300,
            expected_physics_steps=10,
            substep_contacts=rows,
            target_net_impulse=[0, 0, 0.006],
            robot_target_impulse=[0, 0, 0],
            active_gripper_contacts=[],
            max_forbidden_impulse=0.0,
            target_max_impulse=0.006,
            contact_reporting_seen=True,
            contact_sensor_error=None,
        )

    def test_transient_contact_is_preserved_with_zero_final_sample(self):
        r = self.raw()
        self.assertEqual(r["substep_contacts"][-1]["target_net_impulse"], [0, 0, 0])
        self.assertTrue(verify_substeps(r, 4))

    def test_missing_or_reordered_samples_rejected(self):
        r = self.raw()
        r["substep_contacts"].pop(3)
        with self.assertRaises(ValueError):
            verify_substeps(r, 4)
        r = self.raw()
        r["substep_contacts"][4]["physics_index"] = 3
        with self.assertRaises(ValueError):
            verify_substeps(r, 4)

    def test_forged_control_impulse_rejected(self):
        r = self.raw()
        r["target_net_impulse"] = [0, 0, 0]
        with self.assertRaises(ValueError):
            verify_substeps(r, 4)

    def test_erased_transient_contact_rejected(self):
        r = self.raw()
        r["contact_reporting_seen"] = False
        with self.assertRaises(ValueError):
            verify_substeps(r, 4)


if __name__ == "__main__":
    unittest.main()
