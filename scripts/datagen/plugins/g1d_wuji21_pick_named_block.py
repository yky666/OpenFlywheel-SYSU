"""Wuji 2.1 named-block collection expert; native hand joint commands."""

from scripts.datagen.plugins._dexhand_named import ACCEPTANCE, HOLD, STEP_LIM, TAIL, Episode, audit

TASK = "g1d_wuji21_pick_named_block"
__all__ = ["ACCEPTANCE", "HOLD", "STEP_LIM", "TAIL", "TASK", "Episode", "audit"]

# Native dexterous models have head stereo and third-person cameras.
CAMERAS = ("cam_head", "cam_head_right", "cam_third")
FULL_HAND_JOINTS = True
