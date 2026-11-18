"""CPU-only policy/recorder contract checks; fixtures are never trial evidence."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import h5py
import numpy as np
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench import beans_demo, postprocess


class PolicyContract(unittest.TestCase):
    def test_all_hand_profiles_generate_named_finite_actions(self):
        class Arm:
            def __init__(self, env, robot, reach):
                self.arm_key, self.grip_key = robot.arm_name, robot.gripper_name
                self.cols = list(range(7))
                self.key = SimpleNamespace(data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-3.0, 3.0]] * 7])))

            def q(self):
                return np.zeros(7)

            def grasp_point(self):
                return np.array([0.0, -0.3, 0.8])

            def pose(self):
                return self.grasp_point(), Rotation.identity()

            def ik(self, point, rotation):
                return np.zeros(7)

        for model in beans_demo.HANDS:
            if model not in ["g1d_wuji_hand2_2", "g1d_wuji_hand2_1", "g1d_sharpa_wave"]:
                continue
            robots = [
                SimpleNamespace(type="target", arm_name=side + "_arm", gripper_name=side + "_hand", asset_name=model)
                for side in ["left", "right"]
            ]
            env = SimpleNamespace(
                robot_manager=SimpleNamespace(robot_list=robots), scene_manager=SimpleNamespace(layout_manager=None)
            )
            shape = (np.array([0.1, -0.3, 0.8]), Rotation.identity(), np.array([0.072, 0.072, 0.095]), 0.75, 0.845)

            class MissingContacts:
                def __init__(self, expert, output):
                    pass

                def sample(self):
                    return {
                        label: dict(fingers=[], sensor_error=None, height=0.0, upright_deg=0.0, relative=[0, 0, 0])
                        for label in ["source_cup", "target_cup"]
                    }

            with patch.dict(beans_demo.os.environ, ROBORSR_EPISODE_DIR="/tmp/cpu-contract-fixture"):
                with (
                    patch.object(beans_demo, "HandArm", Arm),
                    patch.object(beans_demo.CupPour, "object", return_value=shape),
                    patch.object(beans_demo, "GraspTelemetry", MissingContacts),
                    patch.object(
                        beans_demo,
                        "PosePlanner",
                        return_value=SimpleNamespace(
                            choose_grasp=lambda centre, bottom, top, rotation, side: (
                                np.r_[centre[:2], bottom + 0.065],
                                rotation,
                                0.065,
                            ),
                            solve=lambda *args: np.zeros(7),
                            last_report={},
                        ),
                    ),
                ):
                    expert = beans_demo.CupPour(env)
                    env.take_action_cnt = [0]
                    count = 0
                    with self.assertRaises(beans_demo.GraspFailure):
                        for action in expert.actions():
                            self.assertNotIn("pour", expert.phase)
                            self.assertNotIn("lift", expert.phase)
                            self.assertEqual(set(action), {"left_arm", "left_hand", "right_arm", "right_hand"})
                            expected = 58 if model == "g1d_sharpa_wave" else 54
                            self.assertEqual(sum(np.asarray(x).size for x in action.values()), expected)
                            self.assertTrue(all(np.isfinite(x).all() for x in action.values()))
                            count += 1
                            env.take_action_cnt[0] += 1
                    self.assertLess(count, 700)

    def test_policy_records_and_renders_success_and_failure_at_30_hz(self):
        for hand_dim in [20, 22]:
            for success in [False, True, "operator_stop"]:
                with self.subTest(hand_dim=hand_dim, success=success), tempfile.TemporaryDirectory() as temporary:
                    output = Path(temporary) / "episode"
                    robots = [
                        SimpleNamespace(
                            type="target",
                            arm_name=side + "_arm",
                            gripper_name=side + "_hand",
                            arm_joints_name=[side + str(i) for i in range(7)],
                            gripper_joints_name=[side + str(i) for i in range(hand_dim)],
                        )
                        for side in ["left", "right"]
                    ]
                    clock = SimpleNamespace(current_time=0.0)
                    manager = SimpleNamespace(
                        robot_list=robots, process_name=lambda name: name, sim=SimpleNamespace(sim=clock)
                    )
                    state = {r.arm_name: np.zeros(7) for r in robots} | {
                        r.gripper_name: np.zeros(hand_dim) for r in robots
                    }
                    image = np.full((16, 16, 3), 127, dtype=np.uint8)
                    observation = {
                        "state": state,
                        "vision": {camera: {"color": image} for camera in ["cam_head", "cam_head_right"]},
                        "instruction": "Pour beans from the source cup into the target cup.",
                    }
                    env = SimpleNamespace(
                        robot_manager=manager,
                        task_name="g1d_pour_beans_cup_to_cup",
                        success=[True],
                        task_success=[success is True],
                        end_flag=[False],
                        dt=1 / 600,
                        get_obs=lambda: observation,
                    )

                    def take_action(action):
                        clock.current_time += 1 / 30

                    env.take_action = take_action

                    class Expert:
                        grasp_validated = True

                        def finish_check(self):
                            pass

                        def __init__(self, environment):
                            self.model = "g1d_sharpa_wave" if hand_dim == 22 else "g1d_wuji_hand2_2"
                            self.robots, self.manager, self.phase = robots, manager, "fixture"
                            self.objects = ["source_cup", "target_cup"]

                        def actions(self):
                            for index in range(4):
                                if success == "operator_stop" and index == 2:
                                    (output / "stop-request.json").write_text('{"reason":"fixture"}')
                                yield state

                        def object(self, label):
                            return (np.zeros(3),)

                    with patch.dict(
                        beans_demo.os.environ,
                        ROBORSR_EPISODE_DIR=str(output),
                        ROBORSR_CASE_JSON='{"fixture_only": true}',
                    ):
                        with patch.object(beans_demo, "CupPour", Expert):
                            beans_demo.eval_one_episode(TASK_ENV=env, model_client=None)
                    result = json.loads((output / "result.json").read_text())
                    self.assertEqual(result["frames"], 2 if success == "operator_stop" else 4)
                    self.assertEqual(result["native_task_success"], success is True)
                    if success == "operator_stop":
                        self.assertIn("operator_stop_requested", result["error"])
                    self.assertEqual(result["action_dimension"], 14 + 2 * hand_dim)
                    with h5py.File(output / "episode_000000.hdf5") as trajectory:
                        np.testing.assert_allclose(np.diff(trajectory["privileged/time_s"][:]), 1 / 30)
                    report = postprocess.process(output)
                    self.assertTrue(report["recording_integrity_passed"])
                    self.assertFalse(report["standard_qa_passed"])
                    self.assertEqual(len(report["media"]), 2)


if __name__ == "__main__":
    unittest.main()


def test_native_rack_policy_records_lift_in_metres_with_full_arm_hand_state(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import patch

    import h5py
    import numpy as np

    from scripts.dexhands.bench import beans_demo
    from scripts.dexhands.bench.postprocess import process

    robots = [
        SimpleNamespace(
            type="target",
            arm_name=side + "_arm",
            gripper_name=side + "_hand",
            arm_joints_name=[side + str(i) for i in range(7)],
            gripper_joints_name=[side + str(i) for i in range(20)],
        )
        for side in ["left", "right"]
    ]
    robots[0].body_dims = {"lift_joint_state": 1, "waist_joint_state": 2}
    clock = SimpleNamespace(current_time=0.0)
    manager = SimpleNamespace(robot_list=robots, process_name=lambda name: name, sim=SimpleNamespace(sim=clock))
    state = {r.arm_name: np.zeros(7) for r in robots} | {r.gripper_name: np.zeros(20) for r in robots}
    state["lift_joint_state"] = np.zeros(1)
    image = np.full((16, 16, 3), 127, dtype=np.uint8)
    observation = {
        "state": state,
        "instruction": "Put the folder in the middle slot.",
        "vision": {camera: {"color": image} for camera in ["cam_head", "cam_head_right"]},
    }
    env = SimpleNamespace(
        robot_manager=manager,
        task_name="g1d_folder_return_to_rack",
        success=[True],
        task_success=[False],
        end_flag=[False],
        dt=1 / 300,
        get_obs=lambda: observation,
    )

    def take_action(action):
        clock.current_time += 1 / 30
        state["lift_joint_state"] = action["lift_joint_state"].copy()

    env.take_action = take_action

    class Expert:
        grasp_validated = False

        def __init__(self, environment):
            self.model = "g1d_wuji_hand2_2"
            self.robots, self.manager, self.phase = robots, manager, "column_fixture"
            self.objects = ["folder"]

        def actions(self):
            for index in range(4):
                action = {key: value.copy() for key, value in state.items()}
                action["lift_joint_state"] = np.array([(index + 1) * 0.001])
                yield action

        def object(self, label):
            return (np.zeros(3),)

        def finish_check(self):
            raise RuntimeError("recording fixture only")

    output = tmp_path / "episode"
    case = dict(action_dimension=55, auxiliary_action_keys=["lift_joint_state"], env_cfg="rack_fixture")
    with patch.dict(beans_demo.os.environ, ROBORSR_EPISODE_DIR=str(output), ROBORSR_CASE_JSON=json.dumps(case)):
        with patch.object(beans_demo, "CupPour", Expert):
            beans_demo.eval_one_episode(env, None)
    result = json.loads((output / "result.json").read_text())
    assert result["action_dimension"] == 55
    assert not result["native_task_success"]
    assert result["action_units"]["lift_joint_state"] == "m"
    with h5py.File(output / "episode_000000.hdf5") as trajectory:
        np.testing.assert_allclose(trajectory["state/lift_joint_states"][:, 0], np.arange(4) * 0.001)
        np.testing.assert_allclose(trajectory["action/lift_joint_states"][:, 0], np.arange(1, 5) * 0.001)
        assert "LZ_mt_Joint" in trajectory["additional_info/lift_state_semantics"][()].decode()
        assert trajectory["additional_info/env_cfg"][()].decode() == "rack_fixture"
        assert "State and RGB precede" in trajectory["additional_info/action_semantics"][()].decode()
        names = json.loads(trajectory["additional_info/joint_names"][()].decode())
        assert names["lift_joint_state"] == ["lift_height"]
        assert len(names["right_hand"]) == 20

    report = process(output)
    assert report["recording_integrity_passed"]
    assert not report["standard_qa_passed"]
