"""Canonical original-platform scene bindings for the four registered tasks."""

import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS = (
    "g1d_folder_return",
    "g1d_pour_beans_cup_to_cup",
    "g1d_bimanual_unscrew",
    "g1d_put_phone_into_the_box",
)
SCENES = {
    "g1d": ("real_scene1_office", "深圳办公室"),
    "g1d_counter": ("real_scene2_counter", "深圳茶水间"),
    "g1d_shenzhen_lab": ("real_scene5_shenzhen_lab", "深圳实验室"),
    "g1d_lab": ("real_scene3_lab", "上海实验室"),
    "g1d_school": ("real_scene4_school", "绿幕实验室"),
}

# A private, explicit initialization proposal: the original counter root -0.80m
# overlaps the unchanged cabinet with the nominal AGV hull. Never count this
# variant as the unmodified canonical station or as a formal G0 admission.
STATION_VARIANTS = {"g1d_counter_fixed_clearance": "g1d_counter"}


CUP_PROFILES = {
    "g1d": "g1d_beans_collect",
    "g1d_counter": "g1d_counter_beans_collect",
    "g1d_counter_fixed_clearance": "g1d_counter_fixed_clearance_beans_collect",
    "g1d_shenzhen_lab": "g1d_shenzhen_lab_beans_collect",
    "g1d_lab": "g1d_lab_beans_collect",
    "g1d_school": "g1d_school_beans_collect",
}


def runtime_environment(env_cfg, task=None):
    station = "g1d_counter_fixed_clearance" if env_cfg == "g1d_counter" else env_cfg
    return CUP_PROFILES[station] if task == "g1d_pour_beans_cup_to_cup" else station


def table_surface(env_cfg, params, root=ROOT, assets=None):
    """Use captured installed-room geometry when source build metadata is stale.

    The binding is declarative when assets are absent (e.g. inventory/CI).
    Layout generation with installed assets must verify the bound USD bytes.
    This only sets object spawn height; it never edits room or object physics.
    """
    root = Path(root)
    path = root / "scripts/g1d/scene_surfaces.json"
    bindings = json.loads(path.read_text()) if path.exists() else {}
    binding = bindings.get(env_cfg)
    if binding is None:
        return float(params["table"]["top_z"])
    value = float(binding["table_top_m"])
    if not math.isfinite(value):
        raise ValueError("Nonfinite captured room table surface")
    asset_root = Path(assets) if assets is not None else root / "Assets"
    asset = asset_root / binding["asset"]
    if asset.exists() and hashlib.sha256(asset.read_bytes()).hexdigest() != binding["sha256"]:
        raise ValueError("Installed Room differs from captured table surface; recapture geometry before layouts")
    return value


def scene_spec(env_cfg, root=ROOT, *, assets=None):
    """Read geometry/height and station from the original source, never a substitute."""
    from scripts.g1d.build_asset import SCENES as sources

    hand_stations = {"rsr30_" + scene + "_wuji_hand2_2": scene for scene in SCENES}
    hand_stations.update({name + "_folder_native": scene for name, scene in list(hand_stations.items())})
    hand_stations["rsr30_g1d_wuji_hand2_2_rack_column_native"] = "g1d"
    canonical = hand_stations.get(env_cfg, STATION_VARIANTS.get(env_cfg, env_cfg))
    if canonical not in SCENES:
        raise ValueError(f"Original fixed-base Dex1 environment required: {env_cfg}")
    root = Path(root)
    scene_id, name = SCENES[canonical]
    source_scene, room, room_pos, object_shift = sources[canonical]
    if source_scene != scene_id:
        raise ValueError("Scene registry disagrees with build_asset.SCENES")
    params = json.loads((root / "real2sim/scenes" / scene_id / "usd/build_params.json").read_text())
    return dict(
        scene=scene_id,
        name=name,
        env_cfg=env_cfg,
        canonical_env_cfg=canonical,
        station_variant=env_cfg != canonical,
        station_native_admitted=False if env_cfg != canonical else None,
        room=room,
        room_pos=list(room_pos),
        object_shift=list(object_shift),
        table_top_m=table_surface(canonical, params, root, assets=assets) + float(room_pos[2]),
        robot_config=str(root / "env_cfg/robot" / (env_cfg + ".yml")),
    )


def validation_matrix():
    """Twenty independent gates; historical trajectories provide no automatic credit."""
    return dict(
        schema="g1d.four_tasks_five_original_scenes.v2",
        bulk_allowed=False,
        combinations=[
            dict(
                task=task,
                run_env_cfg=runtime_environment(env_cfg, task),
                layout_env_cfg=runtime_environment(env_cfg),
                physics_hz=600 if task == "g1d_pour_beans_cup_to_cup" else 300,
                control_hz=30,
                runtime_station_variant=env_cfg == "g1d_counter",
                **scene_spec(env_cfg),
                status="pending",
                native_success=False,
                independent_audit=False,
                replay_verified=False,
                dataset_qualified=False,
                model_closed_loop_evaluated=False,
            )
            for task in TASKS
            for env_cfg in SCENES
        ],
    )


def cup_air_goal_y(base_y, registered_office_y=-0.36):
    """Translate the registered office air waypoint with the fixed robot station."""
    import math

    base_y, registered_office_y = float(base_y), float(registered_office_y)
    if not math.isfinite(base_y) or not math.isfinite(registered_office_y):
        raise ValueError("Nonfinite cup station frame")
    return base_y + registered_office_y - (-0.73)
