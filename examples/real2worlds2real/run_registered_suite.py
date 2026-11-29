"""Run/audit the registered-room cup experts without disturbing foreign GPU jobs."""

import argparse
import hashlib
import html
import json
import os
import shutil
from pathlib import Path
import subprocess
import time


def dump(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def alive(case):
    pid = case.get("pid")
    if not pid:
        return False
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
        return str(case["run"]).encode() in cmd
    except OSError:
        return False


def gallery(root, cases):
    cards = []
    for c in cases:
        if c["status"] != "passed":
            continue
        name = html.escape(c["scene"] + " / " + c["variant"])
        relative = Path(c["run"]).name
        cards.append(
            f'<section><h2>{name}</h2><video controls preload="metadata" src="{relative}/video.mp4"></video><p>Native full task,1x, overview + contact camera</p><a href="{relative}/independent_audit.json">Task audit</a> · <a href="{relative}/contact_quality.json">Contact audit</a></section>'
        )
    (root / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>G1-D five registered scenes: cup nesting</title><style>body{background:#f5f5f2;font:16px system-ui;margin:24px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(560px,1fr));gap:20px}section{background:white;padding:16px;border:1px solid #ddd;border-radius:10px}video{width:100%}h1{font-size:26px}h2{font-size:18px}</style><h1>G1-D / Dex1-1 &amp; Aurora Lite V7 — five registered scenes</h1><p>Complete native episodes; videos retain original simulation time.</p><main>'
        + "".join(cards)
        + "</main>"
    )


def validate(case, python, source):
    run = Path(case["run"])
    for name in ["audit_g1d_nest.py", "audit_aurora_contacts.py"]:
        subprocess.run([str(python), str(source / name), str(run)], check=True)
    scene = json.loads((run / "scene_binding.json").read_text())
    binding = json.loads((run / "asset_binding.json").read_text())
    assert scene["synthetic_support_added"] is False and scene["native_collision_paths"]
    assert binding["scene"] == case["scene"] and binding["dual_view"]
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(run / "complete.mp4"),
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(run / "video.mp4"),
        ],
        check=True,
    )
    frames = int(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=nb_read_frames",
                "-of",
                "csv=p=0",
                str(run / "video.mp4"),
            ],
            text=True,
        ).strip()
    )
    assert frames == json.loads((run / "result.json").read_text())["controls"]
    case["video_sha256"] = hashlib.sha256((run / "video.mp4").read_bytes()).hexdigest()
    case["audit"] = json.loads((run / "independent_audit.json").read_text())
    case["contacts"] = json.loads((run / "contact_quality.json").read_text())
    case["status"] = "passed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--platform-root", type=Path, required=True)
    parser.add_argument("--source-dir", type=Path, default=Path(__file__).parent)
    parser.add_argument("--asset", type=Path, required=True)
    parser.add_argument("--gpus", default="0,1")
    parser.add_argument("--max-per-gpu", type=int, default=2)
    parser.add_argument("--minimum-free-mib", type=int, default=8500)
    args = parser.parse_args()
    if args.plan:
        root = args.plan.parent
        cases = json.loads(args.plan.read_text())
    else:
        if args.output_dir is None or args.output_dir.exists():
            raise ValueError(
                "Provide a fresh --output-dir or an existing --plan to resume"
            )
        root = args.output_dir.resolve()
        root.mkdir(parents=True)
        snapshot = root / "source"
        snapshot.mkdir()
        for path in list(args.source_dir.glob("*.py")) + [
            args.source_dir / "registered_scenes.json"
        ]:
            shutil.copy2(path, snapshot / path.name)
        if (args.source_dir / "scene_inputs").exists():
            shutil.copytree(args.source_dir / "scene_inputs", snapshot / "scene_inputs")
        args.source_dir = snapshot
        cases = [
            dict(
                scene=scene,
                variant=variant,
                run=str(root / (scene + "_" + variant)),
                source=str(snapshot),
                status="pending",
            )
            for scene in ["office", "counter", "shanghai", "school", "shenzhen"]
            for variant in ["dex1", "aurora"]
        ]
        dump(root / "plan.json", cases)
    python = args.platform_root / "envs/RoboDojo/bin/python"
    gpus = args.gpus.split(",")
    while any(c["status"] in ["pending", "running"] for c in cases):
        for case in cases:
            if case["status"] != "running":
                continue
            run = Path(case["run"])
            if (run / "asset_binding.json").exists():
                try:
                    validate(case, python, args.source_dir)
                    print("PASSED", case["scene"], case["variant"], flush=True)
                except Exception as exc:
                    case.update(status="failed", error=repr(exc))
                    print(
                        "FAILED", case["scene"], case["variant"], repr(exc), flush=True
                    )
            elif not alive(case):
                case.update(
                    status="failed",
                    error="Process ended before complete native evidence",
                )
        # Retry a superseded controller once with the latest frozen source.
        # Preserve the old run and count its PID until it has really exited.
        for case in cases:
            if (
                case["status"] == "failed"
                and Path(case.get("source", "")) != args.source_dir
                and not case.get("retried_latest")
            ):
                previous = dict(case)
                previous.pop("previous_attempts", None)
                history = case.setdefault("previous_attempts", [])
                history.append(previous)
                new_run = root / (
                    case["scene"]
                    + "_"
                    + case["variant"]
                    + "_"
                    + args.source_dir.name.replace("source_", "")
                )
                if not new_run.exists():
                    case.update(
                        status="pending",
                        run=str(new_run),
                        source=str(args.source_dir),
                        retried_latest=True,
                    )
                    case.pop("pid", None)
                    case.pop("error", None)
                    print("RETRY_LATEST", case["scene"], case["variant"], flush=True)
        free = {}
        output = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=index,memory.free",
                "--format=csv,noheader,nounits",
            ],
            text=True,
        )
        for line in output.splitlines():
            i, memory = line.split(",")
            free[i.strip()] = int(memory.strip())
        for gpu in gpus:
            count = sum(
                str(c.get("gpu")) == gpu and alive(c)
                for c in cases
                + [old for c in cases for old in c.get("previous_attempts", [])]
            )
            if count >= args.max_per_gpu or free[gpu] < args.minimum_free_mib:
                continue
            case = next((c for c in cases if c["status"] == "pending"), None)
            if case is None:
                break
            run = Path(case["run"])
            if run.exists():
                raise RuntimeError(
                    "Refusing to overwrite existing episode: " + str(run)
                )
            env = dict(
                os.environ,
                R2W_GPU_INDEX=gpu,
                OMNI_KIT_ACCEPT_EULA="YES",
                OPENBLAS_NUM_THREADS="1",
                OMP_NUM_THREADS="1",
                TMPDIR=str(root),
            )
            env.pop("CUDA_VISIBLE_DEVICES", None)
            robot = "g1d" if case["variant"] == "dex1" else "g1d_aurora_lite_ws"
            command = [
                str(python),
                "-u",
                str(args.source_dir / "g1d_nest.py"),
                "--output",
                str(run),
                "--asset",
                str(args.asset),
                "--robot-root",
                str(args.platform_root / "shared-assets/Assets/Robots" / robot),
                "--robot-variant",
                case["variant"],
                "--scene",
                case["scene"],
                "--capture",
                "--dual-view",
                "--render-stride",
                "8",
            ]
            with run.with_suffix(".log").open("w") as stream:
                proc = subprocess.Popen(
                    command,
                    env=env,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            case.update(
                status="running", pid=proc.pid, gpu=gpu, source=str(args.source_dir)
            )
            print("STARTED", case["scene"], case["variant"], gpu, proc.pid, flush=True)
        dump(root / "suite_state.json", cases)
        gallery(root, cases)
        time.sleep(3)
    dump(root / "suite_state.json", cases)
    gallery(root, cases)
    print(
        "SUITE_FINISHED",
        sum(c["status"] == "passed" for c in cases),
        len(cases),
        flush=True,
    )


if __name__ == "__main__":
    main()
