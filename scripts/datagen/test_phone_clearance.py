"""Phone clearance retries are planning-only and never hide an executed failure."""

import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


def method():
    path = Path(__file__).with_name("original_phone_expert.py")
    tree = ast.parse(path.read_text())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "clearance_move")
    namespace = {"np": np}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    return namespace["clearance_move"]


def test_clearance_rejects_unreachable_hover_before_native_dispatch():
    calls, reports = [], []
    env = SimpleNamespace(take_action_cnt=[0])

    def move(point, *args, **kwargs):
        calls.append(point[2])
        if point[2] > 0.11:
            raise ValueError("unreachable endpoint")
        yield "native-action"

    fake = SimpleNamespace(env=env, move=move, report=lambda **kw: reports.append(kw))
    actions = method()(fake, np.zeros(3), None, 10, "approach", (0.12, 0.10))
    assert next(actions) == "native-action"
    env.take_action_cnt[0] += 1
    assert list(actions) == []
    assert calls == [0.12, 0.10]
    assert reports[-1]["clearance_proposals"][-1]["admitted"]


def test_clearance_never_retries_after_a_dispatched_native_action():
    calls = []
    env = SimpleNamespace(take_action_cnt=[0])

    def move(point, *args, **kwargs):
        calls.append(point[2])
        yield "native-action"
        raise ValueError("measured endpoint failed")

    fake = SimpleNamespace(env=env, move=move, report=lambda **kw: None)
    actions = method()(fake, np.zeros(3), None, 10, "approach", (0.12, 0.10))
    assert next(actions) == "native-action"
    env.take_action_cnt[0] += 1
    with pytest.raises(ValueError, match="measured endpoint"):
        next(actions)
    assert calls == [0.12]
