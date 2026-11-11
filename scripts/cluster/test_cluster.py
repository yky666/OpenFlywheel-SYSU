"""CPU tests of the 5090 Slurm pilot: gateway JWT check and submit body, the job runtime's OBS rules and cache leases,
and the client's code packing. The live cluster run is in scripts/cluster/README.md."""

import base64
import hashlib
import hmac
from importlib.machinery import SourceFileLoader
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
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
rimg = load("rimg", HERE / "node" / "rimg")
st = load("robodojo_storage", HERE / "node" / "robodojo-storage")
st = load("robodojo_storage", HERE / "node" / "robodojo-storage")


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
    assert job["tres_per_node"] == "gres/gpu:2" and job["cpus_per_task"] == 60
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
    image = "pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime"
    script = gw.build_job("demo", {"command": "x", "image": image})["script"]
    assert json.loads(base64.b64decode(script.split("RJOB_SPEC_B64=")[1].split("\n")[0]))["image"] == image
    with pytest.raises(gw.HTTPError, match="image"):
        gw.build_job("demo", {"command": "x", "image": "ubuntu; rm -rf /"})


def test_rimg_sources():
    m = rimg.MIRROR
    assert rimg.source("ubuntu") == (f"docker://{m}/library/ubuntu:latest", "docker.io_library_ubuntu_latest.sif")
    assert rimg.source("docker.io/pytorch/pytorch:2.7.1")[0] == f"docker://{m}/pytorch/pytorch:2.7.1"
    assert rimg.source("localhost:5000/x")[0] == "docker://localhost:5000/x:latest"
    uri, name = rimg.source("nvcr.io/nvidia/pytorch:25.01-py3")
    assert uri == "docker://nvcr.io/nvidia/pytorch:25.01-py3" and name == "nvcr.io_nvidia_pytorch_25.01-py3.sif"
    assert rimg.source("ghcr.io/a/b@sha256:ab")[0] == "docker://ghcr.io/a/b@sha256:ab"
    assert rimg.candidates("docker://nvcr.io/nvidia/pytorch:25.01-py3") == ["docker://nvcr.io/nvidia/pytorch:25.01-py3"]


def test_image_list(tmp_path, monkeypatch):
    for ref in ("ubuntu:22.04", "pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime", "nvcr.io/nvidia/pytorch:25.01-py3"):
        assert gw.cached_ref(rimg.source(ref)[1]) == ref  # the reverse of rimg's cache names
    for d in ("common", "cache", "ann"):
        (tmp_path / "images" / d).mkdir(parents=True)
    (tmp_path / "images" / "common" / "sim-base-v1.sif").write_bytes(b"x")
    (tmp_path / "images" / "cache" / "docker.io_library_ubuntu_22.04.sif").write_bytes(b"x")
    (tmp_path / "images" / "cache" / ".docker.io_library_ubuntu_22.04.sif.lock").write_bytes(b"")
    (tmp_path / "images" / "ann" / "mine.sif").write_bytes(b"xx")
    (tmp_path / "images" / "ann" / "old-path.sif").symlink_to("../common/sim-base-v1.sif")
    deffile = "org.label-schema.usage.singularity.deffile."
    labels = {
        "sim-base-v1.sif": {deffile + "from": "/scratch/images/docker.io_library_ubuntu_22.04.sif"},
        "docker.io_library_ubuntu_22.04.sif": {deffile + "bootstrap": "docker"},
        "mine.sif": {
            "Description": "ann 的训练环境",
            "org.opencontainers.image.base.name": f"{rimg.MIRROR}/library/ubuntu:22.04",
        },
    }
    calls = []

    def inspect(cmd, **kw):
        calls.append(cmd[-1])
        out = {"data": {"attributes": {"labels": labels[Path(cmd[-1]).name], "helpfile": ""}}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    catalog = tmp_path / "images.json"
    catalog.write_text(json.dumps({"ubuntu:22.04": {"use": "底镜像", "warn": "旧"}}))
    monkeypatch.setattr(gw, "SHARED", tmp_path)
    monkeypatch.setattr(gw, "CATALOG", catalog)
    monkeypatch.setattr(gw, "_labels", {})
    monkeypatch.setattr(gw.subprocess, "run", inspect)
    got = {i["image"]: i for i in gw.image_list()}
    assert set(got) == {"ubuntu:22.04", "/shared/images/common/sim-base-v1.sif", "/shared/images/ann/mine.sif"}
    ubuntu, common, mine = (
        got["ubuntu:22.04"],
        got["/shared/images/common/sim-base-v1.sif"],
        got["/shared/images/ann/mine.sif"],
    )
    assert (ubuntu["kind"], ubuntu["base"], ubuntu["use"], ubuntu["warn"], ubuntu["use_from"]) == (
        "cache",
        None,
        "底镜像",
        "旧",
        "catalog",
    )
    assert common["base"] == "ubuntu:22.04" and common["use"] is None
    assert (mine["owner"], mine["use"], mine["use_from"], mine["base"]) == (
        "ann",
        "ann 的训练环境",
        "label",
        "ubuntu:22.04",
    )
    gw.image_list()
    assert len(calls) == 3  # inspected once per unchanged file


def touch(p, age_days=0, data=b"x"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    t = time.time() - age_days * st.DAY
    os.utime(p, (t, t))
    return p


def test_storage_expire(tmp_path):
    root, outside = tmp_path / "tmp", tmp_path / "outside"
    old, new = touch(root / "ann" / "run" / "a.bin", 30), touch(root / "ann" / "b.bin", -3)
    assert st.expire(root, 7, time.time()) == 0 and old.exists()  # unpacked just now: old mtime, fresh ctime
    later = time.time() + 8 * st.DAY  # ctime cannot be set back, so move the clock instead
    precious = touch(outside / "keep.bin", 30)
    (root / "ann" / "link").symlink_to(outside)
    assert st.expire(root, 7, later, keep_uids={os.getuid()}) == 0 and old.exists()
    st.expire(root, 7, later, keep_top=True)
    assert not old.exists() and new.exists() and precious.exists()
    assert not (root / "ann" / "run").exists() and not (root / "ann" / "link").is_symlink() and (root / "ann").is_dir()
    assert st.expire(tmp_path / "missing", 7, later) == 0


def test_storage_images(tmp_path):
    used, idle = touch(tmp_path / "a.sif", 40), touch(tmp_path / "b.sif", 40)
    touch(tmp_path / ".a.sif.lock", 2, b"")
    touch(tmp_path / ".b.sif.lock", 40, b"")
    half = touch(tmp_path / ".c.sif.123.tmp", 2)
    assert st.expire_images(tmp_path, 30, time.time()) == 2
    assert used.exists() and not idle.exists() and not (tmp_path / ".b.sif.lock").exists() and not half.exists()
    lock = touch(tmp_path / ".a.sif.lock", 40, b"")
    os.close(rimg.stamp(lock))  # a use moves the lock's mtime to now
    assert time.time() - lock.stat().st_mtime < 60


def test_storage_quota(tmp_path):
    for u in ("ann", "bob", "cat"):
        (tmp_path / "home" / u).mkdir(parents=True)
    sizes = {"home/ann": 160, "images/ann": 10, "home/bob": 500, "home/cat": 100}
    size = lambda p: sizes.get(p.relative_to(tmp_path).as_posix(), 0) * st.GB  # noqa: E731
    now = time.time()
    users = st.check_quota(tmp_path, now, {"cat": [50, 400]}, {}, size)
    ann, bob, cat = users["ann"], users["bob"], users["cat"]
    assert ann["total"] == 170 * st.GB and ann["over_since"] == now and ann["blocked"] is None
    assert "超过软限 100 GB" in ann["warning"] and "硬限 200 GB" in ann["warning"]
    assert bob["blocked"].startswith("超过硬限") and bob["warning"] is None
    assert cat["soft"] == 50 * st.GB and cat["over_since"] == now and cat["warning"]
    later = now + (st.GRACE_DAYS + 1) * st.DAY
    users = st.check_quota(tmp_path, later, {}, users, size)
    assert users["ann"]["over_since"] == now and users["ann"]["blocked"].startswith("超过软限")
    assert users["ann"]["warning"] is None
    assert users["cat"]["over_since"] is None and users["cat"]["warning"] is None  # back under the default 100 GB
    assert "ann" in st.report(users, shutil.disk_usage(tmp_path), later)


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


def test_batch_step_gets_the_jobs_cpus(monkeypatch):
    monkeypatch.setattr(rj, "spec", lambda: {"user": "demo"})
    monkeypatch.delenv("SLURM_CPUS_PER_TASK", raising=False)
    for k, v in {"SLURM_JOB_ID": "7", "SLURM_JOB_NODELIST": "n[1-2]", "SLURM_JOB_CPUS_PER_NODE": "240(x2)"}.items():
        monkeypatch.setenv(k, v)
    argv = []
    monkeypatch.setattr(rj.os, "execvp", lambda f, a: argv.extend(a))
    rj.cmd_batch(None)
    assert "--cpus-per-task=240" in argv


def test_obsutil_retries_a_users_first_run(tmp_path, monkeypatch):
    monkeypatch.setattr(rj, "private_obs_dir", lambda: tmp_path)
    runs = []

    def run(cmd, **_):
        runs.append(cmd)
        if len(runs) == 1:
            return subprocess.CompletedProcess(cmd, 3, "Warn: Please set ak, sk and endpoint in the config", "")
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    monkeypatch.setattr(rj.subprocess, "run", run)
    assert rj.obsutil("ls", "obs://b/x/") == "ok" and len(runs) == 2


def test_submit_rejects_unexpanded_variables():
    a = type("A", (), {"command": ["torchrun", "--node_rank=$RANK", "train.py"]})
    with pytest.raises(SystemExit, match="single-quoted"):
        cli.cmd_submit(a)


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


def test_normal_qos_gpu_cap_is_32_and_debug_stays_at_4():
    deploy = (HERE / "deploy" / "deploy.sh").read_text()
    assert "gres/gpu=-1" not in deploy and "gres/gpu=16" not in deploy
    assert deploy.count("MaxTRESPerUser=gres/gpu=32") == 2
    assert deploy.count("MaxTRESPerUser=gres/gpu=4") == 2
    assert "MaxJobsPerUser=50" in deploy
    skill = (HERE / "SKILL.md").read_text()
    assert "每人同时最多 32 卡" in skill and "每人最多 4 卡" in skill
    assert "每人同时最多 16 卡" not in skill and "不按人限卡数" not in skill
    ops = (HERE / "OPS_SKILL.md").read_text()
    assert "gres/gpu=32" in ops and "每人 4 卡" in ops and "QOSMaxGRESPerUser" in ops
    assert "gres/gpu=-1" not in ops and "gres/gpu=16" not in ops and "normal 16" not in ops
    page = (HERE / "panel" / "slurm.html").read_text()
    assert "每人 32 卡" in page and "每人 4 卡" in page
    assert "每人 16 卡" not in page and "不按人限卡数" not in page
    assert 'QOSMaxGRESPerUser: "已用满每人 GPU 上限（gpu 32 张，debug 4 张）"' in page


def test_pack_code_honors_gitignore(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("out/\n")
    (tmp_path / "train.py").write_text("print(1)\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "big.bin").write_bytes(b"0" * 10)
    data, n = cli.pack_code(tmp_path)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        assert sorted(tar.getnames()) == [".gitignore", "train.py"] and n == 2
