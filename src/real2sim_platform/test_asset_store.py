"""The long-term asset library (asset_store.py), its client (asset_client.py), the mirror check in server.py, and the
gateway's audit log.

Usage:
    python3 -m pytest src/real2sim_platform/test_asset_store.py
"""

import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "BanzhiFlywheelWeb")]
import asset_client
import asset_store
import core
import data_service
import gateway
import server
from test_split import Client, accounts, bearer, serve

CUP = "Assets/Object/Real2Sim/Rigid/cup/00001"


def tar_of(entries):
    """A tar in memory: {name: bytes | ("link", target) | ("hard", earlier name)}."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, value in entries.items():
            info = tarfile.TarInfo(name)
            if isinstance(value, tuple):
                info.type = tarfile.SYMTYPE if value[0] == "link" else tarfile.LNKTYPE
                info.linkname = value[1]
                tar.addfile(info)
            else:
                info.size = len(value)
                tar.addfile(info, io.BytesIO(value))
    buf.seek(0)
    return buf


def object_files(meta=None):
    return {
        f"{CUP}/metadata.json": json.dumps(meta or {"physics": {"mass": 0.1}}).encode(),
        f"{CUP}/object.usdz": b"usd",
        f"{CUP}/preview.png": b"png",
    }


ANN = {"username": "ann", "name": "安", "via": "key", "key": "abc"}
ROOT = {"username": "root", "name": "管理员", "via": "session", "sim_admin": True}


def test_store_submit_review_remove(tmp_path):
    store = asset_store.Store(tmp_path / "lib")
    for bad in ({"/etc/passwd": b"x"}, {"Assets/../x": b"x"}, {"Other/x": b"x"}, {"Assets/.r2s_release.json": b"{}"}):
        with pytest.raises(ValueError):
            store.submit(tar_of(bad), ANN, "")
    with pytest.raises(ValueError, match="JSON"):
        store.submit(tar_of({f"{CUP}/metadata.json": b"{oops"}), ANN, "")
    pack = store.ingest(
        tar_of({"sources/pack/.vscode/launch.json": b"// comment\n{}", "Assets/Object/L/T/c/map.json": b"{}"})
    )
    assert store.check(*pack) == (
        [],
        ["sources/pack/.vscode/launch.json：不是合法的 JSON"],
    )  # map.json is no object dir

    sub = store.submit(tar_of(object_files()), ANN, "杯子")
    assert sub["state"] == "pending" and sub["counts"] == {"added": 3, "replaced": 0, "unchanged": 0}
    assert sub["images"][0]["path"].endswith("preview.png") and store.current() == 0  # nothing published yet
    assert store.review(sub["id"], "approve", ROOT, "")["release"] == 1
    with pytest.raises(PermissionError):
        store.review(sub["id"], "reject", ROOT, "late")
    with pytest.raises(ValueError, match="完全一样"):
        store.submit(tar_of(object_files()), ANN, "")

    links = {
        "Assets/Object/RoboDojo/Rigid/cup/00001": ("link", "../../../Real2Sim/Rigid/cup/00001"),
        f"{CUP}/object.usdz": b"usd",
        f"{CUP}/copy.usdz": ("hard", f"{CUP}/object.usdz"),
    }
    sub2 = store.submit(tar_of(links), ANN, "软链接")
    assert sub2["counts"]["added"] == 2 and not sub2["warnings"]
    with pytest.raises(ValueError, match="库外"):
        store.submit(tar_of({"Assets/Object/RoboDojo/Rigid/x/00000": ("link", "/etc")}), ANN, "")
    with pytest.raises(ValueError, match="上级"):  # a file under a file
        store.submit(tar_of({f"{CUP}/object.usdz/x": b"x"}), ANN, "")
    sub3 = store.submit(tar_of({"Assets/Object/Real2Sim/Rigid/mug/00000/object.usdz": b"u"}), ANN, "缺元数据")
    assert any("metadata.json" in w for w in sub3["warnings"])
    assert store.review(sub3["id"], "reject", ROOT, "缺 metadata")["state"] == "rejected"
    assert store.review(sub2["id"], "approve", ROOT, "")["release"] == 2
    doc = store.manifest()
    assert doc["files"][f"{CUP}/copy.usdz"] == doc["files"][f"{CUP}/object.usdz"]
    assert doc["links"]["Assets/Object/RoboDojo/Rigid/cup/00001"] == "../../../Real2Sim/Rigid/cup/00001"
    assert store.blob(doc["files"][f"{CUP}/object.usdz"][0]).read_bytes() == b"usd"

    with store.lock:
        entry = store.publish({}, {}, [CUP], "管理员", "坏了")
    assert entry["release"] == 3 and entry["removed"] == 4 and not store.manifest()["files"]
    assert len(store.manifest(2)["files"]) == 4  # an old release stays as it was
    assert [e["release"] for e in store.log()] == [1, 2, 3]
    other = asset_store.Store(tmp_path / "lib")  # another process that read the library before release 3
    other.current = lambda: 2
    with pytest.raises(RuntimeError, match="release 3"):
        other.publish({}, {}, [CUP], "管理员", "")
    assert len(store.log()) == 3 and not list((tmp_path / "lib" / "tmp").iterdir())
    state = store.archive(tmp_path / "oss")
    assert state["copied"] == len(list((tmp_path / "lib" / "blobs").rglob("*/*"))) + 4  # 3 releases + log
    assert store.archive(tmp_path / "oss")["copied"] == 4  # blobs only once; releases refreshed


def make_platform(tmp_path):
    """Gateway + data backend (with the library) on localhost; returns (gateway port, Data handler, Gw handler)."""
    data_secret = b"d" * 32

    class Data(data_service.Handler):
        pass

    Data.store, Data.secret = core.Store(tmp_path / "data.sqlite3"), data_secret
    Data.inventory = Data.stats_dir = None
    Data.assets, Data.archive_to = asset_store.Store(tmp_path / "lib"), None
    data = serve(Data)
    gw_store = core.Store(tmp_path / "gateway.sqlite3")
    accounts(gw_store)
    gw_store.edit_user("bob", sim_admin=True)

    class Gw(gateway.Gateway):
        pass

    Gw.store, Gw.failures = gw_store, {}
    Gw.backends = {"data": ("127.0.0.1", data.server_port, data_secret)}
    Gw.audit = core.AuditLog(tmp_path / "audit.sqlite3")
    gw = serve(Gw)
    return gw, data, Data, Gw


def test_submit_review_sync_and_audit(tmp_path):
    gw, data, Data, Gw = make_platform(tmp_path)
    port = gw.server_port
    try:
        ann, bob = Client(port).login("ann", "password1"), Client(port).login("bob", "password1")
        assert Client(port).login("ann", "password1")
        assert Client(port)("POST", "/api/login", {"username": "ann", "password": "wrong-pass"})[0] == 401
        visitor = Client(port).login("visitor", "password1")
        root = Client(port).login("root", "password1")
        read_token, write_token = ann.key("read", "镜像"), ann.key("write", "建模 agent")
        writer, reader, guest = bearer(write_token), bearer(read_token), bearer(visitor.key("write"))
        for c in (writer, reader, guest):
            c.port = port
        body = tar_of(object_files()).getvalue()
        assert ann("POST", "/api/assets/submissions", body)[0] == 403  # the page only reviews
        assert reader("POST", "/api/assets/submissions", body)[0] == 403
        assert guest("POST", "/api/assets/submissions", body)[0] == 403
        assert writer("POST", "/api/assets/submissions", b"not a tar")[0] == 400
        status, sub = writer("POST", "/api/assets/submissions?note=%E6%9D%AF%E5%AD%90", body)
        assert status == 200 and sub["note"] == "杯子" and sub["by"] == "ann"
        sid = sub["id"]
        assert reader("GET", "/api/assets/submissions")[1][0]["id"] == sid
        assert bob("GET", "/api/assets/submissions")[1][0]["id"] == sid  # a sim admin sees everyone's
        assert visitor("GET", "/api/assets/submissions")[1] == []  # anyone else only their own
        assert visitor("GET", f"/api/assets/submissions/{sid}")[0] == 404
        assert ann("GET", f"/api/assets/submissions/{sid}")[0] == 200
        assert ann("GET", "/api/assets/releases")[0] == 403 and bob("GET", "/api/assets/releases")[0] == 200
        assert writer("POST", f"/api/assets/submissions/{sid}/approve", {})[0] == 403  # no key reviews
        assert ann("POST", f"/api/assets/submissions/{sid}/approve", {})[0] == 403  # not a sim admin
        assert bob("POST", f"/api/assets/submissions/{sid}/reject", {})[0] == 400  # a rejection says why
        status, done = bob("POST", f"/api/assets/submissions/{sid}/approve", {"note": "看过渲染图"})
        assert status == 200 and done["release"] == 1 and done["review"]["name"] == "鲍"
        assert bob("POST", f"/api/assets/submissions/{sid}/approve", {})[0] == 409
        assert reader("GET", "/api/assets/status")[1]["release"] == 1
        png = done["images"][0]["sha"]
        assert reader("GET", f"/api/assets/blob/{png}?name=a.png")[1] == b"png"

        # the mirror: a read key is enough
        mirror = tmp_path / "mirror"
        (mirror / "Assets" / "Eval_Layout").mkdir(parents=True)
        (mirror / "Assets" / "Eval_Layout" / "local.json").write_text("{}")  # made here, never submitted
        api = asset_client.Api(f"http://127.0.0.1:{port}", read_token)
        assert asset_client.sync(api, mirror) == 0
        assert (mirror / CUP / "object.usdz").read_bytes() == b"usd"
        assert (mirror / "Assets" / "Eval_Layout" / "local.json").exists()  # not in the library: left alone ...
        assert asset_client.sync(api, mirror, prune=True) == 0
        assert not (mirror / "Assets" / "Eval_Layout" / "local.json").exists()
        assert list((mirror / ".r2s_trash").rglob("local.json"))  # ... or with --prune set aside, not deleted
        marker = json.loads((mirror / asset_client.MARKER).read_text())
        assert marker["release"] == 1 and f"{CUP}/metadata.json" in marker["files"]
        usd = mirror / CUP / "object.usdz"
        usd.write_bytes(b"broken by a run")
        (mirror / CUP / "preview.png").unlink()
        assert asset_client.sync(api, mirror, if_new=True) == 0  # the timer's run: no newer release ...
        assert usd.read_bytes() == b"broken by a run"  # ... so an edit is left alone,
        assert (mirror / CUP / "preview.png").read_bytes() == b"png"  # but a deleted file comes back
        assert asset_client.sync(api, mirror) == 0  # same release, but the file changed size
        assert usd.read_bytes() == b"usd"
        assert [p.read_bytes() for p in (mirror / ".r2s_trash").rglob("object.usdz")] == [b"broken by a run"]
        st = usd.stat()
        usd.write_bytes(b"USD")
        os.utime(usd, ns=(st.st_atime_ns, st.st_mtime_ns))
        assert asset_client.sync(api, mirror) == 0  # same size and time: only a rehash sees it
        assert usd.read_bytes() == b"USD"
        assert asset_client.sync(api, mirror, verify=True) == 0
        assert usd.read_bytes() == b"usd"

        # a second submission through the client
        local = tmp_path / "run"
        (local / CUP).mkdir(parents=True)
        for name, data_bytes in object_files({"physics": {"mass": 0.2}}).items():
            (local / name).write_bytes(data_bytes)
        os.makedirs(local / "Assets/Object/RoboDojo/Rigid/cup")
        os.symlink("../../../Real2Sim/Rigid/cup/00001", local / "Assets/Object/RoboDojo/Rigid/cup/00001")
        writer_api = asset_client.Api(f"http://127.0.0.1:{port}", write_token)
        sub2 = asset_client.submit(writer_api, local, [CUP, "Assets/Object/RoboDojo/Rigid/cup/00001"], "质量实测")
        assert sub2["counts"] == {"added": 1, "replaced": 1, "unchanged": 2}
        assert bob("POST", f"/api/assets/submissions/{sub2['id']}/approve", {})[1]["release"] == 2
        assert asset_client.sync(api, mirror, if_new=True) == 0
        assert os.readlink(mirror / "Assets/Object/RoboDojo/Rigid/cup/00001") == "../../../Real2Sim/Rigid/cup/00001"
        assert json.loads((mirror / CUP / "metadata.json").read_text())["physics"]["mass"] == 0.2

        # the audit log
        assert ann("GET", "/api/audit")[0] == 403 and bearer_get(port, write_token, "/api/audit")[0] == 403
        status, rows = root("GET", "/api/audit?limit=500")
        assert status == 200
        logins = [r for r in rows if r["path"] == "/api/login"]
        assert {(r["username"], r["status"]) for r in logins} >= {("ann", 200), ("ann", 401), ("bob", 200)}
        assert all("wrong-pass" not in (r["detail"] or "") and "password1" not in (r["detail"] or "") for r in rows)
        keys = [r for r in rows if r["path"] == "/api/keys" and r["method"] == "POST"]
        assert len(keys) == 3 and all(json.loads(r["detail"])["key_id"] for r in keys)
        via_key = [r for r in rows if r["via"] == "key"]
        assert any(r["method"] == "GET" and r["path"] == "/api/assets/status" for r in via_key)  # reads with a key
        assert any(r["path"] == "/api/assets/submissions" and r["status"] == 403 for r in via_key)
        reviews = [r for r in rows if r["path"].endswith("/approve") and r["status"] == 200]
        assert len(reviews) == 2 and reviews[-1]["username"] == "bob" and reviews[-1]["via"] == "session"
        assert json.loads(reviews[-1]["detail"])["body"] == {"note": "看过渲染图"}
        assert not [r for r in rows if r["method"] == "GET" and r["via"] == "session"]  # browsing is not logged
        assert bearer_get(port, "r2s_0123456789ab_" + "x" * 43, "/api/assets/status")[0] == 401
        bad = root("GET", "/api/audit?failed=1&via=key")[1]
        assert bad[0]["key"] == "0123456789ab" and bad[0]["status"] == 401
        assert root("GET", "/api/audit?user=bob&q=approve")[1][0]["username"] == "bob"
        status, csv_body = root("GET", "/api/audit?format=csv&user=ann")
        assert status == 200 and csv_body.decode("utf-8-sig").startswith("id,at,username")
    finally:
        gw.shutdown()
        data.shutdown()


def bearer_get(port, token, path):
    c = bearer(token)
    c.port = port
    return c("GET", path)


def test_scan_shows_only_published(tmp_path):
    assets = tmp_path / "Assets"
    d = assets / "Object" / "Real2Sim" / "Rigid" / "cup"
    for index, mass in (("00001", 0.1), ("00002", 0.3)):
        (d / index).mkdir(parents=True)
        (d / index / "metadata.json").write_text(json.dumps({"physics": {"mass": mass}}))
        (d / index / "object.usdz").write_bytes(b"usd")
    keep = ["Rigid/cup/00001", "Rigid/cup/00002"]
    found = server.scan_objects(assets, {}, keep)
    assert found["Rigid/cup/00001"]["in_library"] and found["Rigid/cup/00002"]["in_library"]  # not a mirror

    meta = (d / "00001" / "metadata.json").read_bytes()
    marker = {"release": 7, "files": {f"{CUP}/metadata.json": hashlib.sha256(meta).hexdigest()}}
    (assets / server.RELEASE_MARKER).write_text(json.dumps(marker))
    found = server.scan_objects(assets, {}, keep)
    assert found["Rigid/cup/00001"]["in_library"] and found["Rigid/cup/00001"]["mass"] == 0.1
    two = found["Rigid/cup/00002"]
    assert not two["in_library"] and two["unpublished"] and two["mass"] is None and two["library"] is None
    (d / "00001" / "metadata.json").write_text(json.dumps({"physics": {"mass": 9}}))  # edited on this machine
    assert server.scan_objects(assets, {}, keep)["Rigid/cup/00001"]["unpublished"]


def test_mirror_hides_the_unpublished_everywhere(tmp_path):
    assets = tmp_path / "Assets"
    files = {
        "Object/RoboDojo/Clutter/cup/00000/metadata.json": b"{}",
        "Room/lab/room.usd": b"usd",
        "Background/sky.hdr": b"hdr",
        "Eval_Layout/RoboDojo/g1d/stack/stack_0.json": b"{}",
    }
    local = {  # put or edited on this machine, never submitted
        "Object/RoboDojo/Clutter/pen/00000/metadata.json": b"{}",
        "Room/new/room.usd": b"usd",
        "Background/new.hdr": b"hdr",
    }
    for rel, data in {**files, **local}.items():
        (assets / rel).parent.mkdir(parents=True, exist_ok=True)
        (assets / rel).write_bytes(data)
    marker = {"release": 1, "files": {f"Assets/{p}": hashlib.sha256(b).hexdigest() for p, b in files.items()}}
    (assets / server.RELEASE_MARKER).write_text(json.dumps(marker))

    assert server.clutter_categories(assets) == {"cup": 1}
    pools = {"seen": [], "t0": [], "pools": {"train": {
        "distractors": ["clutter:cup/0", "clutter:pen/0"], "instances": [],
        "rooms": ["lab", "new"], "materials": [], "hdrs": ["sky.hdr", "new.hdr"],
    }}}  # fmt: skip
    opts = server.rsi_profile.options(assets, "train", pools, server.shown(assets))
    assert (opts["distractors"], opts["rooms"], opts["hdrs"]) == (["clutter:cup/0"], ["lab"], ["sky.hdr"])
    assert server.rsi_profile.options(assets, "train", pools)["rooms"] == ["lab", "new"]  # no check: all on disk

    keep, layout = server.shown(assets), assets / "Eval_Layout/RoboDojo/g1d/stack/stack_0.json"
    assert keep(layout) and keep(assets / "Room/lab") and not keep(assets / "Room/new")
    layout.write_text('{"edited": true}')
    assert not server.shown(assets)(layout)  # a layout edited here no longer counts

    store = server.Store(tmp_path / "db.sqlite3")
    store.add_user("alice", "password1", "张三", admin=True)
    server.Handler.store, server.Handler.scan_args, server.Handler.roots = store, (assets, []), [assets]
    server.Handler.failures, server.core.FAIL_DELAY = {}, 0
    httpd = serve(server.Handler)
    try:
        c = Client(httpd.server_port)
        assert c.login("alice", "password1")
        assert c("GET", f"/file?path={assets / 'Object/RoboDojo/Clutter/cup/00000/metadata.json'}") == (200, {})
        assert c("GET", f"/file?path={assets / 'Object/RoboDojo/Clutter/pen/00000/metadata.json'}")[0] == 404
    finally:
        httpd.shutdown()
