"""Collection adapter for the native, joint-driven dexterous named-block expert."""

import numpy as np

from scripts.dexhands import named_block_contract as contract
from scripts.dexhands.pick_named_demo import NamedRobot, actions, snapshot
from scripts.g1d import scripted_demo as demo

ACCEPTANCE = "dexhand_named_block_v1"
HOLD = 30
STEP_LIM = 900
TAIL = 60


class Episode:
    def __init__(self, env):
        self.env = env
        self.robot = NamedRobot(env)
        self.labels = sorted(env.blocks(0))
        start, sizes = snapshot(self.robot, self.labels)
        self.meta = dict(labels=self.labels, sizes=sizes, start=start, table_z=float(env.table_z(0)), fps=30)
        self.reject = None
        self.last = False
        self.history = []

    def actions(self):
        limiter = demo.Limiter(self.env)
        for action in actions(self.env, self.robot):
            yield self.robot.hand_joints(limiter(action))

    def step(self):
        objects, _ = snapshot(self.robot, self.labels)
        self.history.append([objects[label] for label in self.labels])
        self.last = contract.metrics(objects, self.meta["sizes"], self.meta["start"], self.meta["table_z"])["passed"]
        return self.last

    def privileged(self):
        return {"object_poses": np.asarray(self.history, dtype=np.float64)}

    def summary(self):
        return dict(self.meta, final=bool(self.last))


def audit(privileged, quality):
    poses = np.asarray(privileged["object_poses"])
    labels = quality["labels"]
    frames = int(quality["frames"])
    if poses.shape != (frames, len(labels), 7):
        raise AssertionError(f"Wrong dexterous object trace shape: {poses.shape}")
    trace = [
        dict(frame=i, time_s=(i + 1) / 30, objects={label: pose.tolist() for label, pose in zip(labels, row)})
        for i, row in enumerate(poses)
    ]
    report = dict(
        fps=30,
        accepted=True,
        runtime_ok=bool(quality.get("task_success", True)),
        table_z=quality["table_z"],
        sizes=quality["sizes"],
        start=quality["start"],
        trace=trace,
    )
    try:
        return contract.audit(report)
    except ValueError as error:
        raise AssertionError(str(error)) from error
