"""A platform restart must not terminate the experiment progress publisher."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.dexhands.bench import campaign


class PublisherRecovery(unittest.TestCase):
    def test_publish_failure_is_retried(self):
        snapshots = [
            {"cases": [{"id": "test", "status": "waiting_idle_gpu", "media": []}]},
            {"cases": [{"id": "test", "status": "executed", "media": []}]},
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(campaign, "RUN", root), patch.object(campaign, "refresh", side_effect=snapshots):
                with patch.object(
                    campaign.subprocess,
                    "run",
                    side_effect=[SimpleNamespace(returncode=1), SimpleNamespace(returncode=0)],
                ) as publish:
                    with patch.object(campaign.time, "sleep") as sleep:
                        campaign.watch()
            self.assertEqual(publish.call_count, 2)
            sleep.assert_called_once_with(60)
            status = json.loads((root / "publication_status.json").read_text())
            self.assertFalse(status["retry_pending"])


if __name__ == "__main__":
    unittest.main()
