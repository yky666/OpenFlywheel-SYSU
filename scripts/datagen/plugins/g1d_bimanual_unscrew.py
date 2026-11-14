"""Standard 16-channel, three-camera native Nongfu unscrew collection plugin."""

import json

import numpy as np

from scripts.g1d.unscrew_runtime.expert import Episode as Episode, ReplayEpisode as ReplayEpisode
from scripts.g1d.unscrew_runtime.judge import Judge
from scripts.g1d.unscrew_runtime.motion_quality import initial_cap_grasp_quality
from scripts.g1d.unscrew_runtime.tabletop_screw import reconstruct, task_spec

TASK = "g1d_bimanual_unscrew"
ACCEPTANCE = "nongfu_2turn_5p4mm_f32_grasp5deg_native_v4"
STEP_LIM = 5400  # 90 s estimate plus 90 s margin for repeated low-angle regrasping
HOLD = 1  # the bound independent judge already requires 30 final stable controls
TAIL = 0


def audit(privileged, quality):
    trace = json.loads(bytes(np.asarray(privileged["native_trace_json"], dtype=np.uint8)))
    frames = trace["frames"]
    if len(frames) != quality["frames"] or not frames:
        raise AssertionError("Missing native control frames")
    import hashlib
    from pathlib import Path

    from env.global_configs import ASSETS_PATH
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry
    from scripts.g1d.unscrew_runtime.tabletop_room_clearance import RoomClearance, measured_robot_meshes

    urdf = Path(ASSETS_PATH) / "Robots/g1d/g1d_dex1.urdf"
    if hashlib.sha256(urdf.read_bytes()).hexdigest() != trace["robot_urdf_sha256"]:
        raise AssertionError("Source robot geometry binding changed")
    geometry = RobotGeometry(urdf)
    room = RoomClearance(geometry, trace["room_colliders"])
    judge = Judge(task_spec())
    for expected, frame in enumerate(frames):
        if frame["step"] != expected:
            raise AssertionError("Noncontiguous native steps")
        raw = frame["metrics"]["raw"]
        samples = raw["substep_contacts"]
        if len(samples) != 10 or any(s["control_step"] != expected or s["sensor_error"] for s in samples):
            raise AssertionError("Missing/cross-frame native physics contact samples")
        metrics = reconstruct(raw, trace["geometry"])
        for side in ("left", "right"):
            tracking = frame["tracking"][side]
            if tracking["position_error_m"] > 0.002 or tracking["orientation_error_deg"] > 2:
                raise AssertionError("Native TCP tracking failed")
        clearance = room.check(measured_robot_meshes(geometry, frame["native_link_poses"]))
        if not clearance["passed"]:
            raise AssertionError("Native whole-robot room clearance failed")
        judge.update(metrics, expected)
    if not judge.success:
        raise AssertionError("Independent original-source protocol failed: " + str(judge.result()))
    grasp = initial_cap_grasp_quality(frames)
    if not grasp["passed"]:
        raise AssertionError("Native initial cap-grasp posture failed: " + str(grasp))
    return dict(
        independent_native_success=True, native_cap_grasp_quality=grasp, frames=len(frames), judgement=judge.result()
    )
