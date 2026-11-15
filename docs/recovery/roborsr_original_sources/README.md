# Source-preserved prop recovery

These two text snapshots were recovered read-only from the original sys01 RoboRSR benchmark tools directory. They are historical source evidence, not commands to execute against a production platform.

Private rebuild used the original folder design JSON and current RoboDojo USD utilities. The wrapper in the isolated run removed only runtime_bootstrap and SimulationApp imports, supplied a no-op application close, and executed the original mesh/material/collision construction on CPU with bundled USD libraries. It executed only the original marker-writing AST block, without the old installer's layout or profile mutations.

A4 geometry SHA256 matches a10f49b96f0bab6c4372f7b8668ed775e2d371987a3359eedf514e0539a61541 exactly. The newly packaged USDZ hash differs from the old frozen package. A separate synthetic_a4_hard_source_recovered_v1 profile binds the new hash; synthetic_a4_hard_v2 is unchanged and correctly rejects different USD bytes. No historical success is transferred.

The folder-home object.usd SHA256 matches cc661817c93ec719af2326b83675b6b6cf4a33691019ff7e019f16e88563ac20 exactly. Both props were linked only in the private recovery Assets overlay. Native settle, contact, grasp and task QA remain pending; shared assets are unchanged. See recovery_20261114.json and the private run's regenerate_original_folder_cpu.py, folder_regeneration_check.json and build receipt.
