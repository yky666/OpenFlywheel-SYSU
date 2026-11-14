"""Read-only views of RoboRSR progress and videos published by r2s."""

from pathlib import Path
import json
import re
from urllib.parse import parse_qs, urlparse

PUBLIC_PATHS = {
    "/roborsr",
    "/api/roborsr/status",
    "/api/roborsr/grasp-v2",
    "/roborsr/media",
}
MODELS = {"g1d_wuji_hand2_2", "g1d_wuji_hand2_1", "g1d_sharpa_wave"}
SCENES = {"g1d", "g1d_counter", "g1d_shenzhen_lab", "g1d_lab", "g1d_school"}
TASKS = {
    "g1d_put_phone_into_the_box",
    "g1d_bimanual_unscrew",
    "g1d_pour_beans_cup_to_cup",
    "g1d_folder_return",
}
OUTPUT_ROOT = Path.home() / "BanzhiFlywheel-data/platform/state/output/roborsr_bench"

CANDIDATE_ROOT = OUTPUT_ROOT.with_name("roborsr_grasp_v2")


def send_media(handler, path, root=None):
    root = OUTPUT_ROOT if root is None else root
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        handler.send_json({"error": "该回合录像尚未发布"}, 404)
        return
    size = path.stat().st_size
    start, end = 0, size - 1
    requested = handler.headers.get("Range")
    if requested:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
        if not match or not any(match.groups()):
            handler.send_json({"error": "录像 Range 参数无效"}, 416)
            return
        first, last = match.groups()
        if first:
            start = int(first)
            end = min(int(last), size - 1) if last else size - 1
        else:
            start = max(0, size - int(last))
        if start > end or start >= size:
            handler.send_response(416)
            handler.send_header("Content-Range", f"bytes */{size}")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return
    length = end - start + 1
    handler.send_response(206 if requested else 200)
    handler.send_header("Content-Type", "video/mp4")
    handler.send_header("Content-Length", str(length))
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Cache-Control", "no-cache")
    if requested:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    handler.end_headers()
    with path.open("rb") as source:
        source.seek(start)
        remaining = length
        while remaining:
            chunk = source.read(min(remaining, 1024 * 1024))
            if not chunk:
                break
            handler.wfile.write(chunk)
            remaining -= len(chunk)


def route(handler):
    url = urlparse(handler.path)
    if handler.command != "GET" or url.path not in PUBLIC_PATHS:
        return False
    if url.path == "/roborsr":
        handler.send_page("roborsr.html")
        return True
    root = CANDIDATE_ROOT if url.path == "/api/roborsr/grasp-v2" else OUTPUT_ROOT
    target = root / "progress.json"
    if url.path == "/roborsr/media":
        query = parse_qs(url.query)
        attempt = query.get("attempt", ["baseline"])[0]
        if attempt not in {"baseline", "grasp-v2"}:
            handler.send_json({"error": "回放版本无效"}, 400)
            return True
        root = CANDIDATE_ROOT if attempt == "grasp-v2" else OUTPUT_ROOT
        case_id = query.get("case", [""])[0]
        camera = query.get("camera", [""])[0]
        parts = case_id.split("__")
        valid = (
            len(parts) == 3
            and parts[0] in MODELS
            and parts[1] in SCENES
            and parts[2] in TASKS
        )
        if not valid or camera not in {"cam_head", "cam_head_right"}:
            handler.send_json({"error": "回放参数无效"}, 400)
            return True
        if not re.fullmatch(r"[a-z0-9_]+", case_id):
            handler.send_json({"error": "回放编号无效"}, 400)
            return True
        target = root / "episodes" / case_id / (camera + ".mp4")
        send_media(handler, target, root=root)
        return True
    try:
        data = json.loads(target.read_text())
    except (OSError, ValueError):
        handler.send_json({"error": "运行进度尚未同步，请稍后刷新"}, 503)
        return True
    handler.send_json(data)
    return True
