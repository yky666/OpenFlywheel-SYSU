import subprocess

from scripts.internal.source_inventory import compare, installed_objects, inventory


def test_snapshot_comparison_preserves_local_only_and_modified_files():
    result = compare({"same": 1, "incoming": 2, "changed": 3}, {"same": 1, "local": 4, "changed": 5})
    assert result == dict(identical=["same"], upstream_only=["incoming"], local_only=["local"], divergent=["changed"])


def test_asset_inventory_never_counts_lfs_pointers_as_runtime_geometry(tmp_path):
    path = tmp_path / "Object/Real2Sim/Rigid/folder/00000"
    path.mkdir(parents=True)
    (path / "object.usdz").write_text("version https://git-lfs.github.com/spec/v1\noid sha256:fake\n")
    assert installed_objects(tmp_path)[0]["geometry"] == []
    (path / "object.usd").write_text("#usda 1.0\n")
    assert installed_objects(tmp_path)[0]["geometry"] == ["object.usd"]


def test_inventory_compares_pinned_git_trees_without_changing_checkout(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "-q")
    (tmp_path / "upstream.py").write_text("source = 1\n")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "upstream")
    upstream = git("rev-parse", "HEAD")
    (tmp_path / "private.py").write_text("source = 2\n")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "local")
    result = inventory(tmp_path, upstream, dict(local="HEAD"))
    assert result["comparisons"]["local"]["paths"]["local_only"] == ["private.py"]
    assert git("status", "--porcelain") == ""
