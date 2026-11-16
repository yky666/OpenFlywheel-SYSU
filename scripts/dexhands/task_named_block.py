"""Independent dexterous task variants with the registered 6 cm / 2 cm thresholds."""

import json
from pathlib import Path

from task.RoboDojo.tasks.g1d_pick_named_block import g1d_pick_named_block


class DexhandNamedBlock(g1d_pick_named_block):
    def checks(self, env_idx):
        rm = self.reward_manager
        checks = [
            rm.is_block_lifted("target_block", self.size(env_idx, "target_block"), self.table_z(env_idx), height=0.06)
        ]
        return checks + [
            rm.is_block_near(label, self.start[env_idx][label], tol=0.02)
            for label in self.blocks(env_idx)
            if label != "target_block"
        ]

    def instructions(self, env_idx):
        path = Path(__file__).resolve().parents[2] / "real2sim/tasks" / self.task_name / "instructions.json"
        instructions = json.loads(path.read_text())
        return [
            sentence.replace("<target_block>", self.names(env_idx, "target_block", lang)[0])
            for lang in ("zh", "en")
            for sentence in instructions[lang]
        ]
