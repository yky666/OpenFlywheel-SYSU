"""Serialize inventory scans without blocking HTTP startup or rescan requests."""

import threading


class ScanJobs:
    def __init__(self, scan):
        self.scan = scan
        self.lock = threading.Lock()
        self.running = False
        self.result = None
        self.error = None
        self.thread = None

    def status(self):
        with self.lock:
            return dict(running=self.running, result=self.result, error=self.error)

    def start(self):
        with self.lock:
            if self.running:
                return False
            self.running, self.error = True, None
            self.thread = threading.Thread(target=self._run, name="inventory-scan", daemon=True)
            self.thread.start()
            return True

    def _run(self):
        try:
            result = self.scan()
        except Exception as exc:
            with self.lock:
                self.error = repr(exc)
                self.running = False
            print("Inventory scan failed: " + repr(exc), flush=True)
        else:
            with self.lock:
                self.result = result
                self.running = False
            print("scanned " + str(result), flush=True)
