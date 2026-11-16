"""Native registered Aurora two-corner folds with original task geometry criteria."""

import json
import os
from pathlib import Path
import traceback

import numpy as np

from scripts.g1d import scripted_demo
from scripts.g1d.xense_gripper.expert import SelfCollisionGuard, capture_native_rgb


def eval_one_episode(TASK_ENV, model_client):
    output = Path(os.environ["AURORA_EPISODE_DIR"])
    if "AURORA_CLOTH_PLAN_DIR" not in os.environ:
        from scripts.g1d.xense_gripper.cloth_runtime.prepare import prepare

        scene = str(TASK_ENV.eval_cfg["config_name"]).removeprefix("aurora30_cloth_")
        prepare(scene, output / "plan")
        os.environ["AURORA_CLOTH_PLAN_DIR"] = str(output / "plan")
        os.environ["TWOFOLD_SCENE_PROFILE"] = str(output / "plan/scene_profile.json")
    (output / "scene_profile.json").write_bytes(Path(os.environ["TWOFOLD_SCENE_PROFILE"]).read_bytes())
    from scripts.g1d.xense_gripper.cloth_runtime import demo, first_fold_midline, second_fold_corners
    from scripts.g1d.xense_gripper.cloth_runtime.contact_kinematic_grasp import ContactKinematicGrasp
    from scripts.g1d.xense_gripper.cloth_runtime.contact_probe import ContactProbe
    from scripts.g1d.xense_gripper.cloth_runtime.timing import speed_scale
    from scripts.g1d.xense_gripper.cloth_runtime.towel_demo_recording import DemoRecorder

    env = TASK_ENV
    output = Path(os.environ["AURORA_EPISODE_DIR"])
    env.run_dest = output
    frames, phases, held, hands, joints = [], [], [], [], []
    failure, recorder, grasp, probe, tactile, contacts = None, None, None, None, None, None
    try:
        view, garment = env.grasp.view(0)
        masses = view.get_masses().detach().cpu().numpy()
        if not np.isfinite(masses).all() or not (masses > 0).all():
            raise RuntimeError("The registered towel must retain finite positive particle masses")
        (output / "cloth_physics.json").write_text(
            json.dumps(
                dict(
                    nodes=len(env.grasp.nodes(0)),
                    particle_mass_sum_kg=float(masses.sum()),
                    all_particle_masses_positive=True,
                    source_asset=garment.usd_path,
                    grasp_model="bilateral actual-gel-contact-qualified native no-slip attachments",
                    speed_scale=speed_scale(),
                    frame_hz=30,
                ),
                indent=2,
            )
        )
        probe = ContactProbe(env, output)
        grasp = ContactKinematicGrasp(env, probe, output)
        env.contact_grasp, env.grasp.update, env.grasp.held_nodes = grasp, grasp.update, grasp.held_nodes
        limiter, guard = demo.Limiter(env), SelfCollisionGuard(env)
        env.run_limiter = limiter
        from types import SimpleNamespace

        from pxr import PhysxSchema

        from scripts.datagen.original_phone_contacts import NativeContacts
        from scripts.g1d.xense_gripper.native_recording import NativeTactileRecorder, array

        particle_system = PhysxSchema.PhysxParticleSystem(garment.stage.GetPrimAtPath(garment.particle_system_path))
        radius = float(particle_system.GetSolidRestOffsetAttr().Get())
        if not np.isfinite(radius) or radius <= 0:
            raise RuntimeError("The native cloth collision radius is unavailable")
        contacts = NativeContacts(
            env, garment.mesh_prim_path, garment.mesh_prim_path, "/no_cradle", allow_particle_actors=True
        )
        monitor = SimpleNamespace(contacts=contacts, last_payload=contacts.sample())

        def world_pose():
            position, orientation = garment.get_world_pose()
            return np.r_[array(position).reshape(-1), array(orientation).reshape(-1)]

        tactile = NativeTactileRecorder(
            env,
            output / "recording",
            ("towel",),
            monitor=monitor,
            terminal_details=lambda: summary,
            instruction=(
                "Fold the towel across once and then orthogonally into four layers "
                "from both corners, release and retreat."
            ),
            expert_parameters=dict(source="registered Aurora V7 two-corner expert", control_budget_frames=3600),
            object_sources={
                "towel": dict(
                    actor_path=garment.mesh_prim_path,
                    world_pose=world_pose,
                    geometry=dict(
                        kind="particle_cloud",
                        collision_radius_m=radius,
                        particle_count=len(env.fold_rest),
                        triangles=np.load(Path(garment.usd_path).parent / "mesh.npz")["faces"].tolist(),
                    ),
                    particle_positions=lambda: env.grasp.nodes(0),
                    fixture_reactions=grasp.native_proxy.reaction_forces,
                )
            },
        )
        env.aurora_tactile_recorder = tactile
        capture_native_rgb(env)
        recorder = DemoRecorder(env, output, env.get_obs())
        for controller in (first_fold_midline.actions, second_fold_corners.actions):
            for action in controller(env, demo):
                abort = output / "abort.request.json"
                if abort.exists():
                    raise RuntimeError("Aurora cloth attempt interrupted " + abort.read_text())
                grasp.command(action, limiter.arms)
                executed = limiter(action)
                guard.check(executed, compliant_closing=True)
                recorder.before(executed)
                tactile.sample(executed, env.fold_phase)
                env.take_action(executed)
                monitor.last_payload = contacts.sample()
                capture_native_rgb(env)
                recorder.after(env.get_obs())
                probe.record()
                grasp.check_retention()
                frames.append(env.grasp.nodes(0).detach().cpu().numpy().copy())
                phases.append(env.fold_phase)
                held.append([len(group) for group in env.grasp.held_nodes(0)])
                hands.append([arm.grasp_point() for arm in limiter.arms])
                joints.append([arm.q() for arm in limiter.arms])
                (output / "progress.json").write_text(
                    json.dumps(
                        dict(
                            frames=len(frames),
                            phase=env.fold_phase,
                            held=held[-1],
                            simulation_seconds=len(frames) / 30,
                        )
                    )
                )
                smoke = int(os.environ.get("AURORA_CLOTH_SMOKE_STEPS", "0"))
                if smoke and len(frames) >= smoke:
                    raise RuntimeError("Aurora cloth integration smoke completed")
                if env.is_episode_end():
                    break
            if env.is_episode_end():
                break
            if controller is first_fold_midline.actions:
                rest = env.fold_rest
                nodes = frames[-1]
                target = np.c_[rest[:, 0], np.abs(rest[:, 1])]
                shift = np.median(nodes[:, :2] - target, axis=0)
                error = float(np.quantile(np.linalg.norm(nodes[:, :2] - shift - target, axis=1), 0.95))
                ratio = np.ptp(nodes[:, :2], axis=0) / np.ptp(rest[:, :2], axis=0)
                if error > 0.035 or not 0.3 < ratio[1] < 0.7:
                    raise RuntimeError("First fold material geometry has not completed")
    except Exception as error:
        failure = repr(error)
        traceback.print_exc()
    finally:
        successful = bool(failure is None and env.end_flag[0] and env.success[0] and env.fold_hold >= 30)
        summary = dict(
            frames=len(frames),
            phase=env.fold_phase,
            task_success=successful,
            metrics=getattr(env, "fold_metrics", {}),
            abort_reason=failure,
            grasp_model="bilateral actual-gel-contact-qualified native no-slip attachments",
            controller_version="aurora-v7-two-corner-fold-v1",
            speed_scale=speed_scale(),
        )
        if probe is not None:
            probe.save()
        if grasp is not None:
            grasp.save()
        if frames:
            np.savez_compressed(
                output / "trace.npz", trajectory=frames, phase=phases, held=held, hands=hands, arm_joints=joints
            )
        (output / "summary.json").write_text(json.dumps(summary, indent=2))
        if recorder is not None:
            recorder.finish(summary)
        env.success[0], env.end_flag[0] = successful, True
        if tactile is not None:
            tactile.close(len(frames))
        if contacts is not None:
            contacts.close()
        (output / "native_outcome.json").write_text(
            json.dumps(
                dict(
                    frames=len(frames),
                    controller_completed=failure is None,
                    controller_error=failure,
                    native_task_success=successful,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    gpu = int(os.environ.get("AURORA_PHYSICAL_GPU", "0"))
    scripted_demo.main(
        extra_kit_args=f"--/renderer/activeGpu={gpu} --/renderer/multiGpu/enabled=false --/physics/cudaDevice=0",
        policy_module="scripts.g1d.xense_gripper.cloth_expert",
    )
