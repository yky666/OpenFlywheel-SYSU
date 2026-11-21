"""Run source folder and screw experts with registered Aurora tools and native tactile data."""

import json
import os
from pathlib import Path
import traceback
from types import SimpleNamespace

from scripts.datagen.original_phone_contacts import NativeContacts
from scripts.g1d import scripted_demo as demo
from scripts.g1d.xense_gripper.expert import SelfCollisionGuard, capture_native_rgb
from scripts.g1d.xense_gripper.native_recording import NativeTactileRecorder, array, unintended_room_contacts


def native_body_sources(obj, labels):
    def pose(label):
        value = array(obj.body_view.get_transforms()).reshape(len(obj.names), 7)[obj.names.index(label)]
        return [*value[:3], value[6], *value[3:6]]

    return {
        label: dict(actor_path=obj.usd_prim_path + "/" + label, world_pose=lambda label=label: pose(label))
        for label in labels
    }


def eval_one_episode(TASK_ENV, model_client):
    if TASK_ENV.task_name not in {"g1d_folder_return", "g1d_folder_return_to_rack", "g1d_bimanual_unscrew"}:
        raise ValueError("The source Aurora executor requires its registered folder or screw task")
    output = Path(os.environ["AURORA_EPISODE_DIR"])
    recorder = contacts = iterator = None
    episode = None
    count, completed, failure, rgb_error = 0, False, None, None
    try:
        lm = TASK_ENV.scene_manager.layout_manager
        if TASK_ENV.task_name in {"g1d_folder_return", "g1d_folder_return_to_rack"}:
            if TASK_ENV.task_name == "g1d_folder_return_to_rack":
                from scripts.g1d.rack_native import Episode
            else:
                from scripts.g1d.folder_runtime.expert import Episode

            TASK_ENV.ensure_folder_measurements()
            folder = lm.get_scene_object(0, lm.get_instance_name(0, "folder"))
            labels = ("folder", "file_rack") if TASK_ENV.task_name == "g1d_folder_return_to_rack" else ("folder",)
            object_sources = None
            first = second = folder.usd_prim_path
            instruction = (
                (
                    "Pick up the folder with the right gripper, place it in the middle slot "
                    "of the blue three-slot rack and release it."
                )
                if TASK_ENV.task_name == "g1d_folder_return_to_rack"
                else "Pick up the folder with the right gripper, return it to its marked home and release it."
            )
        else:
            from scripts.g1d.unscrew_runtime.expert import Episode

            TASK_ENV.ensure_measurements()
            obj = lm.get_scene_object(0, lm.get_instance_name(0, "bottle"))
            labels = ("bottle", "cap")
            object_sources = native_body_sources(obj, labels)
            first, second = (object_sources[label]["actor_path"] for label in labels)
            instruction = "Hold the bottle with the left gripper, unscrew its cap with the right and place the cap."
        contacts = NativeContacts(TASK_ENV, first, second, first)
        monitor = SimpleNamespace(contacts=contacts, last_payload=contacts.sample())
        recorder = NativeTactileRecorder(
            TASK_ENV,
            output / "recording",
            labels=labels,
            object_sources=object_sources,
            monitor=monitor,
            terminal_details=lambda: episode.summary() if episode is not None else dict(initialization_failed=True),
            instruction=instruction,
            expert_parameters=dict(
                source="registered source expert",
                staged_idle_arm_clearance=os.environ.get("AURORA_STAGED_IDLE_ARM_CLEARANCE") == "1",
                original_control_budget_frames=int(TASK_ENV.step_lim),
                control_budget_frames=int(TASK_ENV.step_lim),
            ),
        )
        TASK_ENV.aurora_tactile_recorder = recorder
        guard = SelfCollisionGuard(TASK_ENV)
        names = list(recorder.key.joint_names)
        joints = demo.as_np(recorder.key.data.joint_pos[0])
        body = dict(
            waist_joint_state=[float(joints[names.index(name)]) for name in ("torso_Joint", "Yaw_Joint")],
            lift_joint_state=[sum(float(joints[names.index(name)]) for name in ("LZ_mt_Joint", "LZ_it_Joint"))],
        )
        capture_native_rgb(TASK_ENV)
        episode = Episode(TASK_ENV)
        iterator = episode.actions()
        for action in iterator:
            abort = output / "abort.request.json"
            if abort.exists():
                raise RuntimeError("Aurora source-task attempt interrupted " + abort.read_text())
            guard.check(body | action, compliant_closing=True)
            recorder.sample(action, episode.controller.phase)
            TASK_ENV.take_action(action)
            count += 1
            monitor.last_payload = contacts.sample()
            capture_native_rgb(TASK_ENV)
            room = unintended_room_contacts(monitor.last_payload, recorder.robot_link_names)
            if room:
                raise RuntimeError("Native robot-room contact rejected " + json.dumps(room[:4]))
            episode.step()
            if episode.done or TASK_ENV.is_episode_end() or count >= int(TASK_ENV.step_lim):
                break
        failure = episode.failure
        completed = bool(episode.done and failure is None)
        if failure is not None or not completed:
            TASK_ENV.success[0] = False
        TASK_ENV.end_flag[0] = True
    except Exception as error:
        failure = repr(error)
        TASK_ENV.success[0], TASK_ENV.end_flag[0] = False, True
        traceback.print_exc()
    finally:
        if iterator is not None:
            iterator.close()
        if recorder is not None:
            try:
                capture_native_rgb(TASK_ENV, terminal=True)
            except Exception as error:
                rgb_error = repr(error)
            try:
                recorder.close(count)
            except Exception as error:
                failure = "Native recording finalization failed " + repr(error)
                completed = False
                TASK_ENV.success[0] = False
                traceback.print_exc()
        if contacts is not None:
            contacts.close()
        (output / "native_outcome.json").write_text(
            json.dumps(
                dict(
                    frames=count,
                    controller_completed=completed,
                    controller_error=failure,
                    terminal_rgb_error=rgb_error,
                    task_end_flag=bool(TASK_ENV.end_flag[0]),
                    native_task_success=bool(TASK_ENV.success[0]),
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    demo.main(policy_module="scripts.g1d.xense_gripper.source_expert")
