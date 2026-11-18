import json
import sqlite3

import pytest

from qc_lerobot import DatasetQC, QCDataError


@pytest.fixture
def results(tmp_path):
    (tmp_path / "_status").mkdir()
    folder = tmp_path / "_qc" / "beta"
    folder.mkdir(parents=True)
    (tmp_path / "_status" / "beta.json").write_text(
        json.dumps({"id": "beta", "clean": {"state": "done"}})
    )
    (tmp_path / "_status" / "wrong.json").write_text(json.dumps({"id": "mismatch"}))
    (folder / "summary.json").write_text(
        json.dumps({"total": 3, "codes": {"10010": 1}})
    )
    with sqlite3.connect(folder / "results.sqlite") as database:
        database.execute(
            "CREATE TABLE episodes (subset TEXT, episode_index INTEGER, status TEXT, codes TEXT, frames INTEGER, task TEXT, metrics TEXT, PRIMARY KEY(subset, episode_index))"
        )
        database.executemany(
            "INSERT INTO episodes VALUES (?,?,?,?,?,?,?)",
            [
                (
                    "327",
                    0,
                    "pass",
                    "[10009]",
                    500,
                    '["pick"]',
                    '{"data":{"jump_rows":2}}',
                ),
                ("327", 1, "reject", "[10009,10010]", 480, None, "{}"),
                ("351", 0, "pass", "[100100]", 300, None, "{}"),
            ],
        )
    return DatasetQC(tmp_path)


def test_real_results_filter_pagination_and_detail(results):
    assert [item["id"] for item in results.datasets()["items"]] == ["beta"]
    assert results.detail("beta")["summary"]["total"] == 3
    filtered = results.episodes("beta", {"code": "10010"})
    assert filtered["total"] == 1 and filtered["items"][0]["episode"] == 1
    page = results.episodes("beta", {"status": "pass", "page_size": "1", "page": "2"})
    assert page["pages"] == 2 and page["items"][0]["subset"] == "351"
    assert results.episode("beta", "0", {"subset": "327"})["task"] == ["pick"]
    assert results.episodes("beta", {"subset": "327' OR 1=1 --"})["total"] == 0


@pytest.mark.parametrize(
    "query",
    [
        {"status": "bad"},
        {"page": "0"},
        {"page_size": "201"},
        {"code": "1 OR 1=1"},
        {"page": str(2**63)},
        {"unknown": "x"},
    ],
)
def test_invalid_filters(results, query):
    with pytest.raises(ValueError):
        results.episodes("beta", query)


@pytest.mark.parametrize("dataset", ["..", "../beta", "Beta", "beta/other"])
def test_dataset_path_validation(results, dataset):
    with pytest.raises(ValueError):
        results.detail(dataset)


def test_missing_and_readonly_database(results):
    with pytest.raises(FileNotFoundError):
        results.episode("beta", "0", {})
    with results.database("beta") as connection:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("DELETE FROM episodes")
    path = results.root / "_qc" / "beta" / "results.sqlite"
    path.unlink()
    with pytest.raises(FileNotFoundError):
        results.episodes("beta", {})
    assert not path.exists()


def test_corrupt_json_and_database_are_reported(results):
    (results.root / "_qc" / "beta" / "summary.json").write_text("{")
    with pytest.raises(QCDataError):
        results.detail("beta")
    (results.root / "_qc" / "beta" / "results.sqlite").write_bytes(b"corrupt")
    with pytest.raises(sqlite3.DatabaseError):
        results.episodes("beta", {})


def test_symlink_escape_is_rejected(results, tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside.json")
    outside.write_text('{"id":"beta"}')
    status = results.root / "_status" / "beta.json"
    status.unlink()
    status.symlink_to(outside)
    with pytest.raises(ValueError):
        results.detail("beta")


def test_signed_gateway_serves_qc_results_and_keeps_writes_readonly(results, tmp_path):
    import http.client
    from http.server import ThreadingHTTPServer
    import threading

    import core
    import data_service
    import gateway

    secret = b"q" * 32

    class Data(data_service.Handler):
        pass

    Data.secret, Data.dqc = secret, results
    data = ThreadingHTTPServer(("127.0.0.1", 0), Data)
    store = core.Store(tmp_path / "accounts.sqlite")
    store.add_user("ann", "password1", "安")

    class Gateway(gateway.Gateway):
        pass

    Gateway.store, Gateway.failures = store, {}
    Gateway.backends = {"data": ("127.0.0.1", data.server_port, secret)}
    web = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    threads = [
        threading.Thread(target=server.serve_forever, daemon=True)
        for server in [data, web]
    ]
    for thread in threads:
        thread.start()
    headers = {"Cookie": core.COOKIE + "=" + store.open_session("ann")}

    def request(method, path, signed_in=True):
        connection = http.client.HTTPConnection("127.0.0.1", web.server_port, timeout=5)
        connection.request(method, path, headers=headers if signed_in else {})
        response = connection.getresponse()
        body = response.read()
        code, length = response.status, response.getheader("Content-Length")
        connection.close()
        return code, json.loads(body) if body else None, length

    try:
        assert request("GET", "/api/qc/datasets", False)[0] == 401
        assert request("GET", "/api/qc/datasets")[1]["items"][0]["id"] == "beta"
        assert (
            request("GET", "/api/qc/datasets/beta/episodes?code=10010")[1]["total"] == 1
        )
        assert (
            request("GET", "/api/qc/datasets/beta/episodes?code=10010&code=10009")[0]
            == 400
        )
        assert request("GET", "/api/qc/datasets/Beta")[0] == 400
        assert request("GET", "/api/qc/datasets/missing")[0] == 404
        assert request("PUT", "/api/qc/datasets/beta")[0] == 404
        head = request("HEAD", "/api/qc/datasets/beta")
        assert head[0] == 200 and head[1] is None and int(head[2]) > 0
        (results.root / "_qc" / "beta" / "results.sqlite").write_bytes(b"corrupt")
        assert request("GET", "/api/qc/datasets/beta/episodes")[0] == 503
    finally:
        for server in [web, data]:
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=2)
