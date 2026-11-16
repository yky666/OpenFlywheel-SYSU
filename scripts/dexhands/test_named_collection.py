"""The collection adapter must preserve the independently audited task gates."""

from copy import deepcopy

import numpy as np
import pytest

from scripts.datagen.plugins._dexhand_named import audit


@pytest.mark.parametrize("fault", [None, "short", "distractor", "runtime"])
def test_collection_recomputes_native_hold(fault):
    start = {"target_block": [0, 0, 0.02, 1, 0, 0, 0], "other_0": [0.2, 0, 0.02, 1, 0, 0, 0]}
    labels = list(start)
    frame = deepcopy(start)
    frame["target_block"][2] = 0.09
    poses = np.array([[frame[label] for label in labels] for _ in range(30)])
    quality = dict(frames=30, labels=labels, table_z=0, sizes={"target_block": [0.04] * 3}, start=start)
    if fault == "short":
        poses = poses[:-1]
        quality["frames"] -= 1
    elif fault == "distractor":
        poses[-1, 1, 0] += 0.021
    elif fault == "runtime":
        quality["task_success"] = False
    if fault:
        with pytest.raises(AssertionError):
            audit({"object_poses": poses}, quality)
    else:
        assert audit({"object_poses": poses}, quality)["accepted"]
