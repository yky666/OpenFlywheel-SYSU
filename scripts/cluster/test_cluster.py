"""CPU tests of the 5090 Slurm pilot: gateway JWT check and submit body, the job runtime's OBS rules and cache leases,
and the client's code packing. The live cluster run is in scripts/cluster/README.md."""

import base64
import hashlib
import hmac
from importlib.machinery import SourceFileLoader
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tarfile
import time

import pytest

HERE = Path(__file__).resolve().parent


def load(name, path):
    loader = SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


gw = load("slurm_gateway", HERE / "gateway" / "slurm_gateway.py")
rj = load("robodojo_job", HERE / "node" / "robodojo-job")
cli = load("slurm_cli", HERE / "slurm.py")


def b64(d):
    return base64.urlsafe_b64encode(d).rstrip(b"=").decode()


def make_jwt(key, claims):
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    sig = hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{b64(sig)}"


def test_jwt_user_checks_signature_and_expiry(tmp_path, monkeypatch):
    key = tmp_path / "jwt.key"
    key.write_bytes(b"k" * 32)
    monkeypatch.setattr(gw, "JWT_KEY", key)
    assert gw.jwt_user(make_jwt(b"k" * 32, {"sun": "demo", "exp": time.time() + 60})) == "demo"
    for bad in (
        make_jwt(b"x" * 32, {"sun": "root", "exp": time.time() + 60}),
        make_jwt(b"k" * 32, {"sun": "demo", "exp": time.time() - 1}),
        "not-a-token",
    ):
        with pytest.raises(gw.HTTPError) as e:
            gw.jwt_user(bad)
        assert e.value.status == 401


def test_build_job_defaults_and_output_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(gw, "SHARED", tmp_path)
    body = gw.build_job("demo", {"command": "nvidia-smi", "gpus": 2, "output": "obs://b/Employee/demo/run/"})
    job = body["job"]
    assert job["tres_per_node"] == "gres/gpu:2" and job["cpus_per_task"] == 64
    assert job["memory_per_node"]["number"] == 320000 and job["standard_output"] == "/shared/logs/%u.%j.log"
    spec = json.loads(base64.b64decode(body["script"].split("RJOB_SPEC_B64=")[1].split("\n")[0]))
    assert spec == {"command": "nvidia-smi", "output": "obs://b/Employee/demo/run/", "user": "demo"}
    assert "tres_per_node" not in gw.build_job("demo", {"command": "x", "gpus": 0})["job"]
    for out, extra in (("obs://b/Employee/alice/x/", {}), ("obs://b/Public/x/", {}), ("/tmp/x", {})):
        with pytest.raises(gw.HTTPError):
            gw.build_job("demo", {"command": "x", "output": out, **extra})
    gw.build_job("demo", {"command": "x", "output": "obs://b/Public/x/", "allow_public": True})
    with pytest.raises(gw.HTTPError, match="not uploaded"):
        gw.build_job("demo", {"command": "x", "code": "abc"})


def test_check_write_keeps_public_create_only(monkeypatch):
    monkeypatch.setattr(rj, "cluster_env", lambda: {"OBS_BUCKET": "yw-2030-extern"})
    rj.check_write("obs://yw-2030-extern/Employee/demo/a/", "demo", False)
    rj.check_write("/shared/outputs/x/", "demo", False)
    for url in (
        "obs://other/Employee/demo/a/",
        "obs://yw-2030-extern/Employee/bob/a/",
        "obs://yw-2030-extern/Public/a/",
    ):
        with pytest.raises(ValueError):
            rj.check_write(url, "demo", False)
    monkeypatch.setattr(rj, "remote_files", lambda url: 3)
    with pytest.raises(ValueError, match="create-only"):
        rj.check_write("obs://yw-2030-extern/Public/a/", "demo", True)
    monkeypatch.setattr(rj, "remote_files", lambda url: 0)
    rj.check_write("obs://yw-2030-extern/Public/a/", "demo", True)


def test_cache_reuse_leases_and_gc(tmp_path, monkeypatch):
    monkeypatch.setattr(rj, "SCRATCH", tmp_path)
    monkeypatch.setattr(rj, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(rj, "JOBS", tmp_path / "jobs")
    (tmp_path / "cache").mkdir()
    (tmp_path / "jobs").mkdir()
    src = tmp_path / "ds" / "v1"
    src.mkdir(parents=True)
    (src / "a.txt").write_text("1")
    calls = []
    real = rj.download
    monkeypatch.setattr(rj, "download", lambda s, d: (calls.append(s), real(s, d)))
    p1 = rj.fetch_cached(str(src), "1")
    p2 = rj.fetch_cached(str(src), "2")
    assert p1 == p2 and (p1 / "a.txt").read_text() == "1" and len(calls) == 1

    class A:
        min_free_gb = 1e12  # never enough: gc drops whatever is unleased

    rj.cmd_gc(A)
    assert p1.exists()  # still leased by jobs 1 and 2
    for job in ("1", "2"):
        rj.cmd_release(type("R", (), {"job": job}))
    rj.cmd_gc(A)
    assert not p1.exists()


def test_pack_code_honors_gitignore(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("out/\n")
    (tmp_path / "train.py").write_text("print(1)\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "big.bin").write_bytes(b"0" * 10)
    data, n = cli.pack_code(tmp_path)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        assert sorted(tar.getnames()) == [".gitignore", "train.py"] and n == 2
