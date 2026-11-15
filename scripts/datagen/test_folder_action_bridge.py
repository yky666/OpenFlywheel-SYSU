"""Alignment and stable-pinch waits must advance real controls in the adapter."""

import json
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.g1d.folder_runtime.expert import adapted


def test_alignment_and_stability_sample_distinct_suspended_controls(tmp_path):
    module = adapted()
    controller = module.DesktopFolder.__new__(module.DesktopFolder)
    controller.frames = []
    controller.out = tmp_path
    controller.jaw_alignment = lambda: 0.0
    controller.arm = SimpleNamespace(pose=lambda: (np.zeros(3), Rotation.identity()))
    controller.t = SimpleNamespace(pose=lambda label: np.array([0, 0, 0, 1, 0, 0, 0]))

    def observed_hold(count, phase):
        for _ in range(count):
            yield {"phase": phase}
            controller.frames.append(
                dict(
                    metrics=dict(
                        folder=dict(held=True),
                        raw=dict(
                            folder_pose=[0, 0, 0, 1, 0, 0, 0], linear_velocity=[0, 0, 0], angular_velocity=[0, 0, 0]
                        ),
                    )
                )
            )

    controller.hold = observed_hold
    assert len(list(controller.align_before_close())) == 10
    alignment = json.loads((tmp_path / "pregrasp_alignment.json").read_text())
    assert [row["control_step"] for row in alignment] == list(range(1, 11))
    assert len(list(controller.wait_for_stable_pinch())) == 30
    stability = json.loads((tmp_path / "pinch_stability.json").read_text())
    assert [row["control_step"] for row in stability] == list(range(11, 41))
    assert [row["consecutive_controls"] for row in stability] == list(range(1, 31))
