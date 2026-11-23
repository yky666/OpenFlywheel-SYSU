"""Prepare and dispatch the registered three-hand, four-task, five-scene pilot."""

import argparse
import ast
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[3]
BASE = Path.home() / "BanzhiFlywheel-data"
RUN = BASE / "runs/roborsr-grasp-v4-20261114"
MODELS = ["g1d_wuji_hand2_2", "g1d_sharpa_wave", "g1d_wuji_hand2_1"]
TASKS = ["g1d_put_phone_into_the_box", "g1d_bimanual_unscrew", "g1d_pour_beans_cup_to_cup", "g1d_folder_return"]
SCENES = {
    "g1d": ("real_scene1_office", "深圳办公室", [0, -0.305, 0], [0, 0]),
    "g1d_counter": ("real_scene2_counter", "深圳茶水间", [-0.35, -0.32, 0], [0, -0.07]),
    "g1d_shenzhen_lab": ("real_scene5_shenzhen_lab", "深圳实验室", [0, -0.30, 0], [0, 0]),
    "g1d_lab": ("real_scene3_lab", "上海实验室", [0, -0.257, 0], [0, 0]),
    "g1d_school": ("real_scene4_school", "绿幕实验室", [0.0828, -0.302, 0], [0, -0.06]),
}


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def room_category(scene_id):
    if scene_id == "real_scene4_school":
        return "real_scene4_roborsr_current"
    return "_".join(scene_id.split("_")[:2])


def preflight_case(case):
    if case.get("expert_variant") == "wuji22_opposed_pinch_pour_v1":
        from scripts.dexhands.bench.wuji22_pinch_pour import exterior_cup_approach, validate_cup_closure_groups

        validate_cup_closure_groups(case)
        if case.get("require_exterior_cup_approach"):
            if case.get("archived_pour_prefix"):
                raise ValueError("Exterior cup trials require a fresh side approach")
            for side, label in [("left", "source_cup"), ("right", "target_cup")]:
                exterior_cup_approach(case["cup_pinch_frames"][label], side)
    if case.get("cap_bimanual_probe"):
        assert case.get("expert_variant") == "prop_pinch_probe_v1", "Bimanual cap probe requires its bilateral entry"
    if case.get("expert_variant") == "wuji22_unscrew_full_v1":
        assert case["embodiment"] == "g1d_wuji_hand2_2"
        assert case.get("runtime_task", case["task"]) == "g1d_bimanual_unscrew"
        assert case.get("screw_asset_label") == "bottle"
        assert not case.get("cap_stop_after_bottle_hold")
    config = yaml.safe_load((ROOT / "env_cfg" / (case["env_cfg"] + ".yml")).read_text())
    info = json.loads((ROOT / "env_cfg/robot/_robot_info.json").read_text())
    action = info[config["config"]["robot"]]
    assert action["arm_dim"] == [7, 7]
    auxiliary = case.get("auxiliary_action_keys", [])
    assert auxiliary in ([], ["lift_joint_state"]), "Only the native rack lift channel is supported"
    if auxiliary:
        assert case.get("runtime_task", case["task"]) == "g1d_folder_return_to_rack"
        assert case.get("expert_variant") == "wuji22_rack_full_v1"
        assert config["observation"]["robot"].get("body_states") is True
    if case.get("runtime_task", case["task"]) == "g1d_folder_return_to_rack":
        from scripts.g1d.five_scene_tasks import scene_spec

        assert scene_spec(case["env_cfg"])["scene"] == case["scene"]
    assert sum(action["arm_dim"] + action["ee_dim"]) + len(auxiliary) == case["action_dimension"]
    if case.get("expert_variant") == "wuji22_opposed_pinch_pour_v1":
        from scripts.dexhands.bench.wuji22_pinch_pour import grasp_motion_heights

        for frame in case.get("cup_pinch_frames", {}).values():
            grasp_motion_heights(frame)
    assert config["config_name"] == case["env_cfg"], "Layout lookup follows config_name; aliases must match"
    assert config["observation"]["collect_freq"] == 30
    assert config["observation"]["vision"]["cameras"] == ["cam_head", "cam_head_right"]
    layout = json.loads(
        (
            ROOT / "Assets/Eval_Layout/RoboDojo" / case["env_cfg"] / str(case["seed"]) / (case["task"] + "_0.json")
        ).read_text()
    )
    room = ROOT / "Assets/Room" / layout["Room"]["default"]
    assert room.is_dir() and list(room.glob("*.usd")), "Missing room USD: " + str(room)
    if case.get("scene") == "real_scene4_school":
        binding = json.loads((ROOT / "real2sim/scenes/real_scene4_school/model_binding.json").read_text())
        assert layout["Room"]["default"] == room_category(case["scene"]), "School layout still binds an earlier room"
        usd = room / (room.name + ".usd")
        assert hashlib.sha256(usd.read_bytes()).hexdigest() == binding["sha256"], (
            "School room differs from published binding"
        )
    policy = ast.parse((ROOT / "scripts/dexhands/bench/beans_demo.py").read_text())
    entry = next(node for node in policy.body if isinstance(node, ast.FunctionDef) and node.name == "eval_one_episode")
    assert "TASK_ENV" in [arg.arg for arg in entry.args.args], "TaskEnv policy keyword mismatch"
    return action


def contract_fingerprints():
    names = {
        "scripts/dexhands/bench/campaign.py",
        "scripts/dexhands/bench/beans_demo.py",
        "scripts/dexhands/bench/grasp_gate.py",
        "scripts/dexhands/bench/pose_plan.py",
        "scripts/dexhands/bench/arm_mesh_guard.py",
        "scripts/dexhands/bench/hand_mesh_screen.py",
        "scripts/g1d/unscrew_runtime/tabletop_geometry.py",
        "scripts/dexhands/bench/beans_thumbfirst.py",
        "scripts/dexhands/bench/beans_feedback.py",
        "scripts/dexhands/bench/prop_probe.py",
        "scripts/dexhands/bench/wuji22_unscrew.py",
        "scripts/dexhands/bench/test_wuji22_unscrew.py",
        "scripts/dexhands/bench/prop_search.py",
        "scripts/dexhands/bench/prop_signed.py",
        "scripts/dexhands/bench/wuji22_refine.py",
        "scripts/dexhands/bench/wuji22_pinch_pour.py",
        "scripts/dexhands/bench/wuji22_phone.py",
        "scripts/dexhands/bench/wuji22_folder.py",
        "scripts/dexhands/bench/wuji22_rack.py",
        "scripts/g1d/rack_native.py",
        "scripts/g1d/rack_layouts.py",
        "scripts/g1d/folder_runtime/rack_task.json",
        "scripts/objects/file_rack_geometry.py",
        "task/RoboDojo/tasks/g1d_folder_return_to_rack.py",
        "task/RoboDojo/config/g1d_folder_return_to_rack.yml",
        "real2sim/tasks/g1d_folder_return_to_rack/rack_asset_binding.json",
        "real2sim/tasks/g1d_folder_return_to_rack/motion.json",
        "scripts/g1d/folder_runtime/contacts.py",
        "scripts/g1d/folder_runtime/telemetry.py",
        "scripts/g1d/folder_runtime/shape.py",
        "env_cfg/sim/roborsr_folder_native30.yml",
        "task/RoboDojo/tasks/g1d_put_phone_into_the_box.py",
        "task/RoboDojo/tasks/g1d_folder_return.py",
        "scripts/g1d/folder_runtime/substeps.py",
        "scripts/g1d/folder_runtime/task.json",
        "scripts/g1d/folder_runtime/folder_assets.json",
        "scripts/g1d/hand_pinch_geometry.py",
        "scripts/g1d/hand_pad_geometry.py",
        "scripts/g1d/native_hand.py",
        "scripts/datagen/original_phone_monitor.py",
        "scripts/g1d/five_scene_tasks.py",
        "scripts/dexhands/bench/joint_segments.py",
        "scripts/dexhands/bench/beans_search.py",
        "scripts/dexhands/bench/contact_control.py",
        "scripts/dexhands/bench/test_prop_probe.py",
        "scripts/dexhands/bench/test_joint_segments.py",
        "scripts/dexhands/bench/test_motor_certificate.py",
        "scripts/dexhands/bench/test_campaign.py",
        "scripts/dexhands/bench/continuous_worker.py",
        "scripts/dexhands/bench/test_contact_control.py",
        "scripts/dexhands/bench/grasp_telemetry.py",
        "scripts/dexhands/bench/test_grasp_gate.py",
        "scripts/dexhands/bench/test_continuous_worker.py",
        "scripts/dexhands/bench/test_progress_freshness.py",
        "scripts/dexhands/bench/test_arm_mesh_guard.py",
        "scripts/g1d/test_hand_pinch_geometry.py",
        "scripts/g1d/dexterous_contacts.py",
        "scripts/g1d/cup_hold.py",
        "scripts/datagen/original_phone_contacts.py",
        "env/scene_manager/objects/rigid.py",
        "scripts/dexhands/bench/postprocess.py",
        "scripts/dexhands/bench/native_trace_audit.py",
        "scripts/dexhands/bench/test_entry_contract.py",
        "scripts/dexhands/cup_grasp_demo.py",
        "scripts/g1d/scripted_demo.py",
        "scripts/datagen/collect.py",
        "env/observation_manager/obs_manager.py",
        "env/robot_manager/robot_config/_g1d_dexhands.py",
        "env/robot_manager/robot_class/g1d.py",
        "env/robot_manager/robot_class/g1d_dexhands.py",
        "scripts/dexhands/bench/test_measured_hands.py",
        "scripts/dexhands/bench/shared_gpu_once.py",
        "env_cfg/robot/_robot_info.json",
        "env_cfg/camera/g1d_dexhands_camera.yml",
    }
    names.update(
        str(path.relative_to(ROOT))
        for path in (ROOT / "scripts/g1d/unscrew_runtime").rglob("*")
        if path.is_file() and path.suffix in {".py", ".json"}
    )
    names.update(
        {
            "env/scene_manager/objects/screw.py",
            "task/RoboDojo/tasks/g1d_bimanual_unscrew.py",
            "task/RoboDojo/config/g1d_bimanual_unscrew.yml",
            "real2sim/tasks/g1d_bimanual_unscrew/instructions.json",
        }
    )
    manifest = json.loads((RUN / "manifest.json").read_text())
    for case in manifest["cases"]:
        if not case.get("runtime_admitted", case["task"] == "g1d_pour_beans_cup_to_cup"):
            continue
        names.add("env_cfg/" + case["env_cfg"] + ".yml")
        effective_config = yaml.safe_load((ROOT / "env_cfg" / (case["env_cfg"] + ".yml")).read_text())
        names.add("env_cfg/robot/" + effective_config["config"]["robot"] + ".yml")
        layout_path = (
            ROOT / "Assets/Eval_Layout/RoboDojo" / case["env_cfg"] / str(case["seed"]) / (case["task"] + "_0.json")
        )
        layout = json.loads(layout_path.read_text())
        room_root = ROOT / "Assets/Room" / layout["Room"]["default"]
        names.update(
            str(p.relative_to(ROOT))
            for p in room_root.rglob("*")
            if p.is_file() and p.suffix in {".usd", ".usda", ".usdc"}
        )

        if case.get("runtime_task"):
            names.add(
                "Assets/Eval_Layout/RoboDojo/"
                + case["env_cfg"]
                + "/"
                + str(case["seed"])
                + "/"
                + case["runtime_task"]
                + "_0.json"
            )
        names.add(
            "Assets/Eval_Layout/RoboDojo/" + case["env_cfg"] + "/" + str(case["seed"]) + "/" + case["task"] + "_0.json"
        )
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(names)}


def check_contract_receipt():
    receipt = json.loads((RUN / "cpu_contract.json").read_text())
    if receipt.get("passed") is not True or receipt["sha256"] != contract_fingerprints():
        raise RuntimeError("CPU contract proof missing or stale; run campaign.py preflight before GPU admission")


def contract_preflight():
    manifest = json.loads((RUN / "manifest.json").read_text())
    cases = [
        case for case in manifest["cases"] if case.get("runtime_admitted", case["task"] == "g1d_pour_beans_cup_to_cup")
    ]
    for case in cases:
        preflight_case(case)
    receipt = RUN / "cpu_contract.json"
    receipt.unlink(missing_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "scripts.dexhands.bench.test_entry_contract",
            "scripts.dexhands.bench.test_measured_hands",
            "scripts.dexhands.bench.test_grasp_gate",
            "scripts.dexhands.bench.test_contact_control",
            "scripts.dexhands.bench.test_continuous_worker",
            "scripts.dexhands.bench.test_progress_freshness",
            "scripts.dexhands.bench.test_arm_mesh_guard",
            "scripts.dexhands.bench.test_prop_probe",
            "scripts.dexhands.bench.test_wuji22_unscrew",
            "scripts.dexhands.bench.test_joint_segments",
            "scripts.dexhands.bench.test_motor_certificate",
            "scripts.dexhands.bench.test_campaign",
            "scripts.g1d.test_hand_pinch_geometry",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    (RUN / "cpu_contract.log").write_text(result.stdout + result.stderr)
    result.check_returncode()
    write_json(
        receipt,
        dict(
            passed=True,
            sha256=contract_fingerprints(),
            cases_checked=len(cases),
            checked_at=datetime.now(UTC).isoformat(),
            physics_success=False,
            scope="CPU action/entry/recorder/30 Hz video fixtures; no physical success credit",
        ),
    )
    return check_contract_receipt()


def prepare():
    source = BASE / "repo"
    assets = ROOT / "Assets"
    assets.mkdir(exist_ok=True)
    for item in (source / "Assets").iterdir():
        if item.name not in ["Robots", "Eval_Layout"] and not (assets / item.name).exists():
            (assets / item.name).symlink_to(item, target_is_directory=item.is_dir())
    (assets / "Robots").mkdir(exist_ok=True)
    for model in ["g1d", *MODELS]:
        destination = assets / "Robots" / model
        if not destination.exists():
            subprocess.run(
                ["cp", "-a", "--reflink=auto", str(source / "Assets/Robots" / model), str(destination)], check=True
            )
    for name in ["XPolicyLab", "BanzhiFlywheelWeb", "third_party"]:
        destination = ROOT / name
        if destination.is_dir() and not list(destination.iterdir()):
            destination.rmdir()
        if not destination.exists():
            destination.symlink_to(source / name, target_is_directory=True)
    (ROOT / "env_cfg/sim/roborsr_dex30.yml").write_text(
        yaml.safe_dump(
            {
                "decimation": 1,
                "dt": 1 / 600,
                "render_interval": 20,
                "scene": {"num_envs": 1, "env_spacing": 7},
            }
        )
    )
    cases = []
    action_info_path = ROOT / "env_cfg/robot/_robot_info.json"
    action_info = json.loads(action_info_path.read_text())
    for model in MODELS:
        model_root = source / "Assets/Robots" / model
        contract = json.loads((model_root / "model_contract.json").read_text())
        dimension = 14 + sum(len(hand["joints"]) for hand in contract["hands"].values())
        for scene, (scene_id, scene_name, room_position, shift) in SCENES.items():
            config_id = "rsr30_" + scene + "_" + model.removeprefix("g1d_")
            action_info[config_id] = action_info[model]
            robot = yaml.safe_load((source / "env_cfg/robot" / (scene + ".yml")).read_text())
            robot["robots"][0]["robot_name"] = model
            robot["robots"][0].setdefault("init_joint_pos", {})["torso_Joint"] = 0.25
            (ROOT / "env_cfg/robot" / (config_id + ".yml")).write_text(yaml.safe_dump(robot))
            config = yaml.safe_load((source / "env_cfg" / (model + ".yml")).read_text())
            config["config_name"] = config_id
            config["config"].update(robot=config_id, sim="roborsr_dex30")
            config["observation"]["collect_freq"] = 30
            config["observation"]["vision"]["cameras"] = ["cam_head", "cam_head_right"]
            (ROOT / "env_cfg" / (config_id + ".yml")).write_text(yaml.safe_dump(config))
            foundation = sorted(
                (source / "Assets/Eval_Layout/RoboDojo" / scene).glob("*/g1d_pour_beans_cup_to_cup_0.json")
            )
            fallback_layout = not foundation
            if fallback_layout:
                foundation = sorted(
                    (source / "Assets/Eval_Layout/RoboDojo/g1d").glob("*/g1d_pour_beans_cup_to_cup_0.json")
                )
            layout = json.loads(foundation[0].read_text())
            room = layout["Room"]
            room["default"] = room_category(scene_id)
            room["default_pos"] = room_position
            parameters = json.loads((source / "real2sim/scenes" / scene_id / "usd/build_params.json").read_text())
            top = float(parameters["table"]["top_z"])
            room["table_height"] = top
            cups = [entry for entries in layout["Rigid"].values() for entry in entries]
            previous_bottom = min(entry["default_pos"][2] - entry["physics"]["size"][2] / 2 for entry in cups)
            dz = top + 0.0001 - previous_bottom
            for section in ["Rigid", "Fluid"]:
                for entries in layout.get(section, {}).values():
                    for entry in entries:
                        entry["default_pos"][2] += dz
                        if fallback_layout:
                            entry["default_pos"][1] += shift[1]
            layout_file = assets / "Eval_Layout/RoboDojo" / config_id / "3400/g1d_pour_beans_cup_to_cup_0.json"
            write_json(layout_file, layout)
            for task in TASKS:
                ready = task == "g1d_pour_beans_cup_to_cup"
                cases.append(
                    {
                        "id": model + "__" + scene + "__" + task,
                        "embodiment": model,
                        "scene": scene_id,
                        "scene_name": scene_name,
                        "task": task,
                        "env_cfg": config_id,
                        "seed": 3400,
                        "control_hz": 30,
                        "action_dimension": dimension,
                        "asset_urdf_sha256": hashlib.sha256((model_root / "robot.urdf").read_bytes()).hexdigest(),
                        "layout_sha256": hashlib.sha256(layout_file.read_bytes()).hexdigest() if ready else None,
                        "status": "ready" if ready else "blocked_dependencies",
                        "blocker": None if ready else "等待恢复任务模块、灵巧手专家与专用资产",
                        "native_task_success": None,
                        "standard_qa_passed": None,
                        "media": [],
                    }
                )
    write_json(action_info_path, action_info)
    expert_files = [
        "env_cfg/robot/_robot_info.json",
        "scripts/dexhands/bench/beans_demo.py",
        "scripts/dexhands/bench/grasp_gate.py",
        "scripts/dexhands/bench/pose_plan.py",
        "scripts/dexhands/bench/arm_mesh_guard.py",
        "scripts/dexhands/bench/hand_mesh_screen.py",
        "scripts/g1d/unscrew_runtime/tabletop_geometry.py",
        "scripts/dexhands/bench/beans_thumbfirst.py",
        "scripts/dexhands/bench/beans_feedback.py",
        "scripts/dexhands/bench/prop_probe.py",
        "scripts/dexhands/bench/wuji22_unscrew.py",
        "scripts/dexhands/bench/test_wuji22_unscrew.py",
        "scripts/dexhands/bench/prop_search.py",
        "scripts/dexhands/bench/prop_signed.py",
        "scripts/dexhands/bench/wuji22_refine.py",
        "scripts/dexhands/bench/wuji22_pinch_pour.py",
        "scripts/dexhands/bench/wuji22_phone.py",
        "scripts/dexhands/bench/wuji22_folder.py",
        "scripts/dexhands/bench/wuji22_rack.py",
        "scripts/g1d/rack_native.py",
        "scripts/g1d/rack_layouts.py",
        "scripts/g1d/folder_runtime/rack_task.json",
        "scripts/objects/file_rack_geometry.py",
        "task/RoboDojo/tasks/g1d_folder_return_to_rack.py",
        "task/RoboDojo/config/g1d_folder_return_to_rack.yml",
        "real2sim/tasks/g1d_folder_return_to_rack/rack_asset_binding.json",
        "real2sim/tasks/g1d_folder_return_to_rack/motion.json",
        "scripts/g1d/folder_runtime/contacts.py",
        "scripts/g1d/folder_runtime/telemetry.py",
        "scripts/g1d/folder_runtime/shape.py",
        "env_cfg/sim/roborsr_folder_native30.yml",
        "task/RoboDojo/tasks/g1d_put_phone_into_the_box.py",
        "task/RoboDojo/tasks/g1d_folder_return.py",
        "scripts/g1d/folder_runtime/substeps.py",
        "scripts/g1d/folder_runtime/task.json",
        "scripts/g1d/folder_runtime/folder_assets.json",
        "scripts/g1d/hand_pinch_geometry.py",
        "scripts/g1d/hand_pad_geometry.py",
        "scripts/g1d/native_hand.py",
        "scripts/datagen/original_phone_monitor.py",
        "scripts/g1d/five_scene_tasks.py",
        "scripts/dexhands/bench/joint_segments.py",
        "scripts/dexhands/bench/beans_search.py",
        "scripts/dexhands/bench/contact_control.py",
        "scripts/dexhands/bench/test_prop_probe.py",
        "scripts/dexhands/bench/test_joint_segments.py",
        "scripts/dexhands/bench/test_motor_certificate.py",
        "scripts/dexhands/bench/test_campaign.py",
        "scripts/dexhands/bench/continuous_worker.py",
        "scripts/dexhands/bench/test_contact_control.py",
        "scripts/dexhands/bench/grasp_telemetry.py",
        "scripts/dexhands/bench/test_grasp_gate.py",
        "scripts/dexhands/bench/test_continuous_worker.py",
        "scripts/dexhands/bench/test_progress_freshness.py",
        "scripts/dexhands/bench/test_arm_mesh_guard.py",
        "scripts/g1d/test_hand_pinch_geometry.py",
        "scripts/g1d/dexterous_contacts.py",
        "scripts/g1d/cup_hold.py",
        "scripts/datagen/original_phone_contacts.py",
        "env/scene_manager/objects/rigid.py",
        "scripts/dexhands/cup_grasp_demo.py",
        "scripts/g1d/scripted_demo.py",
        "task/RoboDojo/tasks/g1d_pour_beans_cup_to_cup.py",
    ]
    source_hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in expert_files}
    write_json(
        RUN / "manifest.json",
        {
            "schema": "roborsr.dex30.v1",
            "cases": cases,
            "expert_sha256": source_hashes,
        },
    )
    refresh()


def refresh():
    manifest = json.loads((RUN / "manifest.json").read_text())
    for case in manifest["cases"]:
        directory = RUN / "episodes" / case["id"]
        for filename in ["execution.json", "result.json"]:
            path = directory / filename
            if path.exists():
                case.update(json.loads(path.read_text()))
                if filename == "result.json":
                    case["result_updated_at"] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
        scheduler = RUN / "queues" / (case["id"] + ".json")
        if scheduler.exists() and not (directory / "execution.json").exists():
            state = json.loads(scheduler.read_text())
            if not (directory / "result.json").exists():
                for key in [
                    "frames",
                    "error",
                    "control_failure",
                    "last_phase",
                    "grasp_gate_passed",
                    "recording_integrity_passed",
                    "qa_stages",
                    "native_contact_geometry_audit",
                    "live_frames",
                    "result_updated_at",
                ]:
                    case.pop(key, None)
                case.update(native_task_success=False, standard_qa_passed=False, collection_qualified=False, media=[])
            case["status"] = state["status"]
            case["scheduler_checked_at"] = state.get("updated_at")
            log = scheduler.with_suffix(".job.log")
            if state["status"] == "running_job" and log.exists():
                with log.open("rb") as stream:
                    stream.seek(max(int(state.get("log_start_offset", 0)), log.stat().st_size - 65536))
                    tail = stream.read()
                    steps = re.findall(rb"env0 step: \x1b\[[0-9;]*m([0-9]+) /", tail)
                    phases = re.findall(rb"\[RoboRSR phase\] ([0-9]+) ([^\r\n]+)", tail)
                    if phases:
                        case["last_phase"] = phases[-1][1].decode("utf-8", errors="replace")
                        case["phase_started_at_control_step"] = int(phases[-1][0])
                if steps:
                    case["live_frames"] = int(steps[-1])
        qa = directory / "qa.json"
        if qa.exists():
            report = json.loads(qa.read_text())
            case["recording_integrity_passed"] = report["recording_integrity_passed"]
            case["standard_qa_passed"] = report["standard_qa_passed"]
            case["pending_qa"] = report["pending_qa"]
            case["qa_stages"] = report.get("qa_stages", {})
            case["native_contact_geometry_audit"] = report.get("native_contact_geometry_audit", {})
            case["media"] = report["media"]
    for case in manifest["cases"]:
        if case.get("dispatch_paused"):
            case["status"] = "paused_until_wuji22_success"
    continuity = []
    for gpu in [1, 2, 3]:
        hold_path = RUN / "card_holds" / ("gpu" + str(gpu) + ".json")
        worker_path = RUN / "card_holds" / ("worker" + str(gpu) + ".json")
        if hold_path.exists():
            hold = json.loads(hold_path.read_text())
            worker = json.loads(worker_path.read_text()) if worker_path.exists() else {}
            continuity.append(
                dict(
                    gpu=gpu,
                    phase=hold.get("phase"),
                    reserved_mib=hold.get("reserved_mib", 0),
                    worker_status=worker.get("status"),
                    case=worker.get("case"),
                )
            )
    manifest["gpu_continuity"] = continuity
    manifest["updated_at"] = datetime.now(UTC).isoformat()
    write_json(RUN / "progress.json", manifest)
    return manifest


def run_one(case_id):
    check_contract_receipt()
    manifest = json.loads((RUN / "manifest.json").read_text())
    case = next(case for case in manifest["cases"] if case["id"] == case_id)
    preflight_case(case)
    for name, digest in manifest["expert_sha256"].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("Frozen expert source changed: " + name)
    case["expert_sha256"] = manifest["expert_sha256"]
    case["source_commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    directory = RUN / "episodes" / case_id
    if directory.exists():
        raise FileExistsError(directory)
    environment = dict(os.environ)
    environment.update(
        ROBORSR_EPISODE_DIR=str(directory),
        ROBORSR_CASE_JSON=json.dumps(case),
        ROBODOJO_RUN_ID=case_id,
        PYTHONPATH=str(ROOT) + ":" + str(ROOT / "XPolicyLab"),
        OMNI_KIT_ACCEPT_EULA="YES",
        PYTHONNOUSERSITE="1",
        EVAL_NUM="1",
    )
    if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id):
        raise ValueError("Unsafe case cache key")
    scratch = Path("/tmp") / ("roborsr-" + str(os.getuid()))
    scratch.mkdir(mode=0o700, exist_ok=True)
    if scratch.stat().st_uid != os.getuid():
        raise RuntimeError("Runtime scratch directory has a different owner")
    scratch.chmod(0o700)
    cache = scratch / case_id
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    # One exclusive episode writer; postprocessing starts only after it closes.
    # Avoid distributed HDF5 locks on the NFS artifact directory.
    environment["HDF5_USE_FILE_LOCKING"] = "FALSE"
    for variable, name in [
        ("XDG_CACHE_HOME", "cache"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_DATA_HOME", "data"),
        ("TMPDIR", "tmp"),
    ]:
        path = cache / name
        path.mkdir(exist_ok=True)
        environment[variable] = str(path)
    kit_user = cache / "config/kit-user.json"
    baseline = Path(sys.prefix) / "lib/python3.11/site-packages/isaacsim/kit/data/Kit/Isaac-Sim/5.1/user.config.json"
    if not kit_user.exists():
        if baseline.is_file():
            shutil.copy2(baseline, kit_user)
        else:
            kit_user.write_text("{}")
    environment["ROBORSR_KIT_USER_CONFIG"] = str(kit_user)
    usd_cache = cache / "robot-usd"
    model_cache = usd_cache / case["embodiment"]
    if not model_cache.exists():
        shutil.copytree(ROOT / "Assets/Robots" / case["embodiment"] / "usd", model_cache)
    environment["ROBORSR_USD_CACHE_DIR"] = str(usd_cache)
    gpu = environment.get("ROBODOJO_GPU_INDEX", "0")
    variant = case.get("expert_variant", "default")
    entries = {
        "default": "beans_demo.py",
        "wuji_thumb_first_v1": "beans_thumbfirst.py",
        "native_feedback_v1": "beans_feedback.py",
        "prop_pinch_probe_v1": "prop_probe.py",
        "wuji22_unscrew_full_v1": "wuji22_unscrew.py",
        "prop_frame_search_v1": "prop_search.py",
        "prop_signed_frame_v1": "prop_signed.py",
        "wuji22_joint_segments_v1": "wuji22_refine.py",
        "wuji22_opposed_pinch_pour_v1": "wuji22_pinch_pour.py",
        "wuji22_phone_full_v1": "wuji22_phone.py",
        "wuji22_folder_full_v1": "wuji22_folder.py",
        "wuji22_rack_full_v1": "wuji22_rack.py",
        "expanded_grasp_search_v1": "beans_search.py",
    }
    if variant not in entries:
        raise ValueError("Unknown frozen expert variant")
    command = [
        sys.executable,
        "-u",
        str(ROOT / "scripts/dexhands/bench" / entries[variant]),
        "--task_name",
        case.get("runtime_task", case["task"]),
        "--env_cfg_type",
        case["env_cfg"],
        "--seed",
        str(case["seed"]),
        "--layout_ids",
        "0",
        "--device",
        "cuda:" + gpu,
        "--device_id",
        gpu,
    ]
    result = subprocess.run(command, cwd=ROOT, env=environment)
    complete = (directory / "result.json").is_file() and (directory / "episode_000000.hdf5").is_file()
    returncode = result.returncode if result.returncode != 0 or complete else 2
    status = "executed" if complete and returncode == 0 else "execution_failed"
    if not complete:
        status = "initialization_failed"
    write_json(
        directory / "execution.json",
        {
            "status": status,
            "returncode": returncode,
            "process_returncode": result.returncode,
            "artifacts_complete": complete,
            "error": None if complete else "No physical episode or trajectory was produced",
        },
    )
    if (directory / "episode_000000.hdf5").exists():
        report = subprocess.run(
            [sys.executable, str(ROOT / "scripts/dexhands/bench/postprocess.py"), str(directory)], env=environment
        )
        if report.returncode:
            write_json(directory / "postprocess_error.json", {"returncode": report.returncode})
    refresh()
    return returncode


def dispatch_gpus():
    policy_path = RUN / "gpu0_release_policy.json"
    if not policy_path.exists():
        return [0, 1, 2, 3]
    policy = json.loads(policy_path.read_text())
    allowed = policy.get("allowed_gpus", [1, 2, 3] if policy.get("gpu0_enabled") is False else [0, 1, 2, 3])
    if not isinstance(allowed, list) or any(type(gpu) is not int or gpu not in range(4) for gpu in allowed):
        raise ValueError("Invalid explicit GPU dispatch policy")
    allowed = list(dict.fromkeys(gpu for gpu in allowed if gpu != 0 or policy.get("gpu0_enabled") is not False))
    if not allowed:
        raise ValueError("No GPUs permitted by explicit dispatch policy")
    return allowed


def queue():
    try:
        check_contract_receipt()
    except (FileNotFoundError, RuntimeError):
        contract_preflight()
    manifest = json.loads((RUN / "manifest.json").read_text())
    python = BASE / "envs/RoboDojo/bin/python"
    runner = ROOT / "scripts/dexhands/bench/idle_gpu_runner.py"
    ordered = sorted(
        manifest["cases"],
        key=lambda case: (
            case["scene"] != "real_scene5_shenzhen_lab",
            case["scene"],
            case["embodiment"],
        ),
    )
    for case in ordered:
        if case["status"] != "ready":
            continue
        preflight_case(case)
        status = RUN / "queues" / (case["id"] + ".json")
        if status.exists():
            continue
        status.parent.mkdir(parents=True, exist_ok=True)
        command = [
            str(python),
            str(runner),
            "--status",
            str(status),
            "--cwd",
            str(ROOT),
            "--lease-dir",
            str(BASE / "runs/gpu-leases"),
            "--gpus",
            ",".join(map(str, dispatch_gpus())),
            "--log",
            str(status.with_suffix(".job.log")),
            "--job-timeout",
            "10800",
            "--",
            str(python),
            str(Path(__file__)),
            "one",
            "--case",
            case["id"],
        ]
        with status.with_suffix(".scheduler.log").open("x") as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        write_json(status.with_suffix(".launch.json"), {"pid": process.pid, "case": case["id"]})
    refresh()


def watch():
    publisher = BASE / "migration-tools/r2s"
    published_media = {}
    while not (RUN / "stop-publisher").exists():
        progress = refresh()
        # Copy a whole update once so the platform rescans once per batch,
        # rather than once for each camera/result pair while progress goes stale.
        batch = RUN / "publication_batches" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        batch.mkdir(parents=True)
        write_json(batch / "progress.json", progress)
        changed = {}
        for case in progress["cases"]:
            if not case.get("media"):
                continue
            source = RUN / "episodes" / case["id"]
            names = ["cam_head.mp4", "cam_head_right.mp4", "result.json", "qa.json"]
            digest = {
                name: hashlib.sha256((source / name).read_bytes()).hexdigest()
                for name in names
                if (source / name).is_file()
            }
            if published_media.get(case["id"]) == digest:
                continue
            existing = BASE / "platform/state/output/roborsr_grasp_v4/episodes" / case["id"]
            if digest and all(
                (existing / name).is_file() and hashlib.sha256((existing / name).read_bytes()).hexdigest() == value
                for name, value in digest.items()
            ):
                published_media[case["id"]] = digest
                continue
            staging = batch / "episodes" / case["id"]
            staging.mkdir(parents=True)
            for name in digest:
                shutil.copy2(source / name, staging / name)
            changed[case["id"]] = digest
        published = subprocess.run([str(publisher), "publish", str(batch), "output/roborsr_grasp_v4"])
        if published.returncode == 0:
            published_media.update(changed)
        write_json(
            RUN / "publication_status.json",
            dict(
                returncode=published.returncode,
                updated_at=datetime.now(UTC).isoformat(),
                retry_pending=published.returncode != 0,
                batched_episodes=len(changed),
            ),
        )
        active = any(
            case["status"] in ["ready", "waiting_idle_gpu", "waiting_shared_gpu0", "starting_job", "running_job"]
            for case in progress["cases"]
        )
        if not active and published.returncode == 0:
            break
        time.sleep(60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["prepare", "queue", "refresh", "one", "watch", "preflight"])
    parser.add_argument("--case")
    args = parser.parse_args()
    if args.operation == "one":
        sys.exit(run_one(args.case))
    {"prepare": prepare, "queue": queue, "refresh": refresh, "watch": watch, "preflight": contract_preflight}[
        args.operation
    ]()
