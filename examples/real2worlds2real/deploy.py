"""Install the pinned upstream commands without copying its large robot library."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import urllib.request

REVISION = "16f23f194c400220c5907fc5b446606676bd5fbf"
REPOSITORY = "https://github.com/real2worlds2real/real2worlds2real"
ASSET_SHA256 = "294dadf77899ab9cbb72e1db4ef501d090d3b2bb217f3a635130f87709c080c8"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--dependency-python", type=Path, required=True)
    parser.add_argument("--dependency-site", type=Path, action="append", required=True)
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    source = root / "upstream"
    if source.exists():
        raise SystemExit("Use a fresh root; existing source snapshots are preserved")
    root.mkdir(parents=True, exist_ok=True)
    source.mkdir()
    files = []
    with urllib.request.urlopen(
        f"https://codeload.github.com/real2worlds2real/real2worlds2real/tar.gz/{REVISION}",
        timeout=120,
    ) as response:
        with tarfile.open(fileobj=response, mode="r|gz") as archive:
            for member in archive:
                parts = Path(member.name).parts[1:]
                if not parts or not member.isfile():
                    continue
                relative = Path(*parts)
                name = relative.as_posix()
                keep = (
                    name.endswith(
                        (".py", ".toml", ".json", ".md", ".sh", ".txt", ".yaml", ".yml")
                    )
                    or name == "LICENSE"
                    or name.startswith("bin/")
                )
                if not keep or name.startswith(
                    ("real2sim/assets/", "examples/titanic/")
                ):
                    continue
                target = (source / relative).resolve()
                if not target.is_relative_to(source):
                    raise ValueError("Archive path escapes source directory")
                data = archive.extractfile(member).read()
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                files.append({"path": name, "sha256": hashlib.sha256(data).hexdigest()})
    subprocess.run(
        [
            str(args.dependency_python),
            "-m",
            "venv",
            "--system-site-packages",
            "--without-pip",
            str(root / "venv"),
        ],
        check=True,
    )
    site = next((root / "venv/lib").glob("python*/site-packages"))
    (site / "readonly_dependencies.pth").write_text(
        "".join(str(p.resolve()) + "\n" for p in args.dependency_site)
    )
    subprocess.run(
        [
            str(args.dependency_python),
            "-m",
            "pip",
            "--python",
            str(root / "venv/bin/python"),
            "install",
            "--no-cache-dir",
            "--no-deps",
            "--no-build-isolation",
            *[
                str(source / p)
                for p in ("real2sim", "policy_development", "end_to_end")
            ],
        ],
        check=True,
    )
    asset_dir = root / "assets"
    asset_dir.mkdir(exist_ok=True)
    with urllib.request.urlopen(
        f"https://raw.githubusercontent.com/real2worlds2real/real2worlds2real/{REVISION}/examples/assets/nesting-cups.usdz",
        timeout=60,
    ) as response:
        asset_bytes = response.read()
    if hashlib.sha256(asset_bytes).hexdigest() != ASSET_SHA256:
        raise ValueError("Upstream example asset hash mismatch")
    (asset_dir / "nesting-cups.usdz").write_bytes(asset_bytes)
    results = []
    for command in (
        ("real2sim-harness", "--help"),
        ("calibrated-scene-reconstruction", "--help"),
        ("astra-station", "--help"),
        ("astra-e2e", "schemas"),
    ):
        result = subprocess.run(
            [str(root / "venv/bin" / command[0]), *command[1:]],
            cwd=source,
            capture_output=True,
            text=True,
        )
        (root / (command[0] + ".log")).write_text(result.stdout + result.stderr)
        results.append({"command": command, "exit_code": result.returncode})
    (root / "deployment.json").write_text(
        json.dumps(
            {
                "repository": REPOSITORY,
                "revision": REVISION,
                "source_only": True,
                "files": files,
                "checks": results,
                "native_task_success": False,
            },
            indent=2,
        )
    )
    if any(item["exit_code"] for item in results):
        raise SystemExit("One or more command smoke checks failed; see logs")


if __name__ == "__main__":
    main()
