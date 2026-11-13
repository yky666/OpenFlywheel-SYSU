"""Read-only RoboRSR progress and video routes over the existing signed proxy."""

from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlparse

PUBLIC_PATHS = {"/roborsr", "/api/roborsr/status", "/roborsr/media"}
MODELS = {"g1d_wuji_hand2_2", "g1d_wuji_hand2_1", "g1d_sharpa_wave"}
SCENES = {"g1d", "g1d_counter", "g1d_shenzhen_lab", "g1d_lab", "g1d_school"}
TASKS = {"g1d_put_phone_into_the_box", "g1d_bimanual_unscrew", "g1d_pour_beans_cup_to_cup", "g1d_folder_return"}


def route(handler):
    url = urlparse(handler.path)
    if handler.command != "GET" or url.path not in PUBLIC_PATHS:
        return False
    if url.path == "/roborsr":
        handler.send_page("roborsr.html")
        return True
    root = Path.home() / "BanzhiFlywheel-data/platform/state/output/roborsr_bench"
    target = root / "progress.json"
    if url.path == "/roborsr/media":
        query = parse_qs(url.query)
        case_id = query.get("case", [""])[0]
        camera = query.get("camera", [""])[0]
        parts = case_id.split("__")
        valid = len(parts) == 3 and parts[0] in MODELS and parts[1] in SCENES and parts[2] in TASKS
        if not valid or camera not in {"cam_head", "cam_head_right"}:
            handler.send_json({"error": "回放参数无效"}, 400)
            return True
        if not re.fullmatch(r"[a-z0-9_]+", case_id):
            handler.send_json({"error": "回放编号无效"}, 400)
            return True
        target = root / "episodes" / case_id / (camera + ".mp4")
    original_path, original_user = handler.path, handler.user
    try:
        handler.path = "/file?" + urlencode({"path": str(target)})
        handler.user = {"username": "gateway", "name": "网关", "system": True}
        handler.proxy("sim")
    finally:
        handler.path, handler.user = original_path, original_user
    return True
