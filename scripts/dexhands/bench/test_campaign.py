"""A platform restart must not terminate the experiment progress publisher."""

import ast
import hashlib
import inspect
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.dexhands.bench import campaign


class PublisherRecovery(unittest.TestCase):
    def test_recorded_camera_configuration_is_frozen(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            (run / "manifest.json").write_text(json.dumps({"cases": []}))
            with patch.object(campaign, "RUN", run):
                fingerprints = campaign.contract_fingerprints()
            camera = "env_cfg/camera/g1d_dexhands_camera.yml"
            self.assertEqual(fingerprints[camera], hashlib.sha256((campaign.ROOT / camera).read_bytes()).hexdigest())

    def test_bimanual_cap_cannot_dispatch_old_single_hand_search(self):
        with self.assertRaisesRegex(AssertionError, "bilateral entry"):
            campaign.preflight_case(dict(cap_bimanual_probe=True, expert_variant="prop_signed_frame_v1"))

    def test_user_release_excludes_gpu0_and_blocks_legacy_shared_launcher(self):
        from scripts.dexhands.bench import shared_gpu_once

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "gpu0_release_policy.json").write_text(
                json.dumps(dict(gpu0_enabled=False, allowed_gpus=[0, 1, 2, 3]))
            )
            with patch.object(campaign, "RUN", root):
                self.assertEqual(campaign.dispatch_gpus(), [1, 2, 3])
                with (
                    patch.object(shared_gpu_once.sys, "argv", ["shared_gpu_once.py", "--case", "fixture"]),
                    patch.object(campaign, "check_contract_receipt") as check,
                ):
                    with self.assertRaisesRegex(RuntimeError, "released by the user"):
                        shared_gpu_once.main()
                    check.assert_not_called()

    def test_scene_category_preserves_shenzhen_scene_number(self):
        self.assertEqual(campaign.room_category("real_scene5_shenzhen_lab"), "real_scene5")
        self.assertEqual(campaign.room_category("real_scene1_office"), "real_scene1")

    def test_policy_accepts_framework_keyword_arguments(self):
        tree = ast.parse((campaign.ROOT / "scripts/dexhands/bench/beans_demo.py").read_text())
        entry = next(
            node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "eval_one_episode"
        )
        namespace = {}
        exec(compile(ast.Module(body=[entry], type_ignores=[]), "policy-entry", "exec"), namespace)
        inspect.signature(namespace["eval_one_episode"]).bind(TASK_ENV=object(), model_client=None)

    def test_zero_exit_without_episode_is_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = {"id": "init-error", "embodiment": "g1d_wuji_hand2_2", "task": "test", "env_cfg": "test", "seed": 0}
            campaign.write_json(root / "manifest.json", {"cases": [case], "expert_sha256": {}})
            with (
                patch.object(campaign, "RUN", root),
                patch.object(campaign, "preflight_case"),
                patch.object(campaign, "check_contract_receipt"),
            ):
                with patch.object(campaign.subprocess, "check_output", return_value="test-commit"):
                    with patch.object(campaign.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
                        self.assertEqual(campaign.run_one(case["id"]), 2)
            execution = json.loads((root / "episodes/init-error/execution.json").read_text())
            self.assertEqual(execution["status"], "initialization_failed")
            self.assertFalse(execution["artifacts_complete"])

    def test_restart_skips_identical_media_but_same_case_revision_is_republished(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "run"
            source = root / "episodes/test"
            existing = base / "platform/state/output/roborsr_grasp_v4/episodes/test"
            for directory in [source, existing]:
                directory.mkdir(parents=True)
                (directory / "cam_head.mp4").write_bytes(b"old-failure")
            count = 0

            def refresh():
                nonlocal count
                count += 1
                if count == 2:
                    (source / "cam_head.mp4").write_bytes(b"new-attempt")
                return dict(
                    cases=[dict(id="test", status="waiting_idle_gpu" if count == 1 else "executed", media=["cam_head"])]
                )

            with patch.object(campaign, "BASE", base), patch.object(campaign, "RUN", root):
                with patch.object(campaign, "refresh", side_effect=refresh), patch.object(campaign.time, "sleep"):
                    with patch.object(
                        campaign.subprocess, "run", return_value=SimpleNamespace(returncode=0)
                    ) as publish:
                        campaign.watch()
            self.assertEqual(publish.call_count, 2)  # each snapshot and all changed media are published together
            self.assertEqual(
                (Path(publish.call_args_list[-1].args[0][2]) / "episodes/test/cam_head.mp4").read_bytes(),
                b"new-attempt",
            )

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


def test_school_layout_generation_uses_current_published_room():
    assert campaign.room_category("real_scene4_school") == "real_scene4_roborsr_current"
    assert campaign.room_category("real_scene1_office") == "real_scene1"
