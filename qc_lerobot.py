"""Read ds_qc.py status, summaries and episode results through the data backend."""

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, unquote, urlparse

DATASET_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class QCDataError(RuntimeError):
    """An existing QC artifact cannot currently be read."""


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise QCDataError("Unreadable QC JSON") from error
    if not isinstance(value, dict):
        raise QCDataError("QC metadata must be an object")
    return value


def integer(value, minimum, maximum):
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError("参数必须是非负整数")
    result = int(value)
    if not minimum <= result <= maximum:
        raise ValueError("数值参数超出范围")
    return result


class DatasetQC:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def path(self, *parts):
        path = self.root.joinpath(*parts).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("质检路径超出数据目录")
        return path

    def status(self, dataset):
        if not DATASET_ID.fullmatch(dataset):
            raise ValueError("数据集 ID 格式不正确")
        path = self.path("_status", dataset + ".json")
        if not path.is_file():
            raise FileNotFoundError(dataset)
        value = read_json(path)
        if value.get("id") != dataset:
            raise FileNotFoundError(dataset)
        return value

    def datasets(self):
        items = []
        for path in sorted(self.path("_status").glob("*.json")):
            try:
                items.append(self.status(path.stem))
            except (ValueError, FileNotFoundError, QCDataError):
                continue
        return {"items": items}

    def detail(self, dataset):
        status = self.status(dataset)
        summary = self.path("_qc", dataset, "summary.json")
        return {**status, "summary": read_json(summary) if summary.is_file() else None}

    def database(self, dataset):
        self.status(dataset)
        path = self.path("_qc", dataset, "results.sqlite")
        if not path.is_file():
            raise FileNotFoundError(dataset)
        connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        return connection

    def episodes(self, dataset, query):
        if set(query) - {"page", "page_size", "status", "subset", "code"}:
            raise ValueError("未知的质检筛选参数")
        page = integer(query.get("page", "1"), 1, 2**31 - 1)
        size = integer(query.get("page_size", "50"), 1, 200)
        where, values = [], []
        if "status" in query:
            if query["status"] not in {"pass", "reject"}:
                raise ValueError("质检状态格式不正确")
            where.append("status = ?")
            values.append(query["status"])
        if "subset" in query:
            where.append("subset = ?")
            values.append(query["subset"])
        if "code" in query:
            where.append(
                "EXISTS (SELECT 1 FROM json_each(episodes.codes) AS code WHERE code.value = ?)"
            )
            values.append(integer(query["code"], 0, 2**63 - 1))
        clause = " WHERE " + " AND ".join(where) if where else ""
        with closing(self.database(dataset)) as database:
            database.execute("BEGIN")
            total = database.execute(
                "SELECT count(*) FROM episodes" + clause, values
            ).fetchone()[0]
            rows = database.execute(
                "SELECT subset, episode_index, status, codes, frames FROM episodes"
                + clause
                + " ORDER BY subset, episode_index LIMIT ? OFFSET ?",
                [*values, size, (page - 1) * size],
            ).fetchall()
        return {
            "total": total,
            "page": page,
            "page_size": size,
            "pages": (total + size - 1) // size,
            "items": [self.decode(row) for row in rows],
        }

    @staticmethod
    def decode(row):
        item = dict(row)
        item["episode"] = item.pop("episode_index")
        for name in ["codes", "task", "metrics"]:
            if name in item and item[name] is not None:
                try:
                    item[name] = json.loads(item[name])
                except (ValueError, TypeError) as error:
                    raise QCDataError("Unreadable QC episode JSON") from error
        return item

    def episode(self, dataset, episode, query):
        if set(query) - {"subset"}:
            raise ValueError("未知的质检筛选参数")
        number = integer(episode, 0, 2**63 - 1)
        with closing(self.database(dataset)) as database:
            row = database.execute(
                "SELECT subset, episode_index, status, codes, frames, task, metrics FROM episodes"
                " WHERE subset = ? AND episode_index = ?",
                (query.get("subset", ""), number),
            ).fetchone()
        if row is None:
            raise FileNotFoundError(episode)
        return self.decode(row)


class QCRoutes:
    qc = None
    dqc = None

    def qc_route(self):
        url = urlparse(self.path)
        path = unquote(url.path)
        if path != "/api/qc" and not path.startswith("/api/qc/"):
            return False
        try:
            query = parse_qs(url.query, keep_blank_values=True)
            if any(len(values) != 1 for values in query.values()):
                raise ValueError("筛选参数不能重复")
            query = {key: values[0] for key, values in query.items()}
            if path == "/api/qc/datasets" or path.startswith("/api/qc/datasets/"):
                if self.command not in {"GET", "HEAD"} or self.dqc is None:
                    raise FileNotFoundError(path)
                parts = path.removeprefix("/api/qc/datasets").strip("/").split("/")
                if parts == [""]:
                    self.send_json(self.dqc.datasets())
                elif len(parts) == 1:
                    self.send_json(self.dqc.detail(parts[0]))
                elif len(parts) == 2 and parts[1] == "episodes":
                    self.send_json(self.dqc.episodes(parts[0], query))
                elif len(parts) == 3 and parts[1] == "episodes":
                    self.send_json(self.dqc.episode(parts[0], parts[2], query))
                else:
                    raise FileNotFoundError(path)
            elif (
                self.qc is not None and self.command == "GET" and path == "/api/qc/runs"
            ):
                self.send_json(self.qc.runs())
            elif (
                self.qc is not None
                and self.command == "GET"
                and path == "/api/qc/export"
            ):
                data = self.qc.export(query)
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
            elif (
                self.qc is not None
                and self.command == "PUT"
                and (match := re.fullmatch(r"/api/qc/reviews/([0-9]+)/([0-9]+)", path))
            ):
                if not (self.user.get("admin") or self.user.get("ds_admin")):
                    self.send_json({"error": "需要数据平台管理员权限"}, 403)
                else:
                    body = self.body()
                    if body is None:
                        raise ValueError("请求格式不正确")
                    self.send_json(
                        self.qc.save_review(
                            int(match[1]), int(match[2]), body, self.user["name"]
                        )
                    )
            else:
                raise FileNotFoundError(path)
        except ValueError as error:
            self.send_json({"error": str(error)}, 400)
        except FileNotFoundError:
            self.send_json({"error": "未找到质检结果"}, 404)
        except (sqlite3.Error, OSError, QCDataError) as error:
            self.log_error("QC artifact read failed: %s", error)
            self.send_json({"error": "质检结果暂不可读"}, 503)
        return True
