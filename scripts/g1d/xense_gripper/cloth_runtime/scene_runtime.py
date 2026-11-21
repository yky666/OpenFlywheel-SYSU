import json
import os
from pathlib import Path


def profile():
    path = os.environ.get("TWOFOLD_SCENE_PROFILE")
    return json.loads(Path(path).read_text()) if path else {"body_lift_m": 0.07}


def body_lift():
    return profile()["body_lift_m"]


def body_pitch():
    return profile().get("waist_pitch_rad", 0.3)
