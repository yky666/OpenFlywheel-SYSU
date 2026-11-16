"""Unitree G1-D + Dex1-1 physics for every simulation backend (g1d.py: IsaacLab; env/backends/mujoco: MuJoCo).

URDFs built by scripts/g1d/build_asset.py. Tabletop (robot g1d, official Standard version): chassis fixed. Mobile (robot
g1d_mobile, Flagship): the chassis on virtual planar joints.
"""

from dataclasses import replace
import json
import os
from pathlib import Path
import re

from env.global_configs import ROBOTS_PATH
from env.robot_manager.robot_spec import ActuatorGroup, RobotSpec

# Real G1-D finish (product photo + head/wrist recordings). URDF colours are diffuse-only, so links matching these names
# get these PBR finishes; patterns are disjoint. g1d.add_black_trim adds the parts the meshes do not separate.
FINISHES = {
    "metal": {"diffuse_color": (0.62, 0.63, 0.65), "metallic": 1.0, "roughness": 0.5},  # matte
    "black": {"diffuse_color": (0.02, 0.02, 0.02), "roughness": 0.3},  # smooth plastic
    "rubber": {"diffuse_color": (0.02, 0.02, 0.02), "roughness": 0.85},
}
LINK_FINISHES = {
    r"torso_link|AGV_link|LZ_.*_Link|.*_(shoulder_.*|elbow|wrist_.*)_link": "metal",
    r".*_dex1_.*|Yaw_Link|Pitching_Link|head_link|logo_link": "black",
    r".*_Wheel_Link": "rubber",
}

# Dex1-1 pad (Link{1,2}_3) of each finger joint; RobotManager puts a ContactSensor on them for the grip force.
FINGER_PADS = {f"{s}_dex1_finger_joint_{i}": f"{s}_dex1_finger_link_{i}_tip" for s in ("left", "right") for i in (1, 2)}


def urdf_name(mobile=False):
    return "g1d_mobile_dex1" if mobile else "g1d_dex1"


def actuators(mobile=False):
    groups = {
        # Official column speed 76.5 mm/s (AgvClient.HeightAdjust), shared by the two equal stages.
        "lift": ActuatorGroup(
            joint_names_expr=["LZ_.*_Joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=0.0765 / 2,
            stiffness=1e6,
            damping=1e4,
        ),
        "waist": ActuatorGroup(
            joint_names_expr=["Yaw_Joint", "torso_Joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=5.0,  # URDF
            stiffness=1e6,
            damping=1e4,
        ),
    }
    if mobile:
        # Official chassis limits (AgvClient.Move): 1.5 m/s, 0.6 rad/s.
        groups["base_xy"] = ActuatorGroup(
            joint_names_expr=["base_[xy]_joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=1.5,
            stiffness=1e6,
            damping=1e4,
        )
        groups["base_yaw"] = ActuatorGroup(
            joint_names_expr=["base_yaw_joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=0.6,
            stiffness=1e6,
            damping=1e4,
        )
    groups["arm"] = ActuatorGroup(
        joint_names_expr=[".*_shoulder_.*", ".*_elbow_joint", ".*_wrist_.*"],
        effort_limit_sim=100.0,
        velocity_limit_sim=5.0,
        stiffness=4400.0,
        damping=40.0,
        armature=0.01,
    )
    groups["gripper"] = ActuatorGroup(
        joint_names_expr=[".*_dex1_finger_joint_.*"],
        # Real Dex1-1: motor PD kp=5 N*m/rad, target clipped 0.18 rad ahead (teleop); at ~8.3 mm/rad per
        # finger (assumed linear, uncalibrated) that is ~3.6e4 N/m and ~55 N per finger. Not measured.
        # Full force within ~1.5 mm, so thin handles are still squeezed before the stroke ends.
        effort_limit_sim=55.0,
        stiffness=3.6e4,
        # The real controllers clip each target near the current position (teleop +-0.18 rad plus smoothing),
        # so the real G1-D closes at ~0.064 m/s per finger (peak rate in the G1D teleop recordings, 30 Hz),
        # not the URDF's 0.2 m/s (Dex1-1 fastest setting, 0.24 s full stroke).
        velocity_limit_sim=0.064,
        damping=100,
    )
    return hardware_actuators(groups) if os.environ.get("DEX1_HARDWARE_LIMITS") == "1" else groups


def hardware_actuators(groups):
    """Apply manufacturer arm/waist/lift effort limits to an explicit Dex1 candidate."""
    limits = json.loads(Path(__file__).with_name("g1d_hardware_limits.json").read_text())["joints"]
    result = {}
    for name, group in groups.items():
        matches = [joint for joint in limits if any(re.fullmatch(pattern, joint) for pattern in group.joint_names_expr)]
        if not matches:
            result[name] = group
            continue
        for joint in matches:
            velocity = min(group.velocity_limit_sim, limits[joint]["velocity"])
            if name == "lift":
                # PhysX's implicit-drive speed clamp has small numerical overshoot.
                # Keep the simulated limit below the published column ceiling.
                velocity *= 0.99
            result[name + "_" + joint] = replace(
                group,
                joint_names_expr=[re.escape(joint)],
                effort_limit_sim=limits[joint]["effort"],
                velocity_limit_sim=velocity,
            )
    return result


def init_joint_pos(mobile=False):
    return {
        "LZ_mt_Joint": 0.0,  # lift column stages, 0..0.21 m each; raise for taller tables
        "LZ_it_Joint": 0.0,
        "Yaw_Joint": 0.0,  # waist pitch (forward lean) despite the Unitree name
        "torso_Joint": 0.0,  # waist yaw
        ".*_shoulder_.*": 0.0,
        ".*_elbow_joint": -1.0,  # forearms raised (0 = forward at table height, through the objects)
        ".*_wrist_.*": 0.0,
        ".*_dex1_finger_joint_.*": -0.02,  # open (Dex1-1: positive closes)
        **({"base_.*_joint": 0.0} if mobile else {}),
    }


def physics_contract():
    with open(f"{ROBOTS_PATH}/g1d/physics_contract.json") as f:
        return json.load(f)


def filtered_pairs():
    """Dex1-1 rack/carrier hulls overlap inside the gripper housing, and some neighbours are not parent-child: the
    pairs listed with the v4 asset (scripts/g1d/build_asset.py) never collide."""
    contract = physics_contract()
    pairs = [(a, b) for a, others in contract["filtered_pairs"].items() for b in others]
    return pairs + [tuple(p) for p in contract["additional_internal_slider_carrier_pairs"]]


def get_robot_spec(mobile=False):
    return RobotSpec(
        urdf_path=f"{ROBOTS_PATH}/g1d/{urdf_name(mobile)}.urdf",
        actuators=actuators(mobile),
        init_joint_pos=init_joint_pos(mobile),
        fix_base=True,
        disable_gravity=True,
        self_collisions=True,
        filtered_pairs=filtered_pairs(),
        finger_pads=FINGER_PADS,
        # The wrist camera's lens bezel is a solid shell 10-12 mm in front of the lens (the real one has the
        # aperture): only its visual is hidden (see g1d.py), so the camera's near plane can come in to 1 cm.
        hidden_visuals=["housing_visual.*"],
        link_finishes={pattern: FINISHES[name] for pattern, name in LINK_FINISHES.items()},
    )
