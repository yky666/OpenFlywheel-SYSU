"""Preserve the admitted Wuji raw schema through the official converter."""

import json

import h5py
import numpy as np

ARM_HAND_KEYS = [
    "left_arm_joint_state",
    "left_ee_joint_state",
    "right_arm_joint_state",
    "right_ee_joint_state",
]
CAMERAS = {"cam_high": "cam_head", "cam_head_right": "cam_head_right"}


def scalar(value):
    return value.decode() if isinstance(value, bytes) else value


def inspect_recordings(chosen):
    """Return a homogeneous Wuji contract, preserving the legacy exporter path."""
    contracts = []
    for path, quality in chosen:
        with h5py.File(path, "r") as raw:
            info = raw.get("additional_info")
            model = scalar(info["embodiment"][()]) if info is not None and "embodiment" in info else None
            if model != "g1d_wuji_hand2_2":
                continue
            keys = json.loads(scalar(info["state_keys"][()]))
            if keys not in [ARM_HAND_KEYS, ARM_HAND_KEYS + ["lift_joint_state"]]:
                raise ValueError(f"Unsupported Wuji state order in {path}")
            if quality.get("state_keys", keys) != keys:
                raise ValueError(f"Quality and recorded channel order differ in {path}")
            sizes = [7, 20, 7, 20] + ([1] if len(keys) == 5 else [])
            names = json.loads(scalar(info["joint_names"][()]))
            if len(keys) == 5 and "lift_joint_state" not in names:
                names["lift_joint_state"] = ["lift_height"]
            if any(len(names.get(key, [])) != size for key, size in zip(keys, sizes, strict=True)):
                raise ValueError(f"Missing or inconsistent recorded joint names in {path}")
            frames = quality["frames"]
            for key, size in zip(keys, sizes, strict=True):
                for group in ["state", "action"]:
                    values = raw[f"{group}/{key}s"]
                    if values.shape != (frames, size) or not np.isfinite(values[()]).all():
                        raise ValueError(f"Invalid {group}/{key} in {path}")
            if set(raw["vision"]) != set(CAMERAS.values()):
                raise ValueError(f"Wuji requires the two recorded head cameras in {path}")
            for camera in CAMERAS.values():
                if len(raw[f"vision/{camera}/colors"]) != frames:
                    raise ValueError(f"Camera length mismatch for {camera} in {path}")
            times = raw["privileged/time_s"][()]
            if (
                times.shape != (frames,)
                or not np.isfinite(times).all()
                or not np.allclose(np.diff(times), 1 / 30, atol=1e-5, rtol=0)
            ):
                raise ValueError(f"Invalid 30 Hz Wuji timestamps in {path}")
            if scalar(raw["instruction"][()]) != quality["instruction"]:
                raise ValueError(f"Recorded instruction differs in {path}")
            if float(info["frequency"][()]) != 30 or quality["fps"] != 30:
                raise ValueError(f"Wuji export requires recorded 30 Hz in {path}")
            motors = [name for key in keys for name in names[key]]
            if len(set(motors)) != len(motors):
                raise ValueError(f"Duplicate Wuji motor names in {path}")
            units = {key: "m" if key == "lift_joint_state" else "rad" for key in keys}
            if "action_units" in info and json.loads(scalar(info["action_units"][()])) != units:
                raise ValueError(f"Unexpected recorded native units in {path}")
            contracts.append(
                dict(
                    embodiment=model,
                    state_keys=keys,
                    dimension=sum(sizes),
                    motor_names=motors,
                    cameras=CAMERAS,
                    units=units,
                    fps=30,
                    action_semantics="absolute targets; state and RGB precede the action at time_s",
                )
            )
    if not contracts:
        return None
    if len(contracts) != len(chosen) or len({json.dumps(c, sort_keys=True) for c in contracts}) != 1:
        raise ValueError("Wuji export requires one homogeneous embodiment, channel order and camera contract")
    return contracts[0]


def configure_converter(converter, contract):
    """Adapt the official in-process converter without changing its source."""
    keys = contract["state_keys"]
    dimension = contract["dimension"]
    converter.CAMERA_CANDIDATES = {name: [("vision", raw, "colors")] for name, raw in contract["cameras"].items()}

    def extract(data, group):
        return converter._concat_state_parts(
            [(key + "s", converter._get_nested(data, group, key + "s")) for key in keys], group
        )

    converter._extract_qpos = lambda data: extract(data, "state")
    converter._extract_action = lambda data: extract(data, "action")
    original_plan = converter._plan_target_metadata

    def plan(targets):
        metadata, _, fps = original_plan(targets)
        if fps != contract["fps"]:
            raise ValueError("Native recording and environment frame rates differ")
        for target in metadata.values():
            if target["fps"] != contract["fps"]:
                raise ValueError("Native source environment frame rates differ")
            target["per_arm_dims"] = [dimension]
        return metadata, [dimension], fps

    def motors(dimensions):
        if list(dimensions) != [dimension]:
            raise ValueError("Native target dimensions changed during conversion")
        return contract["motor_names"]

    converter._plan_target_metadata = plan
    converter._build_motor_names_from_dims = motors


def native_card(name, config, chosen, verification, contract):
    quality = chosen[0][1]
    lift = (
        " The final lift_height channel is the measured total lift height and absolute height target in metres."
        if "lift_joint_state" in contract["state_keys"]
        else ""
    )
    return f"""# {name}

Wuji Hand2.2 G1-D simulation demonstrations for {quality["task"]},
converted by the official XPolicyLab LeRobot v3.0 converter through scripts/datagen/export.py.

- Episodes / frames / fps — {verification["episodes"]} / {verification["frames"]} / {verification["fps"]}.
- Source acceptance — {quality["acceptance_version"]}, held for {quality["hold_frames"]} frames.
- State/action order — left arm7, left finger20, right arm7, right finger20,
  preserving the recorded joint names. Arm and finger values are in radians.
  {lift}
- RGB — cam_high from cam_head, and cam_head_right from the recorded right head camera.
- Timing — state and RGB precede the corresponding absolute joint targets at time_s.
- Source revision — {(config.get("revision") or {}).get("commit", "unknown")}.
- Per-channel units and exact feature names are recorded in native_recording_contract.json.
  Full provenance and acceptance evidence are in collection_quality.json.

The shared recording contract is scripts/datagen/CONTRACT.md.
"""
