"""API keys, and the split platform: gateway.py in front of server.py (simulation) and data_service.py (datasets).

Usage:
    python3 -m pytest src/real2sim_platform/test_split.py
"""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
import threading

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "BanzhiFlywheelWeb")]
import core
import data_service
import gateway
import server


def serve(handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class Client:
    def __init__(self, port):
        self.port, self.headers = port, {}

    def __call__(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        if isinstance(body, dict):
            body = json.dumps(body)
        conn.request(method, path, body, {**self.headers, **(headers or {})})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        try:
            return resp.status, json.loads(data)
        except ValueError:
            return resp.status, data

    def login(self, username, password):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", "/api/login", json.dumps({"username": username, "password": password}))
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 200
        self.headers = {"Cookie": resp.getheader("Set-Cookie").split(";")[0]}
        return self

    def key(self, scope, name="脚本"):
        status, made = self("POST", "/api/keys", {"name": name, "scope": scope, "days": 30})
        assert status == 200 and made["token"].startswith(made["key"]["prefix"])
        return made["token"]


def bearer(token):
    c = Client(None)
    c.headers = {"Authorization": f"Bearer {token}"}
    return c


def accounts(store):
    store.add_user("root", "password1", "管理员", admin=True)
    store.add_user("ann", "password1", "安")
    store.add_user("bob", "password1", "鲍")
    store.add_user("visitor", "password1", "访客", guest=True)


def test_identity_and_keys(tmp_path):
    secret, user = b"s" * 32, {"username": "ann", "name": "安", "sim_admin": False}
    headers = core.sign_identity(secret, "PUT", "/api/items?kind=task&id=x", user, now=1000)
    assert core.verify_identity(secret, headers, "PUT", "/api/items?kind=task&id=x", now=1100) == user
    assert core.verify_identity(secret, headers, "PUT", "/api/items?kind=task&id=y", now=1100) is None  # other path
    assert core.verify_identity(secret, headers, "GET", "/api/items?kind=task&id=x", now=1100) is None
    assert core.verify_identity(b"t" * 32, headers, "PUT", "/api/items?kind=task&id=x", now=1100) is None
    assert core.verify_identity(secret, headers, "PUT", "/api/items?kind=task&id=x", now=2000) is None  # stale
    assert core.verify_identity(secret, {}, "GET", "/", now=1000) is None

    store = core.Store(tmp_path / "db.sqlite3")
    accounts(store)
    token, key = store.create_key("ann", "采集脚本", "read", days=1)
    user = store.key_user(token)
    assert user["username"] == "ann" and user["via"] == "key" and user["scope"] == "read"
    assert store.key_user(token[:-1] + ("A" if token[-1] != "A" else "B")) is None  # wrong secret
    assert store.key_user("r2s_000000000000_" + "x" * 43) is None
    assert [k["id"] for k in store.keys("ann")] == [key["id"]] and "hash" not in store.keys()[0]
    assert store.edit_user("ann", sim_admin=True) and store.key_user(token)["sim_admin"]  # rights follow the account
    assert not store.revoke_key(key["id"], "bob") and store.revoke_key(key["id"], "ann")
    assert store.key_user(token) is None
    token, _ = store.create_key("bob", "x", "write")
    store.remove_user("bob")
    assert store.key_user(token) is None and store.keys() == []

    doc = store.update("episode", "e1", {"qa": "pass", "_creator": "forged"}, by="安", creator="ann")
    assert doc["_creator"] == "ann"
    assert store.update("episode", "e1", {"qa": "reject"}, by="鲍", creator="bob")["_creator"] == "ann"
    assert store.update("dataset", "d", {"name": "x"}, by="安", replace=True, creator="ann")["_creator"] == "ann"
    assert store.update("dataset", "d", {"name": "y"}, by="鲍", replace=True, creator="bob")["_creator"] == "ann"
    store.sync("task", {"g1": {}})
    assert "_creator" not in store.update("task", "g1", {"target": 5}, by="安", creator="ann")  # scanned, not made

    ann_key = {"username": "ann", "via": "key", "sim_admin": False, "ds_admin": False}
    assert core.may_change(ann_key, "episode", {"_creator": "ann"})
    assert core.may_change(ann_key, "evaluation", {"assignee": "ann"})
    assert not core.may_change(ann_key, "episode", {"_creator": "bob"})
    assert core.may_change({**ann_key, "sim_admin": True}, "episode", {"_creator": "bob"})
    assert not core.may_change({**ann_key, "sim_admin": True}, "dataset", {"_creator": "bob"})
    assert core.may_change({**ann_key, "via": "session"}, "episode", {"_creator": "bob"})  # the page's rules stand
    assert core.may_change(ann_key, "episode", None)  # a new record


def test_keys_on_the_platform_alone(tmp_path):
    store = server.Store(tmp_path / "db.sqlite3")
    accounts(store)

    class Alone(server.Handler):
        pass

    Alone.store, Alone.scan_args, Alone.roots, Alone.failures = store, (tmp_path, [tmp_path]), [tmp_path], {}
    Alone.inventory = tmp_path / "inventory.json"
    Alone.inventory.write_text(json.dumps({"schemaVersion": 1, "date": "2026-11-01", "recordCount": 0, "groups": []}))
    httpd = serve(Alone)
    try:
        ann, bob = (
            Client(httpd.server_port).login("ann", "password1"),
            Client(httpd.server_port).login("bob", "password1"),
        )
        root = Client(httpd.server_port).login("root", "password1")
        read, write = ann.key("read"), ann.key("write")
        assert ann("GET", "/api/keys")[1][0]["name"] == "脚本" and len(ann("GET", "/api/keys")[1]) == 2
        assert ann("POST", "/api/keys", {"name": "x", "scope": "admin"})[0] == 400
        assert ann("POST", "/api/keys", {"name": "", "scope": "read"})[0] == 400
        assert ann("POST", "/api/keys", {"name": "x", "scope": "read", "days": 999})[0] == 400

        reader, writer = bearer(read), bearer(write)
        reader.port = writer.port = httpd.server_port
        assert reader("GET", "/api/me")[1]["via"] == "key"
        assert reader("GET", "/api/items?kind=episode")[0] == 200
        assert reader("GET", "/api/datasets/inventory")[1]["date"] == "2026-11-01"
        assert reader("PUT", "/api/items?kind=episode&id=e1", {"qa": "pass"}) == (403, {"error": "这个 API key 只读"})
        status, doc = writer("PUT", "/api/items?kind=episode&id=e1", {"qa": "pass"})
        assert status == 200 and doc["_creator"] == "ann" and doc["_by"] == "安"
        assert writer("PUT", "/api/items?kind=episode&id=e1", {"qa": "reject"})[0] == 200  # its own record
        assert writer("DELETE", "/api/items?kind=episode&id=e1")[0] == 403  # no key deletes
        for path in ("/api/keys", "/api/users", "/api/password"):
            assert writer("POST", path, {})[0] == 403  # nor manages accounts and keys
        assert bob("PUT", "/api/items?kind=episode&id=e2", {"qa": "pass"})[0] == 200
        assert writer("PUT", "/api/items?kind=episode&id=e2", {"qa": "reject"})[0] == 403  # bob's
        assert ann("PUT", "/api/items?kind=episode&id=e2", {"qa": "reject"})[0] == 200  # the page: as before
        objects_dir, server.OBJECTS_DIR = server.OBJECTS_DIR, tmp_path / "objects"
        try:
            assert writer("POST", "/api/photo?id=Rigid/cup/00000&name=a.jpg", b"jpg")[0] == 200  # a new object
        finally:
            server.OBJECTS_DIR = objects_dir
        root_writer = bearer(root.key("write"))
        root_writer.port = httpd.server_port
        assert root_writer("PUT", "/api/items?kind=episode&id=e2", {"qa": "pass"})[0] == 200  # product admin
        visitor = Client(httpd.server_port).login("visitor", "password1")
        guest_writer = bearer(visitor.key("write"))
        guest_writer.port = httpd.server_port
        assert guest_writer("PUT", "/api/items?kind=episode&id=e3", {"qa": "pass"})[0] == 403  # still a guest

        ann_key = ann("GET", "/api/keys")[1][0]["id"]
        assert bob("DELETE", f"/api/keys?id={ann_key}")[0] == 404  # not bob's
        assert len(root("GET", "/api/keys?all=1")[1]) == 4
        assert ann("DELETE", f"/api/keys?id={ann_key}")[0] == 200
        assert reader("GET", "/api/me")[0] == 401
    finally:
        httpd.shutdown()


def test_gateway_in_front_of_both_backends(tmp_path):
    sim_secret, data_secret = b"a" * 32, b"b" * 32
    sim_store = server.Store(tmp_path / "sim.sqlite3")
    sim_store.add_user("ann", "password1", "旧名")  # the old platform's accounts stay untouched behind the gateway
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")

    class Sim(server.Handler):
        pass

    Sim.store, Sim.scan_args, Sim.roots, Sim.gateway_secret = sim_store, (tmp_path, [tmp_path]), [tmp_path], sim_secret
    Sim.info = {"root": str(tmp_path)}
    stats = tmp_path / "_stats"
    (stats / "lingbot").mkdir(parents=True)
    summary = {"name": "lingbot", "episodes": 5, "units_done": 2, "units_planned": 3, "complete": False}
    (stats / "lingbot" / "summary.json").write_text(json.dumps(summary))
    (stats / "dataset_inventory.json").write_text(json.dumps({"schemaVersion": 1, "date": "2026-11-01", "groups": []}))
    (stats / "_patrol").mkdir()
    patrol = {
        "at": "2026-11-04T10:30:00+08:00",
        "datasets": [
            {"name": "lingbot", "path": "/mnt/data/datasets/lingbot", "state": "scanning"},
            {"name": "", "path": "/mnt/data/datasets/foo", "state": "unregistered", "note": "没有登记文件"},
            {"name": "x", "state": "bogus"},
            "not a dict",
        ],
        "alerts": ["RoboFAC 仍有 3 个失败单元", 7],
        "gaps": [
            {"name": "BiPlay", "missing": "both", "reason": "unsupported", "note": "RLDS tfrecord"},
            {"name": "X", "missing": "frames", "reason": "unsupported"},
            {"name": "Y", "missing": "hours", "reason": "guess"},
        ],
    }
    (stats / "_patrol" / "latest.json").write_text(json.dumps(patrol))

    class Data(data_service.Handler):
        pass

    Data.store, Data.secret = core.Store(tmp_path / "data.sqlite3"), data_secret
    Data.inventory, Data.stats_dir = stats / "dataset_inventory.json", stats
    sim, data = serve(Sim), serve(Data)

    gw_store = core.Store(tmp_path / "gateway.sqlite3")
    accounts(gw_store)
    gw_store.edit_user("bob", ds_admin=True)

    class Gw(gateway.Gateway):
        pass

    Gw.store, Gw.failures = gw_store, {}
    Gw.backends = {
        "sim": ("127.0.0.1", sim.server_port, sim_secret),
        "data": ("127.0.0.1", data.server_port, data_secret),
    }
    gw = serve(Gw)
    port = gw.server_port
    try:
        assert Client(sim.server_port)("GET", "/api/info")[0] == 401  # backends answer only the gateway
        assert Client(data.server_port)("GET", "/api/datasets/status")[0] == 401
        forged = core.sign_identity(b"x" * 32, "GET", "/api/info", {"username": "root", "admin": True})
        assert Client(sim.server_port)("GET", "/api/info", headers=forged)[0] == 401
        assert Client(port)("GET", "/")[0] == 200 and Client(port)("GET", "/api/info")[0] == 401

        ann, bob = Client(port).login("ann", "password1"), Client(port).login("bob", "password1")
        assert ann("GET", "/api/me")[1]["name"] == "安"
        info = {"root": str(tmp_path), "asset_release": None, "scene_libraries": server.scene_libraries()}
        assert ann("GET", "/api/info")[1] == info  # the sim backend's
        assert ann("GET", "/api/backends")[1]["sim"]["ok"] and ann("GET", "/api/backends")[1]["data"]["ok"]
        status, doc = ann("PUT", "/api/items?kind=episode&id=e1", {"qa": "pass", "_by": "forged"})
        assert status == 200 and doc["_by"] == "安" and doc["_creator"] == "ann"  # stamped from the signed identity
        ds_status = ann("GET", "/api/datasets/status")[1]
        assert ds_status["inventory"]["date"] == "2026-11-01" and ds_status["inventory"]["updated"] > 0
        assert ds_status["scan"] is None and ds_status["patrol"] is None  # local paths: dataset admins only
        ds_status = bob("GET", "/api/datasets/status")[1]
        assert [r["name"] for r in ds_status["scan"]["datasets"]] == ["lingbot"]  # _patrol has no summary.json
        assert ds_status["scan"]["datasets"][0]["units_planned"] == 3
        patrol = ds_status["patrol"]
        assert patrol["at"] == "2026-11-04T10:30:00+08:00" and patrol["updated"] > 0
        assert patrol["counts"]["scanning"] == 1 and patrol["counts"]["unregistered"] == 1
        assert sum(patrol["counts"].values()) == 2  # unknown states and malformed entries are skipped
        assert patrol["attention"] == [
            {"name": "", "path": "/mnt/data/datasets/foo", "state": "unregistered", "note": "没有登记文件"}
        ]
        assert patrol["alerts"] == ["RoboFAC 仍有 3 个失败单元"]
        gap = {"name": "BiPlay", "missing": "both", "reason": "unsupported", "note": "RLDS tfrecord"}
        assert patrol["gaps"] == [gap]  # unknown missing / reason values are skipped
        assert ann("GET", "/api/datasets/inventory")[1]["date"] == "2026-11-01"
        assert ann("PUT", "/api/items?kind=dataset&id=droid", {"name": "DROID"})[0] == 403  # not a dataset admin
        status, edit = bob("PUT", "/api/items?kind=dataset&id=droid", {"name": "DROID v2"})
        assert status == 200 and edit["_by"] == "鲍"
        assert Data.store.get("dataset", "droid") and not sim_store.get("dataset", "droid")  # kept on the data side

        assert ann("GET", "/api/qc/runs")[0] == 404  # no quality results mounted on this data backend

        class Quality:  # stands in for qc.QualityStore, whose inputs are the H20 pipeline's SQLite files
            saved = []

            def runs(self):
                return {"items": [{"id": "r1"}], "default_run": "r1"}

            def save_review(self, task, episode, body, reviewer):
                self.saved.append((task, episode, body["status"], reviewer))
                return {"status": body["status"], "reviewer": reviewer}

            def export(self, query):
                return b"task_id,episode_id\n1,2\n"

        Data.qc = Quality()
        assert ann("GET", "/api/qc/runs")[1]["default_run"] == "r1"
        review = {"run_id": "r1", "status": "rejected", "note": "跳变", "reviewer": "forged"}
        assert ann("PUT", "/api/qc/reviews/1/2", review)[0] == 403  # only data platform admins review
        assert bob("PUT", "/api/qc/reviews/1/2", review) == (200, {"status": "rejected", "reviewer": "鲍"})
        assert Quality.saved == [(1, 2, "rejected", "鲍")]  # signed by the account, not the body
        assert ann("GET", "/api/qc/export?run=r1") == (200, b"task_id,episode_id\n1,2\n")
        assert ann("GET", "/api/qc/runs?run=a&run=b")[0] == 400

        assert ann("GET", "/api/qc/datasets")[0] == 404  # ds_qc.py's output not mounted
        cleaned = tmp_path / "lerobot_v3"  # what ds_qc.py writes: a status per registration, results per dataset
        (cleaned / "_status").mkdir(parents=True)
        (cleaned / "_qc" / "beta").mkdir(parents=True)
        status = {"id": "beta", "name": "AgiBotWorld-Beta", "version": "lerobotv3", "convert": {"state": "native"}}
        (cleaned / "_status" / "beta.json").write_text(json.dumps({**status, "clean": {"state": "done"}}))
        (cleaned / "_status" / "other.json").write_text(json.dumps({"id": "mismatch"}))  # skipped: id is not the name
        (cleaned / "_qc" / "beta" / "summary.json").write_text(json.dumps({"total": 3, "codes": {"10010": 1}}))
        db = sqlite3.connect(cleaned / "_qc" / "beta" / "results.sqlite")
        db.execute(
            "CREATE TABLE episodes (subset TEXT NOT NULL, episode_index INTEGER NOT NULL, status TEXT NOT NULL,"
            " codes TEXT NOT NULL, frames INTEGER, task TEXT, metrics TEXT NOT NULL,"
            " PRIMARY KEY (subset, episode_index))"
        )
        db.executemany(
            "INSERT INTO episodes VALUES (?,?,?,?,?,?,?)",
            [
                ("327", 0, "pass", "[10009]", 500, '["pick"]', '{"data": {"jump_rows": 2}}'),
                ("327", 1, "reject", "[10009, 10010]", 480, None, '{"data": {"jump_rows": 14}}'),
                ("351", 0, "pass", "[]", 300, None, "{}"),
            ],
        )
        db.commit()
        db.close()
        import qc_lerobot

        Data.dqc = qc_lerobot.DatasetQC(cleaned)
        assert [s["id"] for s in ann("GET", "/api/qc/datasets")[1]["items"]] == ["beta"]
        assert ann("GET", "/api/qc/datasets/beta")[1]["summary"]["codes"] == {"10010": 1}
        listed = ann("GET", "/api/qc/datasets/beta/episodes?code=10010")[1]
        assert listed["total"] == 1 and listed["items"][0] == {
            "subset": "327",
            "episode": 1,
            "status": "reject",
            "codes": [10009, 10010],
            "frames": 480,
        }
        assert ann("GET", "/api/qc/datasets/beta/episodes?subset=351")[1]["total"] == 1
        assert ann("GET", "/api/qc/datasets/beta/episodes?status=pass&page_size=1")[1]["pages"] == 2
        detail = ann("GET", "/api/qc/datasets/beta/episodes/0?subset=327")[1]
        assert detail["task"] == ["pick"] and detail["metrics"]["data"]["jump_rows"] == 2
        assert ann("GET", "/api/qc/datasets/beta/episodes/0")[0] == 404  # subset "" has no episode 0
        assert ann("GET", "/api/qc/datasets/Beta")[0] == 400 and ann("GET", "/api/qc/datasets/none")[0] == 404
        assert ann("GET", "/api/qc/datasets/beta/episodes?status=bad")[0] == 400
        assert ann("PUT", "/api/qc/datasets/beta", {})[0] == 404  # read only

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)  # ranges and keep-alive through the proxy
        for want in (b"2345", b"6789"):
            start = b"0123456789".index(want)
            conn.request("GET", f"/file?path={video}", headers={**ann.headers, "Range": f"bytes={start}-{start + 3}"})
            resp = conn.getresponse()
            assert (resp.status, resp.read()) == (206, want)
        conn.close()
        big = b"x" * (3 << 20)  # an upload streamed in chunks
        objects_dir, server.OBJECTS_DIR = server.OBJECTS_DIR, tmp_path / "objects"
        try:
            status, up = ann("POST", "/api/photo?id=Rigid/cup/00000&name=big.jpg", big)
        finally:
            server.OBJECTS_DIR = objects_dir
        assert status == 200 and Path(up["path"]).read_bytes() == big

        writer = bearer(ann.key("write"))
        writer.port = port
        assert writer("PUT", "/api/items?kind=episode&id=e1", {"qa": "reject"})[0] == 200
        assert writer("DELETE", "/api/items?kind=episode&id=e1")[0] == 403
        assert bob("PUT", "/api/items?kind=episode&id=e2", {"qa": "pass"})[0] == 200
        assert writer("PUT", "/api/items?kind=episode&id=e2", {"qa": "reject"})[0] == 403  # bob's, checked behind
        bob_key = bearer(bob.key("write"))
        bob_key.port = port
        assert bob_key("DELETE", "/api/items?kind=dataset&id=droid")[0] == 403

        members = json.dumps({"members": [{"username": "ann", "name": "安"}]}).encode()
        assert gateway.call(Gw.backends["sim"], "PUT", "/api/_members", gateway.SYSTEM, members)[0] == 200
        assert sim_store.names()["ann"] == "安"
        assert sim_store.check("ann", "password1")  # the pushed names leave the old accounts as they were
        system_get = core.sign_identity(sim_secret, "GET", "/api/info", gateway.SYSTEM)
        assert Client(sim.server_port)("GET", "/api/info", headers=system_get)[0] == 403

        data.shutdown()
        data.server_close()
        status, body = ann("GET", "/api/datasets/status")
        assert status == 502 and "数据平台" in body["error"]
        assert ann("GET", "/api/info")[0] == 200  # the simulation product keeps working
        assert not ann("GET", "/api/backends")[1]["data"]["ok"]
    finally:
        gw.shutdown()
        sim.shutdown()


def test_gateway_compute_platform(tmp_path):
    panel_dir = Path(__file__).resolve().parents[2] / "scripts" / "cluster" / "panel"
    pages = {
        "/api/status": b'{"a100": {"name": "a100", "gpu_status": ""}}',
        "/slurm/overview": b'{"nodes": [], "jobs": [], "time": 1}',
        "/dlc/overview": b"not json",
        "/slurm": (panel_dir / "slurm.html").read_bytes(),  # the gateway lifts the guide out of these templates
        "/dlc": (panel_dir / "dlc.html").read_bytes(),
        "/slurm/skill.md": b"# Slurm\n",
        "/slurm/datagen-skill.md": b"# Datagen\n",
    }

    class Panel(BaseHTTPRequestHandler):  # stands in for dsw_gpu_panel on the gateway host
        def do_GET(self):
            body = pages.get(self.path)
            self.send_response(200 if body else 500)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *_):
            pass

    store = core.Store(tmp_path / "gateway.sqlite3")
    accounts(store)

    class Gw(gateway.Gateway):
        pass

    panel = serve(Panel)
    Gw.store, Gw.failures, Gw.backends = store, {}, {}
    Gw.compute = ("127.0.0.1", panel.server_port)
    gw = serve(Gw)
    try:
        assert Client(gw.server_port)("GET", "/api/compute/servers")[0] == 401
        ann = Client(gw.server_port).login("ann", "password1")
        assert ann("GET", "/api/compute/servers") == (200, {"a100": {"name": "a100", "gpu_status": ""}})
        assert ann("GET", "/api/compute/slurm")[1]["time"] == 1
        assert ann("GET", "/api/compute/skill/slurm") == (200, b"# Slurm\n")
        for kind in ("slurm", "dlc"):
            status, guide = ann("GET", f"/api/compute/guide/{kind}")
            html = guide["html"]
            assert status == 200 and html.startswith('<div class="guide">') and "<details" not in html
            assert f'href="/api/compute/skill/{kind}"' in html and f'href="/{kind}/skill.md"' not in html
        assert 'href="/api/compute/skill/datagen"' in ann("GET", "/api/compute/guide/slurm")[1]["html"]
        assert ann("GET", "/api/compute/skill/datagen") == (200, b"# Datagen\n")
        assert ann("GET", "/api/compute/dlc")[0] == 502  # not JSON
        assert ann("GET", "/api/compute/skill/dlc")[0] == 502  # the panel failed
        assert ann("GET", "/api/compute/admin")[0] == 404  # only the read-only overviews pass through
        assert ann("POST", "/api/compute/servers", {})[0] == 405
        panel.shutdown()
        panel.server_close()
        assert ann("GET", "/api/compute/servers") == (502, {"error": "计算平台面板暂时连不上"})
    finally:
        gw.shutdown()
