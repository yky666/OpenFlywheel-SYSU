"""Independent radian hand commands; no Dex1 finger coupling or scalar aperture."""

import json
from pathlib import Path

import numpy as np

from env.robot_manager.robot_class.g1d import G1DLeft, G1DRight


class DexHandTargets:
    def validate_hand_position(self, target):
        if not hasattr(self, "_hand_limits"):
            contract = json.loads((Path(self.robot_file) / "model_contract.json").read_text())
            hand = contract["hands"][self.config_key]
            limits = hand.get("effective_active_limits", hand["limits"])
            self._hand_limits = np.array(
                [[limits[name][key] for key in ("lower", "upper")] for name in self.gripper_joints_name]
            )
        values = np.asarray(target, dtype=float)
        if (
            values.shape != (len(self.gripper_joints_name),)
            or not np.isfinite(values).all()
            or np.any(values < self._hand_limits[:, 0] - 1e-7)
            or np.any(values > self._hand_limits[:, 1] + 1e-7)
        ):
            raise ValueError("Hand commands require one finite radian target per active joint within its limits")


class DexHandLeft(DexHandTargets, G1DLeft):
    finger_coupling = None
    preserve_joint_order = True

    def __init__(self, cfg):
        self.asset_name = cfg["robot_name"]
        super().__init__(cfg)


class DexHandRight(DexHandTargets, G1DRight):
    finger_coupling = None
    preserve_joint_order = True

    def __init__(self, cfg):
        self.asset_name = cfg["robot_name"]
        super().__init__(cfg)
