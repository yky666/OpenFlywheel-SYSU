"""The datasets product: dataset admins' edits over the inventory, the inventory itself and the live scan progress.

Stdlib only. server.py answers these routes when it runs alone; behind gateway.py, data_service.py answers them on the
machine with the OSS mount, so the inventory and the scan are read where they are made.
    GET  /api/datasets/inventory     dataset_inventory.json (DATASET_INVENTORY.md)
    GET  /api/datasets/status        the inventory's date and size, and per dataset the scan's summary.json
                                     (scripts/datasets/ds_report.py) with how many ds_scan.py readers run now
    GET  /api/items?kind=dataset     the edits; PUT / DELETE &id= by dataset admins
"""

import json
from pathlib import Path
import re
import threading
import time
from urllib.parse import parse_qs, urlparse

# a dataset doc holds a dataset admin's edits over the page's catalog (or a whole entry they added, custom: true)
DATASET_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
DATASET_TEXT = {"name": 80, "org": 80, "url": 300, "desc": 1000, "note": 1000}  # field -> max length
DATASET_NUMBERS = ("episodes", "hours", "gb")
FACET_KEY, FACET_VALUE = re.compile(r"[a-z_]{1,20}"), re.compile(r"[a-z0-9_]{1,32}")
SUMMARY_KEYS = ("name", "episodes", "frames", "hours", "units_done", "units_planned", "errors", "failed_units")
STATUS_SECONDS = 60  # the summaries sit on OSS: read them at most once a minute
_status = {}  # stats dir -> (time read, status)
_status_lock = threading.Lock()


def dataset_error(fields):
    """Why a dataset edit is malformed, or "". Only the catalog's display fields; unknown keys are refused."""
    extra = set(fields) - {*DATASET_TEXT, *DATASET_NUMBERS, "f", "custom"}
    if extra:
        return f"数据集没有字段 {'、'.join(sorted(extra))}"
    for key, limit in DATASET_TEXT.items():
        if key in fields and not (isinstance(fields[key], str) and len(fields[key]) <= limit):
            return f"{key} 要是不超过 {limit} 字的文本"
    if fields.get("url") and not re.fullmatch(r"https?://\S+", fields["url"]):
        return "来源链接要以 http:// 或 https:// 开头"
    if fields.get("custom") and not str(fields.get("name", "")).strip():
        return "新增数据集要填名称"
    for key in DATASET_NUMBERS:
        value = fields.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int | float) or value < 0):
            return f"{key} 要是非负数，未知留空"
    facets = fields.get("f", {})
    if not isinstance(facets, dict) or not all(
        FACET_KEY.fullmatch(str(k))
        and isinstance(v, list)
        and len(v) <= 20
        and all(isinstance(x, str) and FACET_VALUE.fullmatch(x) for x in v)
        for k, v in facets.items()
    ):
        return "分类要是 {分类: [选项, …]}"
    return ""


def scanners():
    """How many ds_scan.py processes run on this machine."""
    n = 0
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = cmdline.read_bytes().split(b"\0")
        except OSError:
            continue
        n += any(a.endswith(b"ds_scan.py") for a in args[:3])
    return n


def scan_status(stats_dir):
    """Per dataset what the last ds_report.py summed up, oldest first, and the scanners running now."""
    rows = []
    for path in sorted(Path(stats_dir).glob("*/summary.json")):
        try:
            s = json.loads(path.read_text(encoding="utf-8"))
            updated = path.stat().st_mtime
        except (OSError, ValueError):
            continue
        rows.append({**{k: s.get(k) for k in SUMMARY_KEYS}, "complete": bool(s.get("complete")), "updated": updated})
    return {"datasets": rows, "scanners": scanners()}


def inventory_status(path):
    try:
        inv = json.loads(Path(path).read_text(encoding="utf-8"))
        return {"date": inv.get("date"), "records": inv.get("recordCount"), "groups": len(inv.get("groups", []))}
    except (OSError, ValueError, TypeError):
        return None


class DatasetRoutes:
    """Routes of the datasets product for a core.Replies handler with `store` and `user`."""

    inventory = None  # Path of dataset_inventory.json
    stats_dir = None  # where ds_scan.py writes <dataset>/summary.json; None where no scan runs

    def dataset_route(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        method = self.command
        if (method, url.path) == ("GET", "/api/datasets/inventory"):
            if self.inventory and Path(self.inventory).is_file():
                self.send_json(json.loads(Path(self.inventory).read_text(encoding="utf-8")))
            else:
                self.send_json({"error": "还没有数据盘点文件"}, 404)
        elif (method, url.path) == ("GET", "/api/datasets/status"):
            self.send_json(self.dataset_status())
        elif url.path == "/api/items" and query.get("kind") == "dataset":
            self.dataset_items(method, query.get("id"))
        else:
            return False
        return True

    def dataset_status(self):
        status = {"inventory": self.inventory and inventory_status(self.inventory), "scan": None, "at": time.time()}
        if self.stats_dir and Path(self.stats_dir).is_dir():
            key = str(self.stats_dir)
            with _status_lock:
                read_at, scan = _status.get(key, (0, None))
                if time.time() - read_at > STATUS_SECONDS:
                    scan = scan_status(self.stats_dir)
                    _status[key] = (time.time(), scan)
            status["scan"] = scan
        return status

    def dataset_items(self, method, id_):
        if method == "GET" and not id_:
            return self.send_json(self.store.list("dataset"))
        if method not in ("PUT", "DELETE") or not id_:
            return self.send_error(400)
        if not self.user["ds_admin"]:
            return self.send_json({"error": "只有数据平台管理员可以修改数据集"}, 403)
        if not DATASET_ID.fullmatch(id_):
            return self.send_error(400)
        if method == "DELETE":
            self.store.delete("dataset", id_)  # a catalog entry falls back to the inventory; an added one is gone
            return self.send_json({"ok": True})
        fields = self.body()  # the whole edit each time: a field left out goes back to the inventory value
        if fields is None:
            return self.send_error(400)
        if error := dataset_error(fields):
            return self.send_json({"error": error}, 400)
        by, creator = self.user["name"], self.user["username"]
        self.send_json(self.store.update("dataset", id_, fields, by=by, replace=True, creator=creator))
