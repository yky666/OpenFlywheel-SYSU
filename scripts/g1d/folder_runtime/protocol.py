import json
from pathlib import Path


def load(task):
    if task not in ("g1d_folder_return", "g1d_folder_return_to_rack"):
        raise ValueError(task)
    return json.loads(
        Path(__file__).with_name("rack_task.json" if task == "g1d_folder_return_to_rack" else "task.json").read_text()
    )
