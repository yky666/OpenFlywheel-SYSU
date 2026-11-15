"""Native diagnostic observer for the registered cup expert, without success credit.

The original expert and reward execute unchanged. Raw poses, contacts, particles,
clock and joint readback are retained to diagnose each original scene separately.
"""

import json
import os
from pathlib import Path

import numpy as np

from scripts.g1d import scripted_demo as demo


def _json(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def eval_one_episode(TASK_ENV, model_client):
    env = TASK_ENV
    import carb

    from scripts.datagen.original_phone_contacts import NativeContacts

    carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)

    out = Path(os.environ["FIVE_SCENE_PROBE"])
    out.mkdir(parents=True, exist_ok=True)
    lm = env.scene_manager.layout_manager
    robot = demo.Robot(env)
    labels = ("source_cup", "target_cup")
    objects = {label: lm.get_scene_object(0, lm.get_instance_name(0, label)) for label in labels}
    fluid = lm.get_scene_object(0, lm.get_instance_name(0, "beans"))
    paths = {label: obj.usd_prim_path for label, obj in objects.items()}
    contacts = getattr(env, "cup_contacts", None)
    own_contacts = contacts is None
    if own_contacts:
        contacts = NativeContacts(env, paths[labels[0]], paths[labels[1]], "/no_cradle")
    env.cup_contacts = contacts
    rows = 0
    failure = None
    env.get_obs()
    auxiliary = None
    if os.environ.get("CUP_EXPERT") != "original":
        from scripts.datagen.plugins.g1d_pour_beans_cup_to_cup import Episode

        auxiliary = Episode(env)
    key = robot.arms[0].key
    origin = demo.as_np(env.scene_manager.env_origins[0])
    identity = dict(paths=paths, robot_paths=contacts.robot_paths)
    (out / "contact_identity.json").write_text(json.dumps(identity, indent=2))
    try:
        with (out / "native_trace.jsonl").open("w") as log:
            from scripts.g1d.bounded_cup_expert import actions

            factory = demo.cup_to_cup_actions if os.environ.get("CUP_EXPERT") == "original" else actions
            iterator = factory(env)
            try:
                for action in iterator:
                    if auxiliary is not None:
                        auxiliary.before_action(action)
                    env.take_action(action)
                    env.get_obs()
                    if auxiliary is not None:
                        auxiliary.step()
                    poses = {}
                    for label in labels:
                        pos, quat = lm.get_instance_pose(0, label=label)
                        poses[label] = np.r_[demo.as_np(pos), demo.as_np(quat)]
                    raw = dict(
                        control_step=int(env.take_action_cnt[0]),
                        physics_time_s=float(env.sim.sim.current_time),
                        action=action,
                        poses=poses,
                        bbox={
                            label: demo.as_np(lm.get_instance_bbox_vertices(lm.get_instance_name(0, label), 0))
                            for label in labels
                        },
                        particles=np.asarray(fluid.get_particle_positions()[0]).reshape(-1, 3) + fluid.init_pos,
                        contacts=env.cup_hold.last_payload if env.cup_hold is not None else contacts.sample(),
                        joint_names=key.joint_names,
                        joint_positions=demo.as_np(key.data.joint_pos[0]),
                        joint_velocities=demo.as_np(key.data.joint_vel[0]),
                        base_pose=demo.as_np(key.data.body_link_pose_w[0, key.body_names.index("AGV_link")]),
                        env_origin=origin,
                    )
                    log.write(json.dumps(raw, default=_json) + "\n")
                    log.flush()
                    rows += 1
                    if env.is_episode_end():
                        break
            finally:
                iterator.close()
            if not env.end_flag[0]:
                env.success[0] = False
                env.end_flag[0] = True
    except Exception as exc:
        failure = repr(exc)
        env.success[0] = False
        env.end_flag[0] = True
        raise
    finally:
        if auxiliary is not None and hasattr(env, "bounded_cup_safety"):
            passed = bool(env.success[0] and env.end_flag[0] and failure is None)
            quality = dict(
                accepted=passed,
                frames=len(auxiliary.frames),
                task_success=bool(env.task_success[0]),
                hold_frames=1,
                physics_dt=float(env.dt),
                fps=30,
                acceptance_version="native_task_terminal_v1",
            )
            quality.update(auxiliary.summary())
            np.savez_compressed(out / "privileged_native.npz", **auxiliary.privileged())
            (out / "quality_native.json").write_text(json.dumps(quality, default=_json, indent=2))
        if own_contacts:
            contacts.close()
        (out / "probe_summary.json").write_text(
            json.dumps(
                dict(
                    task="g1d_pour_beans_cup_to_cup",
                    frames=rows,
                    failure=failure,
                    original_reward_success=bool(env.success[0] and env.end_flag[0] and failure is None),
                    independent_audit=False,
                    correct_trajectory_verified=False,
                    dataset_qualified=False,
                    model_closed_loop_evaluated=False,
                ),
                indent=2,
            )
        )
