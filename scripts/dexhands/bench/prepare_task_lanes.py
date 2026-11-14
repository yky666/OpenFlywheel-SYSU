"""Prepare isolated task-specific grasp probes and expanded cup trials.

Layouts are diagnostic proposals, not frozen benchmark or training admission.
"""

import argparse
import copy
from datetime import UTC, datetime
import hashlib
import json
import subprocess

from scripts.dexhands.bench import campaign
from scripts.dexhands.cup_grasp_demo import HANDS
from scripts.g1d.dexterous_preshape import propose

TASKS = ["g1d_put_phone_into_the_box", "g1d_folder_return", "g1d_bimanual_unscrew"]
ASSETS = [
    "Real2Sim/Rigid/iphone_17_pro_max/00000",
    "RoboDojo/Rigid/rsr_a4_folder/00000",
    "RoboDojo/Articulation/plastic_bottle/00000",
]


def prepare(props_only=False):
    root, run = campaign.ROOT, campaign.RUN
    manifest = json.loads((run / "manifest.json").read_text())
    alias = root / "Assets/Object/RoboDojo/Articulation/rsr_nongfu_native_bottle"
    alias.mkdir(exist_ok=True)
    if not (alias / "00000").exists():
        (alias / "00000").symlink_to(
            root / "Assets/Object/RoboDojo/Articulation/plastic_bottle/00000", target_is_directory=True
        )
    queued = []
    for model in ["g1d_wuji_hand2_2", "g1d_wuji_hand2_1", "g1d_sharpa_wave"]:
        cup = next(
            c
            for c in manifest["cases"]
            if c["embodiment"] == model and c["task"] == campaign.TASKS[2] and c["scene"] == "real_scene1_office"
        )
        original = root / "Assets/Eval_Layout/RoboDojo" / cup["env_cfg"] / str(cup["seed"])
        template = json.loads((original / (cup["task"] + "_0.json")).read_text())
        contract = json.loads((root / "Assets/Robots" / model / "model_contract.json").read_text())["hands"]["right"]
        for index, (task, asset_name) in enumerate(zip(TASKS, ASSETS)):
            case = next(
                c
                for c in manifest["cases"]
                if c["embodiment"] == model and c["task"] == task and c["scene"] == "real_scene1_office"
            )
            if (run / "episodes" / case["id"]).exists():
                continue
            asset = root / "Assets/Object" / asset_name
            meta = json.loads((asset / "metadata.json").read_text())
            seed = 5300 + index
            destination = root / "Assets/Eval_Layout/RoboDojo" / cup["env_cfg"] / str(seed)
            destination.mkdir(parents=True, exist_ok=True)
            item = copy.deepcopy(template["Rigid"]["plastic_cup"][0])
            category = "rsr_nongfu_native_bottle" if index == 2 else asset.parent.name
            half_z = float(meta["physics"]["size"][2]) / 2
            room = root / "Assets/Room" / template["Room"]["default"]
            usd = next(room.glob("*.usd"))
            code = (
                "from pxr import Usd,UsdGeom; import sys; s=Usd.Stage.Open(sys.argv[1]); "
                'p=next(p for p in s.Traverse() if p.GetName()=="Table"); '
                'c=UsdGeom.BBoxCache(Usd.TimeCode.Default(),["default","render","proxy"]); '
                "print(c.ComputeWorldBound(p).ComputeAlignedRange().GetMax()[2])"
            )
            table = float(
                subprocess.check_output(
                    [str(campaign.BASE / "envs/asset-tools/bin/python"), "-c", code, str(usd)], text=True
                ).strip()
            ) + float(template["Room"].get("default_pos", [0, 0, 0])[2])
            centre = [0.15, -0.48 if index == 1 else -0.42, table + (0 if index == 2 else half_z) + 0.001]
            item.update(
                category=category,
                category_idx=0,
                label="target",
                default_pos=centre,
                default_ori=[1, 0, 0, 0],
                rotate_rand=False,
                scale=[1, 1, 1],
            )
            item["physics"] = dict(meta["physics"], type="articulation" if index == 2 else "rigid", contact_report=True)
            layout = {
                "Articulation" if index == 2 else "Rigid": {category: [item]},
                "Room": copy.deepcopy(template["Room"]),
            }
            # Include the task's destination as a reference prop, never as another grasp source.
            references = [
                "Real2Sim/Rigid/plastic_box/00003",
                "RoboDojo/Geometry/rsr_folder_home/00000",
                "Real2Sim/Geometry/rsr_target_mat/00000",
            ]
            ref = root / "Assets/Object" / references[index]
            ref_meta = json.loads((ref / "metadata.json").read_text())
            target = copy.deepcopy(item)
            target.update(
                category=ref.parent.name,
                category_idx=int(ref.name),
                label="destination",
                default_pos=[0.30, -0.40, table + float(ref_meta["physics"]["size"][2]) / 2 + 0.001],
            )
            target["physics"] = dict(ref_meta["physics"], type="rigid" if index == 0 else "geometry")
            layout.setdefault("Rigid" if index == 0 else "Geometry", {}).setdefault(ref.parent.name, []).append(target)
            for name in [task, "g1d_general_pickup"]:
                campaign.write_json(destination / (name + "_0.json"), layout)
            width = [0.0132, 0.016, 0.033][index]
            proposal = propose(
                root / "Assets/Robots" / model / "robot.urdf", contract, HANDS[model].preshape, width + 0.020
            )
            closed = propose(
                root / "Assets/Robots" / model / "robot.urdf", contract, proposal["positions_rad"], width - 0.002
            )
            case.update(
                seed=seed,
                runtime_task="g1d_general_pickup",
                runtime_admitted=True,
                validation_scope="native_grasp_lift_probe",
                expert_variant="prop_pinch_probe_v1",
                status="ready",
                blocker=None,
                hand_proposal=proposal,
                closed_proposal=closed,
                action_dimension=cup["action_dimension"],
                lane_order=1 if index == 2 else 0,
                scene_version=cup.get("scene_version"),
                layout_sha256=hashlib.sha256((destination / (task + "_0.json")).read_bytes()).hexdigest(),
            )
            queued.append(case["id"])
        if props_only:
            continue
        # Expanded search on the counter tests previous unreachable proposals with unchanged native gates.
        case = next(
            c
            for c in manifest["cases"]
            if c["embodiment"] == model and c["task"] == campaign.TASKS[2] and c["scene"] == "real_scene2_counter"
        )
        episode = run / "episodes" / case["id"]
        if episode.exists():
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            history = run / "history" / case["id"] / stamp
            history.parent.mkdir(parents=True, exist_ok=True)
            episode.rename(history)
            case.setdefault("previous_attempts", []).append(
                dict(
                    path=str(history),
                    frames=1,
                    error="no_reachable_grasp_candidate_source_cup",
                    published_path="output/roborsr_grasp_v4/history/" + case["id"] + "/" + stamp,
                    native_task_success=False,
                    standard_qa_passed=False,
                )
            )
        case.update(
            status="ready", runtime_admitted=True, expert_variant="expanded_grasp_search_v1", lane_order=0, media=[]
        )
        queued.append(case["id"])
    manifest["task_lanes"] = {"1": [campaign.TASKS[2], TASKS[2]], "2": [TASKS[0]], "3": [TASKS[1]]}
    manifest["source_commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    campaign.write_json(run / "manifest.json", manifest)
    manifest["expert_sha256"] = campaign.contract_fingerprints()
    campaign.write_json(run / "manifest.json", manifest)
    for case_id in queued:
        campaign.write_json(
            run / "queues" / (case_id + ".json"),
            dict(status="waiting_idle_gpu", owner=0, continuous_pool=True, task_success=None),
        )
    campaign.contract_preflight()
    campaign.refresh()
    return queued


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--props-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps(prepare(props_only=args.props_only), indent=2))
