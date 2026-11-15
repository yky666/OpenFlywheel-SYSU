"""Boundary regressions for the actual registered cup particle predicate."""

import unittest

import numpy as np

from scripts.datagen.cup_acceptance import particle_metrics
from scripts.g1d.cup_hold import finger_hold


class CupParticleTests(unittest.TestCase):
    def setUp(self):
        self.poses = {"source_cup": [0, 0, 0, 1, 0, 0, 0], "target_cup": [0.2, 0, 0, 1, 0, 0, 0]}
        bbox = [[x, y, z] for x in (-0.03, 0.03) for y in (-0.03, 0.03) for z in (-0.05, 0.05)]
        self.boxes = {label: bbox for label in self.poses}

    def particles(self, source, target, outside=0, scattered=False):
        points = [[0, 0, 0]] * source + [[0.2, 0, 0]] * target
        points += [[1 + (0.02 * i if scattered else 0), 0, 0] for i in range(outside)]
        return np.asarray(points)

    def test_exact_60_percent_departure_and_90_percent_capture(self):
        self.assertTrue(particle_metrics(self.particles(400, 540, 60), self.poses, self.boxes)["passed"])
        self.assertFalse(particle_metrics(self.particles(401, 599), self.poses, self.boxes)["passed"])
        self.assertFalse(particle_metrics(self.particles(400, 539, 61), self.poses, self.boxes)["passed"])

    def test_scattered_allowance_is_at_most_two_percent(self):
        accepted = particle_metrics(self.particles(392, 588, 20, True), self.poses, self.boxes)
        self.assertTrue(accepted["passed"])
        self.assertEqual(accepted["ignored"], 20)
        rejected = particle_metrics(self.particles(392, 587, 21, True), self.poses, self.boxes)
        self.assertFalse(rejected["passed"])
        self.assertEqual(rejected["ignored"], 21)

    def test_source_particles_are_not_also_counted_in_target(self):
        self.poses["target_cup"] = self.poses["source_cup"]
        result = particle_metrics(self.particles(1000, 0), self.poses, self.boxes)
        self.assertFalse(result["passed"])
        self.assertEqual(result["received"], 0)

    def test_finger_name_outside_native_robot_is_rejected(self):
        active = {i: {"actor0": "/cup", "actor1": f"/impostor/left_dex1_finger_link_{i}_tip"} for i in (1, 2)}
        robots = [f"/robot/left_dex1_finger_link_{i}_tip" for i in (1, 2)]
        self.assertFalse(finger_hold(active, "/cup", "left", robots))

    def test_native_finger_root_is_valid_but_index_ten_is_not(self):
        robots = [f"/robot/left_dex1_finger_link_{i}" for i in (1, 2, 10)]
        active = {i: {"actor0": "/cup", "actor1": robots[i]} for i in (0, 1)}
        self.assertTrue(finger_hold(active, "/cup", "left", robots))
        active[1]["actor1"] = robots[2]
        self.assertFalse(finger_hold(active, "/cup", "left", robots))


def test_registered_cup_reward_reads_contact_at_each_evaluation():
    import ast
    from pathlib import Path
    from types import SimpleNamespace

    path = Path(__file__).resolve().parents[2] / "task/RoboDojo/tasks/g1d_pour_beans_cup_to_cup.py"
    tree = ast.parse(path.read_text())
    method = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "run_reward")
    namespace = {}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), "exec"), namespace)

    class Hold:
        value = False
        samples = 0

        def update(self):
            self.samples += 1
            return self.value

    class Reward:
        func_parser = SimpleNamespace()

        def is_axis_up(self, **kwargs):
            return ("is_axis_up", kwargs)

        def trigger_check(self, conditions, checks, **kwargs):
            self.conditions = conditions

    hold, reward = Hold(), Reward()
    env = SimpleNamespace(cup_hold=hold, reward_manager=reward, pour_check=lambda: ("pour", {}))
    namespace["run_reward"](env)
    assert hold.samples == 0  # saved layout is applied after task reset
    assert reward.conditions[0][0] == "native_cup_hold"  # no upright short circuit
    assert not reward.func_parser.native_cup_hold({})
    hold.value = True
    assert reward.func_parser.native_cup_hold({})
    hold.value = False
    assert not reward.func_parser.native_cup_hold({})
    assert hold.samples == 3


def test_standard_cup_tail_keeps_callbacks_after_task_trigger_is_removed(monkeypatch):
    from types import SimpleNamespace

    from scripts.datagen.plugins import g1d_pour_beans_cup_to_cup as plugin

    pending = []
    counter = [0]

    class Hold:
        contacts = SimpleNamespace(active={})
        lm = SimpleNamespace(get_instance_pose=lambda *args, **kwargs: (np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0])))
        last_payload = None

        def update(self):
            self.last_payload = {"batches": list(pending), "callback_end_id": counter[0], "sensor_error": None}
            pending.clear()
            return True

    episode = plugin.Episode.__new__(plugin.Episode)
    episode.hold = Hold()
    episode.env = SimpleNamespace(
        take_action_cnt=[0],
        sim=SimpleNamespace(sim=SimpleNamespace(current_time=0.0)),
        bounded_cup_safety=SimpleNamespace(observe=pending.clear),
    )
    episode.identity = {"paths": {"source_cup": "/source", "target_cup": "/target"}}
    episode.last_action = np.zeros(16)
    episode.particles = lambda: np.zeros((1, 3))
    episode.table, episode.bboxes, episode.stable = 0.68, {}, 0
    episode.frames, episode.targets = [], []
    monkeypatch.setattr(plugin, "accepted_frame", lambda *args: (True, {}))
    # No task predicate samples these post-success controls.
    for control in (1, 2, 3):
        counter[0] = control
        pending.append({"callback_id": control, "control_step": control, "contacts": []})
        episode.env.take_action_cnt[0] = control
        episode.env.sim.sim.current_time = control / 30
        assert episode.step()
    assert [frame["events"]["batches"][0]["callback_id"] for frame in episode.frames] == [1, 2, 3]
    assert episode.stable == 3
