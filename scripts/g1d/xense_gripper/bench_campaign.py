"""Build the Aurora expert collection matrix from per-case evidence receipts."""

import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re

from env.robot_manager.aurora_contract import CHANNELS, MAX_OPENING_M
from scripts.g1d.five_scene_tasks import SCENES, TASKS

MODEL = "g1d_aurora_lite_ws"
ROOT = Path(__file__).resolve().parents[3]


def progress(run):
    cases = []
    rounds = run / "platform_aurora_collections.json"
    collections = {row["task"]: row["id"] for row in json.loads(rounds.read_text())} if rounds.exists() else {}
    for scene, (registration, label) in SCENES.items():
        for task in (*TASKS, "g1d_fold_towel_twice"):
            identifier = "__".join((MODEL, scene, task))
            directory = run / "cases" / identifier
            row = dict(
                id=identifier,
                embodiment=MODEL,
                scene=registration,
                scene_name=label,
                env_cfg=scene,
                task=task,
                source="expert",
                split="train",
                action_dimension=16,
                status="adapter_in_progress",
                frames=0,
                native_task_success=None,
                native_physics_validated=None,
                standard_qa_passed=None,
                tactile_frames=0,
                tactile_validated=False,
                media=[],
            )
            row["collection_round"] = collections.get(task)
            receipt = directory / "evidence.json"
            if receipt.exists():
                evidence = json.loads(receipt.read_text())
                if evidence["id"] != identifier:
                    raise ValueError("Evidence belongs to another task/scene")
                selected = evidence.get("attempt")
                recording_directory = directory
                if selected is not None:
                    if not isinstance(selected, str) or not re.fullmatch(r"[a-z0-9_]+", selected):
                        raise ValueError("Invalid Aurora recording attempt")
                    recording_directory = directory / "attempts" / selected
                    row["attempt"] = selected
                for key in (
                    "status",
                    "frames",
                    "native_task_success",
                    "native_physics_validated",
                    "standard_qa_passed",
                    "media",
                    "error",
                    "last_phase",
                ):
                    if key in evidence:
                        row[key] = evidence[key]
                schema_path = recording_directory / "recording/scene_schema.json"
                if schema_path.exists():
                    schema = json.loads(schema_path.read_text())
                    row["model_version"] = schema.get("model_version")
                    row["urdf_sha256"] = schema.get("urdf_sha256")
                    snapshot = recording_directory / "source_asset" / (MODEL + ".urdf")
                    row["model_source_verified"] = snapshot.exists()
                    if snapshot.exists() and hashlib.sha256(snapshot.read_bytes()).hexdigest() != row["urdf_sha256"]:
                        raise ValueError("Executed model differs from its frozen URDF snapshot")
                tactile = recording_directory / "tactile/report.json"
                frames = recording_directory / "recording/frames.jsonl"
                if tactile.exists() and frames.exists():
                    report = json.loads(tactile.read_text())
                    matched = report["source_frames_sha256"] == hashlib.sha256(frames.read_bytes()).hexdigest()
                    with frames.open() as stream:
                        count = sum(1 for _ in stream)
                    row["tactile_validated"] = bool(
                        matched
                        and report["status"] == "completed"
                        and report["all_outputs_finite"]
                        and report["frames"] == count == row["frames"]
                        and count > 0
                        and report["channels"] == list(CHANNELS)
                    )
                    row["tactile_frames"] = report["frames"] if row["tactile_validated"] else 0
            cases.append(row)
    asset = ROOT / "real2sim/robot" / MODEL
    return dict(
        schema="roborsr_aurora_experts.v1",
        updated_at=datetime.now(UTC).isoformat(),
        embodiment=MODEL,
        model_version=json.loads((asset / "model_contract.json").read_text()).get("model_version"),
        urdf_sha256=hashlib.sha256((asset / (MODEL + ".urdf")).read_bytes()).hexdigest(),
        physics_contract_sha256=hashlib.sha256((asset / "physics_contract.json").read_bytes()).hexdigest(),
        split="train",
        source="expert",
        cases=cases,
        tactile_contract=dict(
            channels=list(CHANNELS),
            opening_m=[0, MAX_OPENING_M],
            source="simulation",
            hardware_connected=False,
            force_feedback_to_physics=False,
            frame_association="pre-action frame_id and simulation_time_s",
            missing_frames="error",
            real_sensor_calibration_validated=False,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.out.with_suffix(".tmp")
    temporary.write_text(json.dumps(progress(args.run), ensure_ascii=False, indent=2) + "\n")
    temporary.replace(args.out)


if __name__ == "__main__":
    main()
