"""Recorded-action replay must distinguish its final command from a timeout."""

from types import SimpleNamespace
from unittest.mock import patch

import h5py
import numpy as np
import pytest

from scripts.datagen import replay


class Environment:
    def __init__(self, limit, failure_at=None):
        self.step_lim = limit
        self.failure_at = failure_at
        self.success = [True]
        self.task_success = [True]
        self.end_flag = [False]
        self.commands = []

    def get_obs(self):
        return {"state": {"motor": np.zeros(1)}}

    def take_action(self, action):
        self.commands.append(action["motor"].copy())
        if len(self.commands) >= self.step_lim or len(self.commands) == self.failure_at:
            self.success[0] = False
            self.end_flag[0] = True


class Episode:
    def __init__(self, env):
        pass

    def step(self):
        return True

    def summary(self):
        return {}


def run(tmp_path, env):
    path = tmp_path / "episode.hdf5"
    with h5py.File(path, "w") as file:
        file["state/motors"] = np.zeros((30, 1), dtype=np.float32)
        file["action/motors"] = np.zeros((30, 1), dtype=np.float32)
    quality = dict(plugin="fixture", state_keys=["motor"], frames=30, layout_id=0, accepted=True)
    plugin = SimpleNamespace(Episode=Episode, HOLD=30)
    with patch.object(replay.importlib, "import_module", return_value=plugin):
        return replay.replay_episode(env, path, quality)


@pytest.mark.parametrize("limit", [20, 30, 60])
def test_final_recorded_command_is_not_a_timeout(tmp_path, limit):
    env = Environment(limit)
    result = run(tmp_path, env)
    assert result["accepted"]
    assert result["replayed_frames"] == 30
    assert len(env.commands) == 30
    assert result["max_state_deviation"] == {"motor": 0.0}
    assert env.step_lim == max(limit, 31)


def test_earlier_native_failure_still_rejects_replay(tmp_path):
    env = Environment(30, failure_at=15)
    result = run(tmp_path, env)
    assert not result["accepted"]
    assert result["replayed_frames"] == 15
    assert len(env.commands) == 15
