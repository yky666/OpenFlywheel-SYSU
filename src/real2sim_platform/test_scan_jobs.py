import threading
import unittest

from scan_jobs import ScanJobs


class ScanJobsTest(unittest.TestCase):
    def test_start_is_nonblocking_and_concurrent_requests_coalesce(self):
        entered, release = threading.Event(), threading.Event()
        calls = []

        def scan():
            calls.append(1)
            entered.set()
            self.assertTrue(release.wait(2))
            return {"task": 4}

        jobs = ScanJobs(scan)
        self.assertTrue(jobs.start())
        self.assertTrue(entered.wait(1))
        self.assertFalse(jobs.start())
        self.assertTrue(jobs.status()["running"])
        release.set()
        jobs.thread.join(2)
        self.assertEqual(jobs.status(), dict(running=False, result={"task": 4}, error=None))
        self.assertEqual(len(calls), 1)

    def test_scan_error_is_reported_and_retry_is_possible(self):
        def fail():
            raise OSError("fixture NFS failure")

        jobs = ScanJobs(fail)
        jobs.start()
        jobs.thread.join(2)
        self.assertFalse(jobs.status()["running"])
        self.assertIn("fixture NFS failure", jobs.status()["error"])
        jobs.scan = lambda: {"object": 2}
        self.assertTrue(jobs.start())
        jobs.thread.join(2)
        self.assertIsNone(jobs.status()["error"])
        self.assertEqual(jobs.status()["result"], {"object": 2})


if __name__ == "__main__":
    unittest.main()
