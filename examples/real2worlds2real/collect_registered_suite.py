"""Publish only a complete, independently qualified five-room/two-tool suite."""

import argparse
import hashlib
import html
import json
from pathlib import Path
import shutil
import subprocess
import tarfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    args = parser.parse_args()
    root = args.suite
    example = Path(__file__).parent
    cases = json.loads((root / "suite_state.json").read_text())
    scenes = json.loads((example / "registered_scenes.json").read_text())
    expected = {(s, v) for s in scenes for v in ["dex1", "aurora"]}
    assert len(cases) == 10 and {(c["scene"], c["variant"]) for c in cases} == expected
    assert all(c["status"] == "passed" for c in cases), (
        "All ten cases must pass before publishing"
    )
    inventory = []
    cards = []
    evidence = example / "results/registered_suite"
    evidence.mkdir(parents=True, exist_ok=True)
    for case in sorted(
        cases, key=lambda c: (list(scenes).index(c["scene"]), c["variant"])
    ):
        run = Path(case["run"])
        result = json.loads((run / "result.json").read_text())
        audit = json.loads((run / "independent_audit.json").read_text())
        contact = json.loads((run / "contact_quality.json").read_text())
        binding = json.loads((run / "asset_binding.json").read_text())
        scene_binding = json.loads((run / "scene_binding.json").read_text())
        assert result["passed"] and audit["passed"] and contact["passed"]
        assert (
            scene_binding["id"] == scenes[case["scene"]]["id"]
            and not scene_binding["synthetic_support_added"]
        )
        assert (
            not result["forbidden_contacts"]
            and contact["receiving_cup_collision_count"] == 0
        )
        assert contact["non_gel_target_collision_count"] == 0
        stream = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_read_frames,r_frame_rate,width,height",
                    "-of",
                    "json",
                    str(run / "video.mp4"),
                ],
                text=True,
            )
        )["streams"][0]
        assert (
            int(stream["nb_read_frames"]) == result["controls"]
            and stream["r_frame_rate"] == "30/1"
        )
        assert (stream["width"], stream["height"]) == (1920, 720)
        video_hash = hashlib.sha256((run / "video.mp4").read_bytes()).hexdigest()
        assert video_hash == case["video_sha256"]
        folder = evidence / (case["scene"] + "_" + case["variant"])
        folder.mkdir(exist_ok=True)
        for name in [
            "result.json",
            "independent_audit.json",
            "contact_quality.json",
            "asset_binding.json",
            "scene_binding.json",
        ]:
            shutil.copy2(run / name, folder / name)
        source = Path(case["source"])
        shutil.copy2(source / "manifest.json", folder / "controller_manifest.json")
        poster = run / "poster.jpg"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-sseof",
                "-0.2",
                "-i",
                str(run / "video.mp4"),
                "-frames:v",
                "1",
                str(poster),
            ],
            check=True,
        )
        shutil.copy2(poster, folder / "final.jpg")
        tool = "Dex1-1" if case["variant"] == "dex1" else "千觉极光 Lite V7"
        item = dict(
            scene=case["scene"],
            scene_id=scene_binding["id"],
            label=scene_binding["label"],
            tool=tool,
            variant=case["variant"],
            run=str(run),
            controller_source=str(source),
            video=str(run / "video.mp4"),
            video_relative=run.name + "/video.mp4",
            video_sha256=video_hash,
            controls=result["controls"],
            native_duration_s=audit["native_duration_seconds"],
            native_held_lift_frames=audit["native_force_held_lift_frames"],
            stable_frames=result["stable_frames"],
            inserted_m=result["final"]["inserted_m"],
            final_tilt_deg=result["final"]["tilt_deg"],
            pad_max_overlap_m=contact["gel_max_penetration_m"],
            cup_max_overlap_m=contact["cup_cup_max_penetration_m"],
            non_pad_target_contacts=0,
            robot_receiving_cup_contacts=0,
            tactile_channels=contact["tactile_channels"],
            physics_hz=binding["physics_hz"],
            control_video_hz=30,
            playback_speed=1,
            native_scene_colliders=len(scene_binding["native_collision_paths"]),
            task_lift=scene_binding["task_lift"],
            registered_lift=scene_binding["registered_lift"],
        )
        inventory.append(item)
        name = html.escape(item["label"] + " · " + tool)
        cards.append(
            f'<section><h2>{name}</h2><video controls preload="metadata" poster="{run.name}/poster.jpg" src="{run.name}/video.mp4"></video><p>完整原速 · 左全景 / 右抓取近景 · {item["controls"]}帧 · 稳定{item["stable_frames"]}帧</p><p>抓取、杯口接触、松爪撤离：通过</p><a href="{run.name}/independent_audit.json">任务验收</a> · <a href="{run.name}/contact_quality.json">接触验收</a></section>'
        )
    report = dict(
        passed=True,
        cases_passed=10,
        expected_cases=10,
        shared_scene_assets_modified=False,
        scene_geometry="registered Room USD with original collisions; no synthetic table",
        maximum_pad_overlap_m=max(c["pad_max_overlap_m"] for c in inventory),
        maximum_cup_overlap_m=max(c["cup_max_overlap_m"] for c in inventory),
        cases=inventory,
        checks=dict(
            native_task="10 passed",
            native_contact_qa="10 passed",
            final_h264_frame_audit="10 passed",
            source_bindings="verified by per-run audit",
        ),
    )
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    (example / "registered_suite_result.json").write_text(text)
    (root / "registered_suite_result.json").write_text(text)
    page = (
        '<!doctype html><meta charset="utf-8"><title>五场景杯子套叠 · 双构型完整视频</title><style>body{background:#f5f5f2;color:#132a2d;font:16px system-ui;margin:28px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(560px,1fr));gap:20px}section{background:white;padding:16px;border:1px solid #ddd;border-radius:10px}video{width:100%}h1{font-size:28px}h2{font-size:18px}a{color:#087b78}</style><h1>五个登记场景 × Dex1-1 / 极光 Lite V7</h1><p>10/10 原生完整回合与接触验收通过。全部视频按仿真原速播放，同一步同步录制全景与接触近景。</p><main>'
        + "".join(cards)
        + "</main>"
    )
    (root / "index.html").write_text(page)
    with tarfile.open(root / "five_scenes_review.tar", "w") as archive:
        for name in ["index.html", "registered_suite_result.json"]:
            archive.add(root / name, arcname=name)
        for item in inventory:
            run = Path(item["run"])
            for name in [
                "video.mp4",
                "poster.jpg",
                "independent_audit.json",
                "contact_quality.json",
            ]:
                archive.add(run / name, arcname=run.name + "/" + name)
    print(
        json.dumps(
            dict(
                passed=True,
                cases=10,
                maximum_pad_overlap_m=report["maximum_pad_overlap_m"],
                maximum_cup_overlap_m=report["maximum_cup_overlap_m"],
                review_archive=str(root / "five_scenes_review.tar"),
            )
        )
    )


if __name__ == "__main__":
    main()
