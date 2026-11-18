"""The datasets backend of BanzhiFlywheel, on the machine with the OSS mount (dsw-1), behind gateway.py; it also
serves the long-term asset library kept on that machine's NAS (asset_store.py, ASSET_STORE.md).

Answers the datasets routes (datasets.py) from where the data is: the inventory file and the scan summaries are read
live from the mount, and dataset admins' edits are kept in this service's own SQLite file. Like server.py behind the
gateway, it serves only requests whose identity the gateway signed with the shared secret; it listens on 127.0.0.1
and is reached through a reverse tunnel. Stdlib only: this directory alone is deployed (SPLIT.md).

Usage:
    python3 data_service.py --secret /root/r2s-data/gateway.secret --db /root/r2s-data/datasets.sqlite3 \
        --inventory /mnt/data/datasets/_stats/dataset_inventory.json --stats /mnt/data/datasets/_stats \
        --assets-root /mnt/workspace/r2s-assets --assets-archive /mnt/data/r2s-assets-backup
    python3 data_service.py --db ... --import-from platform.sqlite3   # once: the edits made on the old platform
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import asset_store
import core
import datasets
import qc_lerobot


class Handler(
    asset_store.AssetRoutes, datasets.DatasetRoutes, qc_lerobot.QCRoutes, core.Replies, BaseHTTPRequestHandler
):
    store, secret, assets, archive_to = None, None, None, None
    protocol_version = "HTTP/1.1"
    timeout = 60

    def parse_request(self):
        if not super().parse_request():
            return False
        self.user = core.verify_identity(self.secret, self.headers, self.command, self.path)
        if not self.user or self.user.get("system"):
            self.send_json({"error": "只接受网关签名的请求"}, 401, close=True)
            return False
        if refusal := core.key_refusal(self.user, self.command, urlparse(self.path).path):
            self.send_json({"error": refusal[1]}, refusal[0], close=True)
            return False
        return True

    def answer(self):
        if (self.command, self.path) == ("GET", "/api/_health"):
            return self.send_json({"ok": True, "service": "data"})
        if not (self.asset_route() or self.dataset_route() or self.qc_route()):
            self.send_error(404)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = answer


def import_edits(store, old_db):
    """Copy the dataset edits out of a platform database (server.py's --db) into this service's store."""
    rows = sqlite3.connect(old_db).execute("SELECT id, doc FROM items WHERE kind = 'dataset'").fetchall()
    with store.lock, store.db:
        store.db.executemany("INSERT OR REPLACE INTO items VALUES ('dataset', ?, ?)", rows)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--secret", type=Path, help="file with the secret shared with the gateway")
    parser.add_argument("--inventory", type=Path, help="dataset_inventory.json")
    parser.add_argument("--stats", type=Path, help="ds_scan.py output: <dataset>/summary.json")
    parser.add_argument("--import-from", type=Path, metavar="PLATFORM_DB", help="copy its dataset edits, then exit")
    parser.add_argument("--assets-root", type=Path, help="the asset library (asset_store.py), on the NAS")
    parser.add_argument("--assets-archive", type=Path, help="OSS folder each approval's new files are copied to")
    parser.add_argument("--qc-datasets-root", type=Path, help="ds_qc.py output containing _status/ and _qc/")
    args = parser.parse_args()
    store = core.Store(args.db)
    if args.import_from:
        return print(f"imported {import_edits(store, args.import_from)} dataset edit(s)")
    if not args.secret:
        parser.error("--secret is required to serve")
    Handler.store, Handler.secret = store, args.secret.read_bytes().strip()
    Handler.inventory, Handler.stats_dir = args.inventory, args.stats
    Handler.dqc = qc_lerobot.DatasetQC(args.qc_datasets_root) if args.qc_datasets_root else None
    if args.assets_root:
        Handler.assets, Handler.archive_to = asset_store.Store(args.assets_root), args.assets_archive
    print(f"datasets backend on http://{args.host}:{args.port}, assets: {args.assets_root}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
