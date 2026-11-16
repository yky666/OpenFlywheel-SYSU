"""Run the original phone expert with registered Aurora geometry and tactile data."""

import json
import os
from pathlib import Path
import traceback

from scripts.datagen.original_phone_expert import actions
from scripts.g1d import scripted_demo as demo
from scripts.g1d.xense_gripper.expert import SelfCollisionGuard, capture_native_rgb
from scripts.g1d.xense_gripper.native_recording import NativeTactileRecorder, unintended_room_contacts


def eval_one_episode(TASK_ENV, model_client):
    if TASK_ENV.task_name != "g1d_put_phone_into_the_box":
        raise ValueError("The Aurora phone executor requires the registered phone-box task")
    output = Path(os.environ["AURORA_EPISODE_DIR"])
    os.environ["ORIGINAL_PHONE_RUN"] = str(output)
    monitor = TASK_ENV.phone_monitor
    try:
        monitor.update()
        recorder = NativeTactileRecorder(
            TASK_ENV,
            output / "recording",
            labels=("phone", "box", "cradle"),
            monitor=monitor,
            terminal_details=monitor.summary,
            instruction="Pick up the phone with the right gripper and place it inside the box, then release it.",
            expert_parameters=dict(
                original_control_budget_frames=int(TASK_ENV.step_lim),
                control_budget_frames=int(TASK_ENV.step_lim),
                source="original_phone_expert with registered Aurora TCP, jaw direction and native gel contacts",
            ),
        )
    except Exception as error:
        TASK_ENV.success[0], TASK_ENV.end_flag[0] = False, True
        (output / "native_outcome.json").write_text(
            json.dumps(
                dict(
                    frames=0,
                    controller_completed=False,
                    controller_error=repr(error),
                    stage="recorder_initialization",
                    native_task_success=False,
                ),
                indent=2,
            )
        )
        raise
    TASK_ENV.aurora_tactile_recorder = recorder
    count, completed, failure = 0, False, None
    iterator = None
    try:
        guard = SelfCollisionGuard(TASK_ENV)
        iterator = actions(TASK_ENV)
        # The original phone expert holds both arms through the normal motor API.
        # Keep the auxiliary body targets at their measured initial positions.
        names = list(recorder.key.joint_names)
        joints = demo.as_np(recorder.key.data.joint_pos[0])
        body = dict(
            waist_joint_state=[float(joints[names.index(name)]) for name in ("torso_Joint", "Yaw_Joint")],
            lift_joint_state=[sum(float(joints[names.index(name)]) for name in ("LZ_mt_Joint", "LZ_it_Joint"))],
        )
        capture_native_rgb(TASK_ENV)
        for action in iterator:
            abort = output / "abort.request.json"
            if abort.exists():
                raise RuntimeError("Aurora phone attempt interrupted " + abort.read_text())
            # Auxiliary positions are used only to check the fixed-base geometry.
            guard.check(action | body, compliant_closing=True)
            recorder.sample(action, getattr(TASK_ENV, "original_phone_expert_phase", "phone_expert"))
            TASK_ENV.take_action(action)
            count += 1
            capture_native_rgb(TASK_ENV)
            contacts = unintended_room_contacts(monitor.last_payload, recorder.robot_link_names)
            if contacts:
                raise RuntimeError("Native robot-room contact rejected " + json.dumps(contacts[:4]))
            if TASK_ENV.is_episode_end() or count >= int(TASK_ENV.step_lim):
                break
        failure = getattr(TASK_ENV, "original_phone_expert_failure", None)
        completed = failure is None
        if not TASK_ENV.end_flag[0]:
            TASK_ENV.success[0] = False
            TASK_ENV.end_flag[0] = True
    except Exception as error:
        failure = repr(error)
        TASK_ENV.success[0], TASK_ENV.end_flag[0] = False, True
        traceback.print_exc()
    finally:
        try:
            if iterator is not None:
                iterator.close()
        except Exception as error:
            failure = repr(error)
            completed = False
            TASK_ENV.success[0], TASK_ENV.end_flag[0] = False, True
            traceback.print_exc()
        rgb_error = None
        try:
            last_rgb = getattr(TASK_ENV, "aurora_last_rgb_time_s", None)
            if last_rgb is None or abs(last_rgb - float(TASK_ENV.sim.sim.current_time)) > 1e-7:
                capture_native_rgb(TASK_ENV, terminal=True)
        except Exception as error:
            rgb_error = repr(error)
            traceback.print_exc()
        try:
            recorder.close(count)
        except Exception as error:
            failure = "Native recording finalization failed " + repr(error)
            completed = False
            TASK_ENV.success[0], TASK_ENV.end_flag[0] = False, True
            traceback.print_exc()
        result = dict(
            frames=count,
            controller_completed=completed,
            controller_error=failure,
            terminal_rgb_error=rgb_error,
            task_end_flag=bool(TASK_ENV.end_flag[0]),
            native_task_success=bool(TASK_ENV.success[0]) if TASK_ENV.end_flag[0] else None,
        )
        (output / "native_outcome.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    demo.main(policy_module="scripts.g1d.xense_gripper.phone_expert")
