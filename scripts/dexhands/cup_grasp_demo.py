"""Scripted cup grasp with the Wuji Hand2.2 G1-D (g1d_wuji_hand2_2): g1d_general_pickup with a cup as its target.

The arm on the cup's side brings the open hand beside the cup, thumb up, palm toward the cup axis and fingers
forward (lift column down and waist forward meanwhile), slides in, wraps the four fingers round the cup's front and
closes the thumb on its back wall, then lifts it (the task's check:
the target 10 cm up). IK, waypoints and the privileged poses are scripts/g1d/scripted_demo.py's.

    # layout: the cup of a g1d_pour_water_into_cup layout alone, as g1d_general_pickup's target
    python scripts/dexhands/cup_grasp_demo.py layout \
        Assets/Eval_Layout/RoboDojo/g1d_shenzhen_lab/0/g1d_pour_water_into_cup_0.json \
        Assets/Eval_Layout/RoboDojo/g1d_shenzhen_lab/50/g1d_general_pickup_0.json
    CUDA_VISIBLE_DEVICES=1 PYTHONPATH=.:XPolicyLab EVAL_NUM=1 python scripts/dexhands/cup_grasp_demo.py \
        --env_cfg_type g1d_shenzhen_lab_wuji_hand2_2 --task_name g1d_general_pickup --seed 50
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.g1d import scripted_demo as sd  # noqa: E402

# Hand frame (l_mount / r_mount, robot.urdf FK): fingers along -z (tips 0.20 m out), palm facing -y on the left hand and
# +y on the right, thumb on the +x side, index-to-pinky knuckles across x 0.03 .. -0.03. The cup axis is held this far
# from the mount: in front of the palm by the cup radius, at the proximal phalanges, mid-hand
GRIP_IN_MOUNT = np.array([0.0, 0.015, -0.105])  # y: palm surface; the cup radius is added along the palm normal
# Hand x up (thumb above), palm toward the cup, fingers forward (+y), the same rotation for both hands
SIDE_ROT = Rotation.from_matrix(np.array([[0.0, -1.0, 0.0], [0.0, 0.0, -1.0], [1.0, 0.0, 0.0]]))
# The level hand cannot reach a cup on the 0.75 m desk from the stand's 0.07 m lift (URDF IK: 5-8 cm, 18-30 deg
# short). Lift column at 0 and the waist pitched forward, every pose of the grasp is in reach
LIFT_TO, WAIST_PITCH, BODY_ACTIONS = 0.0, 0.25, 60  # m, rad, actions to get there (during the hover)
GRIP_UP = 0.065  # cup axis point held this far above the cup's underside: the open pinky tip ~1 cm over the desk
SLIDE = 0.07  # m the open hand slides in along the palm normal
HOVER, LIFT = 0.06, 0.15
# Joint targets (rad, the 20 joints in robot config order: thumb cmc_flex, cmc_abd, mcp, ip; then index, middle,
# ring, pinky: mcp_flex, mcp_abd, pip, dip). Pre-shape: thumb adducted over and behind the cup (it clears the rim on
# the slide in), fingertips slightly curled. Closed: the four fingers past contact round the cup's front, the thumb
# tip on its wrist-side wall 3.5 cm over the grip line (FK); the drives stop on the cup at their URDF effort caps
OPEN = np.zeros(20)
PRESHAPE = np.r_[[0.0, -1.45, 0.0, 0.0], [0.0, 0.0, 0.3, 0.2] * 4]
CLOSED = np.r_[[0.1, -1.45, 1.35, 1.5], [1.2, 0.0, 1.4, 1.0] * 4]


def target(lm):
    """World centre, rotation, local bbox extents, world z bounds of the target (scripted_demo.Robot.object)."""
    return sd.Robot.object(SimpleNamespace(lm=lm), "target")


class HandArm(sd.Arm):
    def __init__(self, env, robot, reach):
        super().__init__(env, robot)
        self.REACH = reach


def cup_actions(env):
    lm = env.scene_manager.layout_manager
    centre, _, ext, bottom, _ = target(lm)
    radius = max(ext[0], ext[1]) / 2
    robots = [r for r in env.robot_manager.robot_list if r.type == "target"]
    arms = [sd.Arm(env, r) for r in robots]
    arm_i = min(range(len(arms)), key=lambda i: abs(arms[i].grasp_point()[0] - centre[0]))
    out = -1.0 if arms[arm_i].arm_key.startswith("left") else 1.0
    reach = GRIP_IN_MOUNT * [1, out, 1] + [0.0, out * radius, 0.0]
    arm = HandArm(env, robots[arm_i], reach)
    hold = {a.arm_key: a.q() for a in arms}
    hands = {a.grip_key: list(OPEN) for a in arms}
    body_robot = next(r for r in robots if hasattr(r, "body_dims"))
    body0 = env.robot_manager.get_body_state(body_robot, env_idx_list=[0])[0]
    lift0, waist0 = body0["lift_joint_state"][0], np.asarray(body0["waist_joint_state"], dtype=float)
    waist1 = np.r_[waist0[0], WAIST_PITCH]
    rot_t = SIDE_ROT
    grip = np.r_[centre[:2], bottom + GRIP_UP]
    palm_in = rot_t.apply([0.0, out, 0.0])  # palm normal, hand toward the cup axis
    start = grip - SLIDE * palm_in
    print(
        f"[cup_grasp] cup at {centre.round(3)} r {radius:.3f} bottom {bottom:.3f} with {arm.arm_key},"
        f" grip {grip.round(3)} from {start.round(3)}",
        flush=True,
    )
    keys = [  # (grasp point, hand rotation, hand joint targets, actions); 220 of g1d_general_pickup's 240
        (start + [0, 0, HOVER], rot_t, PRESHAPE, BODY_ACTIONS),
        (start, rot_t, PRESHAPE, 25),
        (grip, rot_t, PRESHAPE, 35),  # slide in
        (grip, rot_t, CLOSED, 30),  # wrap the fingers, thumb onto the back wall
        (grip, rot_t, CLOSED, 10),
        (grip + [0, 0, LIFT], rot_t, CLOSED, 40),
        (grip + [0, 0, LIFT], rot_t, CLOSED, 20),
    ]
    hand_path = [
        h0 + (h1 - h0) * (i / n) ** 2 * (3 - 2 * i / n)
        for (h0, (_, _, h1, n)) in zip([OPEN] + [k[2] for k in keys[:-1]], keys)
        for i in range(1, n + 1)
    ]
    for step, ((point, r, _), h) in enumerate(zip(sd.waypoints(arm.grasp_point(), arm.pose()[1], keys), hand_path)):
        hold[arm.arm_key] = arm.ik(point, r)
        hands[arm.grip_key] = list(h)
        s = min(1.0, (step + 1) / BODY_ACTIONS)
        body = {
            "lift_joint_state": [lift0 + (LIFT_TO - lift0) * s],
            "waist_joint_state": list(waist0 + (waist1 - waist0) * s),
        }
        if step % 10 == 0:
            rot = arm.pose()[1]
            err = np.linalg.norm(arm.grasp_point() - point)
            tilt = np.degrees((r * rot.inv()).magnitude())
            print(f"\n[cup_grasp] {step:3d} err {err:.3f} m {tilt:.0f} deg cup {target(lm)[0].round(3)}", flush=True)
        yield dict(hold) | hands | body
    print(f"\n[cup_grasp] done, cup at {target(lm)[0].round(3)}", flush=True)


def eval_one_episode(TASK_ENV, model_client):
    TASK_ENV.get_obs()
    for action in cup_actions(TASK_ENV):
        TASK_ENV.take_action(action)
        if TASK_ENV.is_episode_end():
            break
        TASK_ENV.get_obs()
    if not TASK_ENV.end_flag[0]:
        TASK_ENV.success[0] = False
        TASK_ENV.end_flag[0] = True


def make_layout(src, dst):
    """The cup (label "cup") of a pour layout as g1d_general_pickup's "target", with the room; the rest dropped."""
    layout = json.loads(Path(src).read_text())
    cups = {k: [dict(o, label="target") for o in v if o.get("label") == "cup"] for k, v in layout["Rigid"].items()}
    out = {"Rigid": {k: v for k, v in cups.items() if v}, "Room": layout["Room"]}
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    if sys.argv[1:2] == ["layout"]:
        make_layout(*sys.argv[2:4])
    else:
        sd.main(policy_module="scripts.dexhands.cup_grasp_demo")
