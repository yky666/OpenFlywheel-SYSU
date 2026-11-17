"""Rigid dexhand jobs must fail rather than hang after PhysX kernel errors."""

import ast
import os
from pathlib import Path

import pytest

from src.eval_client.physx_warning_monitor import PhysXWarningMonitor


@pytest.mark.parametrize(
    "message",
    [
        b"[Error] [omni.physx.plugin] PhysX error: GPU convexCoreConvexNphase_Kernel fail to launch!!",
        b"[Error] [omni.physx.plugin] PhysX error: GPU prepareLostFoundPairs_Stage1 fail to launch kernel!!",
        b"PhysX has reported too many errors, simulation has been stopped.",
    ],
)
def test_native_failure_is_fatal(message):
    monitor = PhysXWarningMonitor()
    monitor._check_fatal(message)
    assert monitor.is_fatal()
    assert monitor.get_fatal_message() == message.decode()


def test_rigid_task_can_explicitly_enable_monitor(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root / "src/eval_client/main.py").read_text())
    function = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_physx_monitor_needed"
    )
    namespace = {"os": os}
    exec(compile(ast.Module(body=[function], type_ignores=[]), "main.py", "exec"), namespace)
    monkeypatch.setenv("ROBODOJO_FORCE_PHYSX_MONITOR", "1")
    assert namespace["_physx_monitor_needed"]("g1d_sharpa_pick_named_block")
