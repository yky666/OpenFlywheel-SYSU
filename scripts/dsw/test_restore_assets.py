"""A same-size corrupt file must not be accepted as a restored release."""

import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

SCRIPT = Path(__file__).with_name("restore_assets.py")


def test_restore_checks_existing_files_and_rejects_corrupt_blobs(tmp_path):
    store, dest = tmp_path / "store", tmp_path / "mirror"
    data = b"good"
    sha = hashlib.sha256(data).hexdigest()
    blob = store / "blobs" / sha[:2] / sha
    blob.parent.mkdir(parents=True)
    blob.write_bytes(data)
    (store / "releases").mkdir()
    doc = {"at": "test", "files": {"Assets/model.bin": [sha, len(data)]}, "links": {}}
    (store / "releases/1.json.gz").write_bytes(gzip.compress(json.dumps(doc).encode()))
    target = dest / "Assets/model.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"oops")
    cmd = [sys.executable, str(SCRIPT), "--store", str(store), "--dest", str(dest)]
    subprocess.run(cmd, check=True, capture_output=True)
    assert target.read_bytes() == data
    target.write_bytes(b"oops")
    blob.write_bytes(b"bad!")
    result = subprocess.run(cmd, capture_output=True)
    assert result.returncode != 0
    assert target.read_bytes() == b"oops"
    assert b"content mismatch" in result.stderr
