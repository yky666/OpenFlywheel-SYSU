"""Fail when files added or changed since BASE_REF are archives or large blobs outside Git LFS.

Archives (deliveries, toolkits, data dumps) go to a GitHub Release listed in real2sim/ARCHIVES.md; unpack what the
repository uses. Meshes, USD and images go through LFS (.gitattributes).

    python scripts/internal/check_large_files.py [BASE_REF]   # default origin/main
"""

from pathlib import Path
import subprocess
import sys

ARCHIVES = (".zip", ".tar", ".gz", ".tgz", ".7z", ".rar", ".xz", ".bz2")
MAX_BYTES = 10 * 2**20


def git(*args, stdin=None):
    return subprocess.run(["git", *args], input=stdin, capture_output=True, text=True, check=True).stdout


def main(base="origin/main"):
    paths = [p for p in git("diff", "--name-only", "-z", "--diff-filter=ACMR", base).split("\0") if p]
    fields = git("check-attr", "-z", "--stdin", "filter", stdin="\0".join(paths)).split("\0")
    lfs = {path for path, _, value in zip(fields[::3], fields[1::3], fields[2::3]) if value == "lfs"}
    errors = []
    for path in paths:
        if path.lower().endswith(ARCHIVES):
            errors.append(f"{path}: archive; upload it to a GitHub Release and list it in real2sim/ARCHIVES.md")
        elif path not in lfs and Path(path).stat().st_size > MAX_BYTES:
            errors.append(f"{path}: over {MAX_BYTES >> 20} MB outside Git LFS; add an LFS rule in .gitattributes")
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
