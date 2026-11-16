"""Compatibility entry point for the source folder expert."""

from scripts.g1d import scripted_demo as demo
from scripts.g1d.xense_gripper.source_expert import eval_one_episode as eval_one_episode


if __name__ == "__main__":
    demo.main(policy_module="scripts.g1d.xense_gripper.folder_expert")
