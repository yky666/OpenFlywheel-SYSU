"""Read-only views of RoboRSR progress and videos published by r2s."""

from pathlib import Path
import hashlib
import json
import mimetypes
import re
from urllib.parse import parse_qs, urlparse, unquote

PUBLIC_PATHS = {
    "/roborsr",
    "/api/roborsr/status",
    "/api/roborsr/grasp-v2",
    "/api/roborsr/grasp-v3",
    "/api/roborsr/grasp-v4",
    "/api/roborsr/dex1",
    "/api/roborsr/aurora",
    "/roborsr/dex1",
    "/roborsr/media",
    "/roborsr/telemetry",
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
CANDIDATE_V3_ROOT = OUTPUT_ROOT.with_name("roborsr_grasp_v3")
CANDIDATE_V4_ROOT = OUTPUT_ROOT.with_name("roborsr_grasp_v4")
LEGACY_ROOT = OUTPUT_ROOT.with_name("roborsr_dex1")
LEGACY_UI_ROOT = Path(__file__).resolve().parent / "roborsr_dex1"
AURORA_ROOT = OUTPUT_ROOT.with_name("roborsr_aurora")


def qualified_history(case, root):
    """Select only a complete, published replay/export proof for this case."""
    case_id = case.get("id", "")
    if not re.fullmatch(r"g1d_wuji_hand2_2__[a-z0-9_]+__[a-z0-9_]+", case_id):
        return None
    if case.get("native_task_success") is True and case.get("standard_qa_passed") is True:
        return None
    if case_id.split("__")[-1] not in {"g1d_bimanual_unscrew", "g1d_pour_beans_cup_to_cup"}:
        return None
    for row in sorted(case.get("previous_attempts", []), key=lambda row: row.get("published_path") or "", reverse=True):
        path = row.get("published_path") or ""
        proof = row.get("standard_qa_proof") or {}
        stages = row.get("qa_stages") or {}
        if (
            row.get("canonical_case_id") != case_id
            or row.get("native_task_success") is not True
            or row.get("standard_qa_passed") is not True
            or type(row.get("frames")) is not int
            or row["frames"] <= 0
            or not all(stages.get(key) is True for key in (
                "independent_contact_geometry", "native_action_replay", "standard_dataset_export"
            ))
            or not re.fullmatch(r"[0-9a-f]{64}", proof.get("proof_sha256") or "")
            or not re.fullmatch(r"[0-9a-f]{64}", proof.get("source_hdf_sha256") or "")
            or not re.fullmatch(r"[0-9a-f]{64}", proof.get("source_result_sha256") or "")
            or not proof.get("replay_variant")
            or not proof.get("dataset_name")
            or not re.fullmatch(r"history/" + case_id + r"/[0-9]{8}T[0-9]{6}Z", path)
        ):
            continue
        if case_id.endswith("__g1d_pour_beans_cup_to_cup") and stages.get("particle_transfer") is not True:
            continue
        directory = (root / path).resolve()
        if not directory.is_relative_to(root.resolve()):
            continue
        media = [{"camera": name, "file": name + ".mp4"} for name in ("cam_head", "cam_head_right")]
        try:
            result_bytes = (directory / "result.json").read_bytes()
            result = json.loads(result_bytes)
            if (
                hashlib.sha256(result_bytes).hexdigest() != proof["source_result_sha256"]
                or result.get("native_task_success") is not True
                or result.get("task") != case_id.split("__")[-1]
                or result.get("embodiment") != case_id.split("__")[0]
                or result.get("frames") != row["frames"]
                or not all((directory / view["file"]).stat().st_size > 0 for view in media)
            ):
                continue
        except (OSError, ValueError):
            continue
        return row, media
    return None


def apply_qualified_cases(data, root):
    for case in data.get("cases", []):
        selected = qualified_history(case, root)
        if selected is None:
            continue
        row, media = selected
        case.update({key: row[key] for key in (
            "frames", "last_phase", "result_updated_at", "scene_version", "scene_sha256",
            "source_commit", "validation_scope", "action_dimension", "qa_stages", "standard_qa_proof",
        ) if key in row})
        case.update(
            qualified_history=row["published_path"].rsplit("/", 1)[-1],
            media=media, status="executed", error=None, blocker=None,
            native_task_success=True, standard_qa_passed=True, recording_integrity_passed=True,
            pending_qa=[],
        )


def is_public_path(path):
    return path in PUBLIC_PATHS or path.startswith("/roborsr/dex1/")


def legacy_route(handler, url):
    if url.path == "/roborsr/dex1":
        handler.send_response(302)
        handler.send_header("Location", "/roborsr/dex1/" + ("?" + url.query if url.query else ""))
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    relative = unquote(url.path.removeprefix("/roborsr/dex1/")) or "index.html"
    parts = relative.split("/")
    allowed = relative in {"index.html", "app.js", "style.css", "favicon.svg", "migration.json"}
    allowed |= len(parts) == 2 and (
        parts[0] == "data" and parts[1] in {"benchmark.json", "media.json", "campaign.json", "qa-results.json", "towel.json", "accelerated.json"}
        or parts[0] == "media" and bool(re.fullmatch(r"[a-zA-Z0-9_.-]+\.(mp4|jpg|png)", parts[1]))
    )
    if url.path == "/api/roborsr/grasp-v4":
        root = CANDIDATE_V4_ROOT
    root = LEGACY_ROOT
    if relative in {"index.html", "app.js"} and (LEGACY_UI_ROOT / relative).is_file():
        root = LEGACY_UI_ROOT
    target = root / relative
    if not allowed or not target.resolve().is_relative_to(root.resolve()):
        handler.send_json({"error": "历史回放文件路径无效"}, 400)
        return
    if not target.is_file():
        handler.send_json({"error": "历史回放文件尚未发布"}, 404)
        return
    if target.suffix == ".mp4":
        send_media(handler, target, root=LEGACY_ROOT)
        return
    content = target.read_bytes()
    handler.send_response(200)
    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    handler.send_header("Content-Type", content_type + ("; charset=utf-8" if target.suffix in {".html", ".js", ".css", ".json"} else ""))
    handler.send_header("Content-Length", str(len(content)))
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    handler.wfile.write(content)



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
    if handler.command != "GET" or not is_public_path(url.path):
        return False
    if url.path == "/roborsr/dex1" or url.path.startswith("/roborsr/dex1/"):
        legacy_route(handler, url)
        return True
    if url.path == "/roborsr":
        handler.send_page("roborsr.html")
        return True
    if url.path == "/roborsr/telemetry":
        query = parse_qs(url.query)
        case_id = query.get("case", [""])[0]
        attempt = query.get("v", [""])[0]
        parts = case_id.split("__")
        valid = (
            len(parts) == 3
            and parts[0] == "g1d_aurora_lite_ws"
            and parts[1] in SCENES
            and parts[2] in TASKS | {"g1d_fold_towel_twice"}
            and re.fullmatch(r"[a-z0-9_]+", case_id)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,180}", attempt)
        )
        if not valid:
            handler.send_json({"error": "遥测参数无效"}, 400)
            return True
        root = (AURORA_ROOT / "telemetry").resolve()
        target = (root / case_id / (attempt + ".json")).resolve()
        if not target.is_relative_to(root):
            handler.send_json({"error": "遥测路径无效"}, 400)
            return True
        try:
            data = json.loads(target.read_text())
        except (OSError, ValueError):
            handler.send_json({"error": "此回合的夹爪遥测待同步"}, 404)
            return True
        if data.get("case") != case_id or data.get("attempt") != attempt:
            handler.send_json({"error": "遥测回合不匹配"}, 409)
            return True
        handler.send_json(data)
        return True
    root = CANDIDATE_ROOT if url.path == "/api/roborsr/grasp-v2" else OUTPUT_ROOT
    if url.path == "/api/roborsr/grasp-v3":
        root = CANDIDATE_V3_ROOT
    if url.path == "/api/roborsr/grasp-v4":
        root = CANDIDATE_V4_ROOT
    if url.path == "/api/roborsr/aurora":
        root = AURORA_ROOT
    target = LEGACY_ROOT / "data/benchmark.json" if url.path == "/api/roborsr/dex1" else root / "progress.json"
    if url.path == "/roborsr/media":
        query = parse_qs(url.query)
        attempt = query.get("attempt", ["baseline"])[0]
        if attempt not in {"baseline", "grasp-v2", "grasp-v3", "grasp-v4", "aurora"}:
            handler.send_json({"error": "回放版本无效"}, 400)
            return True
        root = {"baseline": OUTPUT_ROOT, "grasp-v2": CANDIDATE_ROOT, "grasp-v3": CANDIDATE_V3_ROOT, "grasp-v4": CANDIDATE_V4_ROOT, "aurora": AURORA_ROOT}[attempt]
        case_id = query.get("case", [""])[0]
        camera = query.get("camera", [""])[0]
        parts = case_id.split("__")
        models = {"g1d_aurora_lite_ws"} if attempt == "aurora" else MODELS
        tasks = TASKS | {"g1d_fold_towel_twice"} if attempt == "aurora" else TASKS
        cameras = {"cam_head", "cam_head_right"}
        if attempt == "aurora":
            cameras.add("cam_third")
            cameras |= {f"tactile_{arm}_{pad}" for arm in ("left", "right") for pad in ("positive", "negative")}
        if attempt == "aurora" and camera == "tactile_multimodal":
            version = query.get("v", [""])[0]
            if not re.fullmatch(r"[a-z0-9_]+", case_id) or not re.fullmatch(r"[a-z0-9_]{1,180}", version):
                handler.send_json({"error": "触觉回合参数无效"}, 400)
                return True
            try:
                index = json.loads((root / "multimodal/index.json").read_text())
            except (OSError, ValueError):
                index = []
            entry = next((item for item in index if item.get("case") == case_id and item.get("attempt") == version and item.get("source_bound") is True), None)
            if entry is None:
                handler.send_json({"error": "本回合多模态触觉尚未发布"}, 404)
                return True
            send_media(handler, root / "multimodal" / case_id / version / "tactile_multimodal.mp4", root=root)
            return True
        valid = (
            len(parts) == 3
            and parts[0] in models
            and parts[1] in SCENES
            and parts[2] in tasks
        )
        if not valid or camera not in cameras:
            handler.send_json({"error": "回放参数无效"}, 400)
            return True
        if not re.fullmatch(r"[a-z0-9_]+", case_id):
            handler.send_json({"error": "回放编号无效"}, 400)
            return True
        history = query.get("history", [""])[0]
        if not history and attempt == "grasp-v4":
            try:
                progress = json.loads((root / "progress.json").read_text())
            except (OSError, ValueError):
                progress = {}
            case = next((row for row in progress.get("cases", []) if row.get("id") == case_id), {})
            selected = qualified_history(case, root)
            if selected is not None:
                history = selected[0]["published_path"].rsplit("/", 1)[-1]
        if history:
            if attempt not in {"grasp-v4", "aurora"} or not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", history):
                handler.send_json({"error": "历史回放编号无效"}, 400)
                return True
            target = root / "history" / case_id / history / (camera + ".mp4")
        else:
            target = root / "episodes" / case_id / (camera + ".mp4")
        send_media(handler, target, root=root)
        return True
    try:
        data = json.loads(target.read_text())
    except (OSError, ValueError):
        handler.send_json({"error": "运行进度尚未同步，请稍后刷新"}, 503)
        return True
    if url.path == "/api/roborsr/grasp-v4":
        apply_qualified_cases(data, root)
    if url.path == "/api/roborsr/aurora":
        try:
            data["tactile_multimodal"] = json.loads((root / "multimodal/index.json").read_text())
        except (OSError, ValueError):
            data["tactile_multimodal"] = []
    handler.send_json(data)
    return True
