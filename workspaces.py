"""Private development files, bounded sandbox jobs, and administrator-reviewed submissions."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import shutil
import subprocess
import threading
import time
from urllib.parse import parse_qs, quote, urlencode, urlparse
import uuid

import core

KINDS = {"scene", "object", "task", "collection", "embodiment", "prototype", "model", "evaluation", "benchmark", "simdataset", "library", "dataset"}
FILE_LIMIT = 512 * 1024
DISK_LIMIT = 1024 * 1024 * 1024
ENTRY_LIMIT = 2048
ACTIVE = {"queued", "running"}


class WorkspaceError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Workspaces:
    def __init__(self, base, accounts, backend_call):
        self.base = Path(base).resolve()
        self.accounts = accounts
        self.backend_call = backend_call
        self.root = self.base / "member-workspaces"
        self.jobs_root = self.base / "member-jobs"
        self.uploads_root = self.base / "member-submissions"
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.jobs_root.mkdir(mode=0o700, exist_ok=True)
        self.uploads_root.mkdir(mode=0o700, exist_ok=True)
        self.db = sqlite3.connect(self.base / "platform/state/workspaces.sqlite3", check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,doc TEXT,PRIMARY KEY(kind,id))")
        self.db.commit()
        (self.base / "platform/state/workspaces.sqlite3").chmod(0o600)
        self.lock = threading.RLock()
        self.reserved_upload_bytes = 0
        self.inflight_uploads = {}
        for job in self.records("job"):
            if job["status"] in ACTIVE:
                self.stop_unit(job["id"])
                self.change("job", job["id"], status="interrupted", finished=time.time())
        for proposal in self.records("proposal"):
            if proposal["status"] == "applying":
                self.change("proposal", proposal["id"], status="apply_unknown" if proposal["kind"] in {"upload", "operation"} else "apply_failed", reason="服务重启，请核对应用结果")

    def records(self, kind):
        with self.lock:
            rows = self.db.execute("SELECT doc FROM records WHERE kind=?", (kind,)).fetchall()
        return sorted((json.loads(row[0]) for row in rows), key=lambda row: row["created"], reverse=True)

    def get(self, kind, identifier):
        with self.lock:
            row = self.db.execute("SELECT doc FROM records WHERE kind=? AND id=?", (kind, identifier)).fetchone()
        if not row:
            raise WorkspaceError("记录不存在", 404)
        return json.loads(row[0])

    def save(self, kind, document):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO records VALUES(?,?,?)", (kind, document["id"], json.dumps(document)))

    def change(self, kind, identifier, **fields):
        with self.lock:
            document = self.get(kind, identifier)
            document.update(fields)
            self.save(kind, document)
            return document

    def workspace(self, user, target=None):
        username = target or user["username"]
        if username != user["username"] and not user.get("admin"):
            raise WorkspaceError("只能访问自己的工作区", 403)
        if username in {".", ".."} or not core.USERNAME.fullmatch(username):
            raise WorkspaceError("用户名格式不正确")
        if not any(account["username"] == username for account in self.accounts.users()):
            raise WorkspaceError("账号不存在", 404)
        root = self.root / username
        root.mkdir(mode=0o700, exist_ok=True)
        if root.is_symlink():
            raise WorkspaceError("工作区目录不可为符号链接", 403)
        return username, root

    @staticmethod
    def parts(path):
        value = str(path or "")
        path = PurePosixPath(value)
        if path.is_absolute() or "\x00" in value or "\\" in value or ".." in path.parts:
            raise WorkspaceError("路径必须位于自己的工作区")
        return path.parts

    @contextmanager
    def directory(self, root, parts=()):
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in parts:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd
        finally:
            os.close(fd)

    def listing(self, root, path):
        with self.directory(root, self.parts(path)) as fd:
            with os.scandir(fd) as entries:
                result = []
                for entry in entries:
                    if len(result) >= ENTRY_LIMIT:
                        raise WorkspaceError("目录条目数量超过限制")
                    if entry.is_symlink():
                        continue
                    result.append({"name": entry.name, "directory": entry.is_dir(follow_symlinks=False), "bytes": entry.stat(follow_symlinks=False).st_size})
        return sorted(result, key=lambda item: (not item["directory"], item["name"]))

    def read(self, root, path):
        parts = self.parts(path)
        if not parts:
            raise WorkspaceError("请选择文件")
        with self.directory(root, parts[:-1]) as directory:
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                import stat
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise WorkspaceError("只支持普通文件")
                content = stream.read(FILE_LIMIT + 1)
        if len(content) > FILE_LIMIT:
            raise WorkspaceError("文本文件上限为 512 KiB")
        return content

    def write(self, root, path, content):
        parts = self.parts(path)
        if not parts or not isinstance(content, str):
            raise WorkspaceError("请填写文件路径和文本")
        encoded = content.encode()
        if len(encoded) > FILE_LIMIT:
            raise WorkspaceError("文本文件上限为 512 KiB")
        self.check_quota(root)
        with self.directory(root, parts[:-1]) as directory:
            temporary = ".upload-" + uuid.uuid4().hex
            try:
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(encoded)
                os.replace(temporary, parts[-1], src_dir_fd=directory, dst_dir_fd=directory)
            finally:
                try:
                    os.unlink(temporary, dir_fd=directory)
                except FileNotFoundError:
                    pass

    def check_quota(self, root):
        size = count = 0
        pending = [os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
        try:
            while pending:
                fd = pending.pop()
                try:
                    with os.scandir(fd) as entries:
                        for entry in entries:
                            count += 1
                            size += entry.stat(follow_symlinks=False).st_size
                            if count > ENTRY_LIMIT or size > DISK_LIMIT:
                                raise WorkspaceError("工作区超过 1 GiB 或 2048 条目的限制")
                            if entry.is_dir(follow_symlinks=False):
                                pending.append(os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd))
                finally:
                    os.close(fd)
        finally:
            for fd in pending:
                os.close(fd)
        return size

    @staticmethod
    def unit(identifier):
        if not re.fullmatch(r"[0-9a-f]{32}", identifier):
            raise WorkspaceError("作业编号格式不正确")
        return "banzhi-member-" + identifier

    def stop_unit(self, identifier):
        subprocess.run(["systemctl", "--user", "stop", self.unit(identifier)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)

    def create_job(self, user, script, arguments, gpu):
        username, root = self.workspace(user)
        source = self.read(root, script)
        if not str(script).endswith(".py") or not isinstance(arguments, list) or len(arguments) > 32 or any(not isinstance(arg, str) or len(arg) > 1024 for arg in arguments):
            raise WorkspaceError("请选择 Python 文件，参数使用字符串数组")
        if gpu is not None and (type(gpu) is not int or gpu not in range(4)):
            raise WorkspaceError("GPU 编号应为 0–3")
        self.check_quota(root)
        with self.lock:
            active = [job for job in self.records("job") if job["status"] in ACTIVE]
            if len(active) >= 2 or any(job["owner"] == username for job in active):
                raise WorkspaceError("当前最多两个作业，每个成员同时一个", 409)
            identifier = uuid.uuid4().hex
            folder = self.jobs_root / identifier
            folder.mkdir(mode=0o700)
            (folder / "script.py").write_bytes(source)
            job = dict(id=identifier, owner=username, script=script, arguments=arguments, gpu=gpu,
                       source_sha256=hashlib.sha256(source).hexdigest(), created=time.time(),
                       status="pending_gpu_review" if gpu is not None and not user.get("admin") else "queued")
            self.save("job", job)
            if job["status"] == "queued":
                threading.Thread(target=self.run_job, args=(identifier,), daemon=True).start()
            return job

    def run_job(self, identifier):
        job = self.get("job", identifier)
        workspace = self.root / job["owner"]
        folder = self.jobs_root / identifier
        logfile = folder / "run.log"
        sandbox = self.base / "tools/bubblewrap/bin/bwrap"
        try:
            gpu_identity = ""
            account = next((item for item in self.accounts.users() if item["username"] == job["owner"]), None)
            if not account or not account["approved"] or account.get("guest"):
                raise WorkspaceError("账号已停用、删除或改为访客")
            if shutil.disk_usage(self.base).free < 20 * 1024**3:
                raise WorkspaceError("数据盘可用空间少于 20 GiB，暂缓启动作业")
            if not sandbox.is_file():
                raise WorkspaceError("隔离执行工具尚未就绪")
            if job["gpu"] is not None:
                query = subprocess.check_output(["nvidia-smi", "-i", str(job["gpu"]), "--query-compute-apps=pid", "--format=csv,noheader"], text=True, timeout=10).strip()
                if query:
                    raise WorkspaceError("所选 GPU 已有计算进程，请选择空闲 GPU")
                used = int(subprocess.check_output(["nvidia-smi", "-i", str(job["gpu"]), "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True, timeout=10).strip())
                if used > 512:
                    raise WorkspaceError("所选 GPU 已有显存占用，请由管理员核对后选择空闲 GPU")
                gpu_identity = subprocess.check_output(["nvidia-smi", "-i", str(job["gpu"]), "--query-gpu=uuid", "--format=csv,noheader"], text=True, timeout=10).strip()
            command = [str(sandbox), "--unshare-all", "--unshare-user", "--disable-userns", "--assert-userns-disabled", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
                       "--setenv", "PATH", str(self.base / "envs/RoboDojo/bin") + ":/usr/bin:/bin",
                       "--setenv", "HOME", "/workspace", "--setenv", "USER", job["owner"],
                       "--setenv", "TMPDIR", "/tmp", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
                       "--setenv", "OPENBLAS_NUM_THREADS", "2", "--setenv", "OMP_NUM_THREADS", "2", "--setenv", "MKL_NUM_THREADS", "2",
                       "--setenv", "CUDA_VISIBLE_DEVICES", gpu_identity,
                       "--ro-bind", "/usr", "/usr", "--ro-bind", "/bin", "/bin", "--ro-bind", "/lib", "/lib",
                       "--ro-bind-try", "/lib64", "/lib64", "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache",
                       "--ro-bind", str(self.base / "python"), str(self.base / "python"),
                       "--ro-bind", str(self.base / "envs/RoboDojo"), str(self.base / "envs/RoboDojo"),
                       "--ro-bind", str((self.base / "platform/current").resolve()), "/project",
                       "--ro-bind", str(self.base / "shared-assets"), str(self.base / "shared-assets"),
                       "--ro-bind", str(folder / "script.py"), "/job.py", "--proc", "/proc", "--dev", "/dev",
                       "--size", "67108864", "--tmpfs", "/tmp", "--bind", str(workspace), "/workspace", "--chdir", "/workspace"]
            if job["gpu"] is not None:
                for device in ["nvidiactl", "nvidia-uvm", "nvidia-uvm-tools", "nvidia" + str(job["gpu"])]:
                    if Path("/dev", device).exists():
                        command += ["--dev-bind", "/dev/" + device, "/dev/" + device]
            command += [str(self.base / "envs/RoboDojo/bin/python"), "/job.py", *job["arguments"]]
            execution = ["systemd-run", "--user", "--wait", "--pipe", "--collect", "--unit=" + self.unit(identifier),
                         "-p", "MemoryMax=4G", "-p", "CPUQuota=200%", "-p", "TasksMax=32", "-p", "RuntimeMaxSec=600",
                         "-p", "LimitFSIZE=67108864", "--", *command]
            with self.lock:
                if self.get("job", identifier)["status"] != "queued":
                    return
                self.change("job", identifier, status="running", started=time.time())
            reason = None
            with logfile.open("wb") as output:
                process = subprocess.Popen(execution, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
                while process.poll() is None:
                    account = next((account for account in self.accounts.users() if account["username"] == job["owner"]), None)
                    try:
                        self.check_quota(workspace)
                    except (WorkspaceError, OSError):
                        reason = "工作区配额超限"
                    if not account or not account["approved"] or account.get("guest"):
                        reason = "账号已停用、删除或改为访客"
                    if logfile.stat().st_size > 2 * 1024 * 1024:
                        reason = "作业日志超过 2 MiB"
                    if self.get("job", identifier)["status"] == "cancelled":
                        reason = "作业已取消"
                    if reason:
                        self.stop_unit(identifier)
                    time.sleep(0.5)
            self.change("job", identifier, status="cancelled" if reason else "done" if process.returncode == 0 else "failed",
                        returncode=process.returncode, reason=reason, finished=time.time())
        except Exception as error:
            self.change("job", identifier, status="failed", reason=str(error)[:500], finished=time.time())

    def target_record(self, kind, identifier, user):
        status, raw = self.backend_call("GET", "/api/items?" + urlencode({"kind": kind}), user, None)
        if status != 200:
            raise WorkspaceError("读取正式登记失败", 502)
        return next((record for record in json.loads(raw) if record["id"] == identifier), None)

    def submit(self, user, kind, identifier, patch, operation="PUT"):
        if operation not in {"PUT", "DELETE"} or (user.get("guest") and not (kind == "dataset" and user.get("ds_admin"))):
            raise WorkspaceError("当前账号不能提交此操作", 403)
        if kind not in KINDS or not isinstance(identifier, str) or not identifier or len(identifier) > 256 or not isinstance(patch, dict):
            raise WorkspaceError("请选择登记类型、编号和 JSON 字段")
        patch = {key: value for key, value in patch.items() if key not in {"id", "auto", "_creator", "_by", "_at"}}
        if len(json.dumps(patch).encode()) > 128 * 1024:
            raise WorkspaceError("提交超过 128 KiB")
        if sum(item["owner"] == user["username"] and item["status"] == "pending" for item in self.records("proposal")) >= 20:
            raise WorkspaceError("每个成员最多 20 个待审核提交", 409)
        old = self.target_record(kind, identifier, user)
        document = dict(id=uuid.uuid4().hex, owner=user["username"], created=time.time(), status="pending",
                        kind=kind, target=identifier, operation=operation, patch=patch, baseline={"exists": old is not None, "at": (old or {}).get("_at")})
        self.save("proposal", document)
        return document

    def submit_upload(self, user, target, content_type, stream, length, operation_fields=None, operation_method="POST"):
        parsed = urlparse(target)
        operation = operation_fields is not None
        protected = {"/api/login", "/api/logout", "/api/register", "/api/password", "/api/users", "/api/keys", "/api/audit"}
        if operation:
            allowed = parsed.path.startswith("/api/") and not parsed.path.startswith("/api/_") and parsed.path not in protected
        else:
            allowed = parsed.path in {"/api/photo", "/api/mesh", "/api/task-video"} and operation_method == "POST"
        guest_blocked = user.get("guest") and not (parsed.path.startswith("/api/datasets/") and user.get("ds_admin"))
        if guest_blocked or not allowed or parsed.netloc or parsed.fragment or operation_method not in {"POST", "DELETE"}:
            raise WorkspaceError("当前账号不能提交此上传", 403)
        if length <= 0 or length > 2 * 1024**3:
            raise WorkspaceError("上传大小须在 1 字节到 2 GiB 之间", 413)
        if len(content_type) > 200 or any(character in content_type for character in "\r\n"):
            raise WorkspaceError("Content-Type 格式不正确")
        with self.lock:
            if shutil.disk_usage(self.base).free < 20 * 1024**3 + length + self.reserved_upload_bytes:
                raise WorkspaceError("数据盘剩余空间不足以接收上传", 507)
            count = sum(item["owner"] == user["username"] and item["status"] == "pending" for item in self.records("proposal"))
            if count + self.inflight_uploads.get(user["username"], 0) >= 20:
                raise WorkspaceError("每个成员最多 20 个待审核提交", 409)
            self.inflight_uploads[user["username"]] = self.inflight_uploads.get(user["username"], 0) + 1
            self.reserved_upload_bytes += length
        identifier = uuid.uuid4().hex
        filename = parse_qs(parsed.query).get("name", ["upload"])[0]
        destination = self.uploads_root / identifier
        remaining = length
        digest = hashlib.sha256()
        try:
            with destination.open("xb") as output:
                while remaining:
                    chunk = stream.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise WorkspaceError("上传未完整接收")
                    output.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            destination.chmod(0o400)
            metadata = dict(filename=filename, bytes=length, sha256=digest.hexdigest(), content_type=content_type)
            if operation:
                metadata["fields"] = operation_fields
            proposal = dict(id=identifier, owner=user["username"], kind="operation" if operation else "upload", operation=operation_method, target=target,
                            patch=metadata, status="pending", created=time.time())
            self.save("proposal", proposal)
            return proposal
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
        finally:
            with self.lock:
                self.inflight_uploads[user["username"]] -= 1
                self.reserved_upload_bytes -= length

    def review_upload(self, user, identifier, approved, note, resolution):
        with self.lock:
            proposal = self.get("proposal", identifier)
            if proposal["status"] == "apply_unknown":
                if resolution == "applied":
                    return self.change("proposal", identifier, status="approved", reviewer=user["username"], note=note, reviewed=time.time(), resolution="manually_verified_applied")
                if resolution == "not_applied":
                    return self.change("proposal", identifier, status="pending", reviewer=user["username"], note=note, resolution="manually_verified_not_applied")
                raise WorkspaceError("上次上传结果待核实，请管理员核对后确认结果", 409)
            if proposal["status"] != "pending":
                raise WorkspaceError("该上传已完成审核或正在应用", 409)
            if not approved:
                return self.change("proposal", identifier, status="rejected", reviewer=user["username"], note=note, reviewed=time.time())
            self.change("proposal", identifier, status="applying", applying_at=time.time())
        try:
            payload = self.uploads_root / identifier
            digest = hashlib.sha256()
            with payload.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    digest.update(chunk)
                if source.tell() != proposal["patch"]["bytes"] or digest.hexdigest() != proposal["patch"]["sha256"]:
                    raise WorkspaceError("待审核上传的校验未通过")
                source.seek(0)
                method = proposal.get("operation", "POST")
                status, raw = self.backend_call(method, proposal["target"], user, source if method == "POST" else None, proposal["patch"]["content_type"])
            if status not in {200, 201}:
                raise WorkspaceError("上传应用失败，请核对后台结果：" + raw.decode(errors="replace")[:250], status)
            return self.change("proposal", identifier, status="approved", reviewer=user["username"], note=note, reviewed=time.time())
        except Exception as error:
            self.change("proposal", identifier, status="apply_unknown", reason=str(error)[:500])
            raise

    def preview_upload(self, handler, user, identifier):
        proposal = self.get("proposal", identifier)
        if proposal["kind"] != "upload" or (not user.get("admin") and proposal["owner"] != user["username"]):
            raise WorkspaceError("只能查看自己的提交文件", 403)
        path = self.uploads_root / identifier
        size = path.stat().st_size
        with path.open("rb") as source:
            header = source.read(32)
            content_type = None
            if header.startswith(b"\x89PNG\r\n\x1a\n"):
                content_type = "image/png"
            elif header.startswith(b"\xff\xd8\xff"):
                content_type = "image/jpeg"
            elif header.startswith((b"GIF87a", b"GIF89a")):
                content_type = "image/gif"
            elif header.startswith(b"RIFF") and header[8:12] == b"WEBP":
                content_type = "image/webp"
            if header[4:8] == b"ftyp":
                content_type = "video/mp4"
            first, last, status = 0, size - 1, 200
            requested = handler.headers.get("Range", "")
            if requested:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", requested)
                if not match:
                    raise WorkspaceError("Range 格式不支持", 416)
                first = int(match[1])
                last = min(int(match[2]) if match[2] else last, last)
                if first > last:
                    raise WorkspaceError("Range 超出文件范围", 416)
                status = 206
            handler.send_response(status)
            handler.send_header("Content-Type", content_type or "application/octet-stream")
            handler.send_header("Content-Length", str(last - first + 1))
            handler.send_header("Accept-Ranges", "bytes")
            if status == 206:
                handler.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            filename = quote(proposal["patch"]["filename"], safe="")
            handler.send_header("Content-Disposition", ("inline" if content_type else "attachment") + "; filename*=UTF-8''" + filename)
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
            handler.send_header("Cache-Control", "private, no-store")
            handler.end_headers()
            source.seek(first)
            remaining = last - first + 1
            try:
                while remaining:
                    chunk = source.read(min(remaining, 65536))
                    if not chunk:
                        break
                    handler.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                handler.close_connection = True

    def review(self, user, identifier, approved, note, resolution=None):
        if not user.get("admin") or user.get("via") == "key":
            raise WorkspaceError("需要管理员在网页审核", 403)
        if self.get("proposal", identifier)["kind"] in {"upload", "operation"}:
            return self.review_upload(user, identifier, approved, note, resolution)
        with self.lock:
            proposal = self.get("proposal", identifier)
            if proposal["status"] not in {"pending", "applying", "apply_failed"}:
                raise WorkspaceError("该提交已完成审核", 409)
            if not approved:
                if proposal["status"] == "applying":
                    raise WorkspaceError("提交正在应用，请稍后核对", 409)
                return self.change("proposal", identifier, status="rejected", reviewer=user["username"], note=note, reviewed=time.time())
            if proposal["status"] == "applying" and time.time() - proposal.get("applying_at", 0) < 125:
                raise WorkspaceError("提交正在应用", 409)
            self.change("proposal", identifier, status="applying", applying_at=time.time())
        try:
            current = self.target_record(proposal["kind"], proposal["target"], user)
            already_deleted = proposal.get("operation") == "DELETE" and current is None
            if not already_deleted and (current or {}).get("review_submission_id") != identifier:
                baseline = {"exists": current is not None, "at": (current or {}).get("_at")}
                if baseline != proposal["baseline"]:
                    raise WorkspaceError("正式登记已变化，请核对后重新提交", 409)
                operation = proposal.get("operation", "PUT")
                patch = {**proposal["patch"], "review_submission_id": identifier}
                patch.setdefault("submitter", proposal["owner"])
                target = "/api/items?" + urlencode({"kind": proposal["kind"], "id": proposal["target"]})
                status, raw = self.backend_call(operation, target, user, json.dumps(patch).encode() if operation == "PUT" else None)
                if status != 200:
                    raise WorkspaceError("正式平台拒绝应用提交：" + raw.decode(errors="replace")[:300], status)
            return self.change("proposal", identifier, status="approved", reviewer=user["username"], note=note, reviewed=time.time())
        except Exception as error:
            self.change("proposal", identifier, status="apply_failed", reason=str(error)[:500])
            raise

    def route(self, handler):
        url = urlparse(handler.path)
        if not url.path.startswith("/api/workspaces/"):
            return False
        try:
            query = {key: value[0] for key, value in parse_qs(url.query).items()}
            user = handler.user
            username, root = self.workspace(user, query.get("username"))
            method, route = handler.command, url.path.removeprefix("/api/workspaces/")
            if method != "GET" and user.get("guest"):
                raise WorkspaceError("访客工作区只读", 403)
            if int(handler.headers.get("Content-Length", 0)) > 1024 * 1024:
                raise WorkspaceError("请求超过 1 MiB", 413)
            data = handler.body() if method in {"POST", "PUT"} else {}
            if data is None:
                raise WorkspaceError("请求需要 JSON 对象")
            if route == "state" and method == "GET":
                jobs = [job for job in self.records("job") if user.get("admin") or job["owner"] == username]
                proposals = [proposal for proposal in self.records("proposal") if user.get("admin") or proposal["owner"] == username]
                result = dict(username=username, files=self.listing(root, query.get("path", "")), jobs=jobs[:100], proposals=proposals[:100])
            elif route == "upload-preview" and method == "GET":
                self.preview_upload(handler, user, query.get("id"))
                return True
            elif route == "file" and method == "GET":
                result = {"content": self.read(root, query.get("path", "")).decode()}
            elif route == "file" and method == "PUT":
                self.write(root, data.get("path"), data.get("content"))
                handler.request_json = {"path": data.get("path"), "bytes": len(data["content"].encode()), "sha256": hashlib.sha256(data["content"].encode()).hexdigest()}
                result = {"ok": True}
            elif route == "directory" and method == "POST":
                parts = self.parts(data.get("path"))
                if not parts:
                    raise WorkspaceError("请填写子目录名称")
                self.check_quota(root)
                with self.directory(root, parts[:-1]) as fd:
                    os.mkdir(parts[-1], mode=0o700, dir_fd=fd)
                result = {"ok": True}
            elif route == "file" and method == "DELETE":
                parts = self.parts(query.get("path"))
                if not parts:
                    raise WorkspaceError("请选择文件")
                with self.directory(root, parts[:-1]) as fd:
                    os.unlink(parts[-1], dir_fd=fd)
                result = {"ok": True}
            elif route == "jobs" and method == "POST":
                if username != user["username"]:
                    raise WorkspaceError("请从自己的工作区启动作业", 403)
                result = self.create_job(user, data.get("script"), data.get("arguments", []), data.get("gpu"))
            elif route == "job-log" and method == "GET":
                job = self.get("job", query.get("id"))
                if job["owner"] != user["username"] and not user.get("admin"):
                    raise WorkspaceError("只能查看自己的作业", 403)
                path = self.jobs_root / self.unit(job["id"]).removeprefix("banzhi-member-") / "run.log"
                result = {"log": path.read_bytes()[-65536:].decode(errors="replace") if path.exists() else job.get("reason", "")}
            elif route == "job-action" and method == "POST":
                job = self.get("job", data.get("id"))
                if job["owner"] != user["username"] and not user.get("admin"):
                    raise WorkspaceError("只能操作自己的作业", 403)
                if data.get("action") == "approve" and job["status"] == "pending_gpu_review":
                    if not user.get("admin") or user.get("via") == "key":
                        raise WorkspaceError("GPU 作业需要管理员网页批准", 403)
                    with self.lock:
                        active = [item for item in self.records("job") if item["status"] in ACTIVE]
                        if len(active) >= 2 or any(item["owner"] == job["owner"] for item in active):
                            raise WorkspaceError("作业并发额度已满", 409)
                        result = self.change("job", job["id"], status="queued", reviewer=user["username"])
                    threading.Thread(target=self.run_job, args=(job["id"],), daemon=True).start()
                elif data.get("action") == "cancel" and job["status"] in ACTIVE | {"pending_gpu_review"}:
                    result = self.change("job", job["id"], status="cancelled", finished=time.time())
                else:
                    raise WorkspaceError("作业当前状态不支持此操作", 409)
            elif route == "submissions" and method == "POST":
                result = self.submit(user, data.get("kind"), data.get("id"), data.get("patch"))
            elif route == "review" and method == "POST":
                if type(data.get("approved")) is not bool:
                    raise WorkspaceError("请选择通过或驳回")
                result = self.review(user, data.get("id"), data["approved"], str(data.get("note", ""))[:500], data.get("resolution"))
            else:
                raise WorkspaceError("工作区接口不存在", 404)
            handler.send_json(result)
        except WorkspaceError as error:
            handler.send_json({"error": str(error)}, error.status)
        except (OSError, UnicodeError, ValueError) as error:
            handler.send_json({"error": "工作区操作失败：" + str(error)[:250]}, 400)
        return True
