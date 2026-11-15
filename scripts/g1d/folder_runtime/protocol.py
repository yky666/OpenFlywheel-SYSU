import json
from pathlib import Path


def load(task):
    if task != "g1d_folder_return":
        raise ValueError(task)
    return json.loads(Path(__file__).with_name("task.json").read_text())
