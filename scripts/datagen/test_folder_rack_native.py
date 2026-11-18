"""Rack mode rejects wrong slots and unobserved support, and turns the grasp upward."""

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.datagen.test_folder_shape import A4FolderCriteria
from scripts.g1d.folder_runtime.expert import adapted
from scripts.g1d.rack_native import RackTelemetry, controller_module, reconstruct


def fixture():
    A4FolderCriteria.setUpClass()
    case = A4FolderCriteria()
    raw = case.raw()
    raw.update(
        folder_pose=[0, 0, 0.844, 0.5, -0.5, -0.5, 0.5],
        folder_home_pose=[0, 0, 0.8175, 1, 0, 0, 0],
        rack_pose=[0, 0, 0.8175, 1, 0, 0, 0],
        rack_support_impulse=[0, 0, 0.006],
        rack_contact_error=None,
        hand_collision_vertices_world=[[1, 1, 1], [1.1, 1.1, 1.1]],
    )
    return raw, case.shape


def test_middle_slot_requires_filtered_rack_contact():
    raw, profile = fixture()
    metrics = reconstruct(raw, profile)
    assert metrics["folder"]["inside_target"]
    assert metrics["folder"]["supported"]
    assert metrics["folder"]["released"]
    raw["rack_support_impulse"] = [0, 0, 0]
    assert not reconstruct(raw, profile)["folder"]["supported"]


def test_wrong_slot_and_nearby_hand_rejected():
    raw, profile = fixture()
    raw["folder_pose"][0] = -0.083
    assert not reconstruct(raw, profile)["folder"]["inside_target"]
    raw["folder_pose"][0] = 0
    raw["hand_collision_vertices_world"] = [[0, 0, 1.02], [0.01, 0.01, 1.03]]
    assert not reconstruct(raw, profile)["folder"]["released"]


def test_rack_expert_preserves_suspended_native_bridge():
    from scripts.g1d.rack_native import motion_profile

    original = adapted().DesktopFolder
    legacy = dict(motion_profile(), transport_strategy="cartesian", lift_assist_m=0)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=legacy):
        module = controller_module()
    assert original.goal_label == "folder_home"
    assert module.DesktopFolder.goal_label == "file_rack"
    controller = module.DesktopFolder.__new__(module.DesktopFolder)
    raw, profile = fixture()
    folder = np.array([0.0, -0.48, 0.688, 1, 0, 0, 0])
    rack = np.array([0.28, -0.30, 0.8175, 1, 0, 0, 0])
    grip = folder[:3] + [0, -0.15, 0]
    controller.t = SimpleNamespace(
        pose=lambda label: folder if label == "folder" else rack, table=0.68, profile=profile
    )
    controller.arm = SimpleNamespace(
        pose=lambda: (grip, Rotation.identity()), grasp_point=lambda: grip, arm_key="right", grip_key="gripper"
    )
    controller.robot = SimpleNamespace(grip={"gripper": [0.4]}, hold={"right": np.zeros(7)})
    controller.allowed = []
    plans = []

    def move(point, rotation, count, phase, **kwargs):
        plans.append((np.asarray(point), rotation, phase))
        yield {"phase": phase}

    def hold(count, phase, **kwargs):
        yield {"phase": phase}

    def emit(*args, **kwargs):
        yield {"phase": "release"}

    controller.move, controller.hold, controller.emit = move, hold, emit
    actions = list(controller.transfer_to_goal())
    assert actions
    lower = next(plan for plan in plans if plan[2] == "lower_to_home")
    assert lower[1].apply([0, -0.15, 0])[2] > 0.149
    # The original grasped edge is 10 mm below the folder top, above the rack back.
    assert lower[0][2] > rack[2] + 0.275 / 2


def test_native_body_batch_keeps_link_pose_dimensions():
    from scripts.g1d.folder_runtime.telemetry import FolderTelemetry

    raw, profile = fixture()
    telemetry = RackTelemetry.__new__(RackTelemetry)
    poses = np.array([[[0, 0, 0, 1, 0, 0, 0], [1, 1, 1, 1, 0, 0, 0]]], dtype=float)
    telemetry.key = SimpleNamespace(
        joint_names=["LZ_mt_Joint", "LZ_it_Joint"],
        data=SimpleNamespace(body_link_pose_w=poses, joint_pos=np.zeros((1, 2)), joint_vel=np.zeros((1, 2))),
    )
    telemetry.hand_points = {1: np.array([[0, 0, 0], [0.1, 0.1, 0.1]])}
    telemetry.binding, telemetry.profile = {}, profile
    telemetry.hand_model, telemetry.hand_urdf_sha256 = "g1d", "test"
    telemetry.key.body_names = ["base", "right_hand"]
    telemetry.pose = lambda label: np.asarray(raw["rack_pose"])
    telemetry.rack_contact = SimpleNamespace(get_contact_force_matrix=lambda dt: np.array([[[0, 0, 0.006]]]))
    with patch.object(FolderTelemetry, "measure", return_value={"raw": raw}):
        measured = telemetry.measure()
    np.testing.assert_allclose(measured["raw"]["hand_bounds_world"], [[1, 1, 1], [1.1, 1.1, 1.1]])
    assert measured["folder"]["supported"]


def test_joint_turn_certificate_includes_carried_folder():
    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import certify_joint_path

    payload = [{"name": "folder"}]
    seen = []

    def segment(*args, carried=(), allowed_pairs=()):
        seen.append((carried, allowed_pairs))
        return True, {"samples": 2}

    planner = SimpleNamespace(
        q={"joint": 0.0},
        names=["joint"],
        limits=np.array([[-1.0, 1.0]]),
        hz=30,
        velocity=0.45,
        acceleration=1.5,
        base=[0, 0, 0, 1, 0, 0, 0],
        side="right",
        obstacles=[],
        carried=payload,
        sigma_min=lambda q: 0.1,
        geometry=SimpleNamespace(certify_segment=segment),
    )
    allowed = [("finger", "folder")]
    plan = certify_joint_path(planner, [[0.01]], allowed_pairs=allowed)
    assert plan["geometry_certified"]
    assert seen and all(item is payload and pairs is allowed for item, pairs in seen)


def test_column_translation_is_included_in_swept_displacement():
    import xml.etree.ElementTree as ET

    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = SimpleNamespace(
        active_prefixes={},
        margin=0.003,
        root=ET.fromstring('<robot><joint name="LZ_mt_Joint" type="prismatic" /></robot>'),
        clear=lambda *args: (True, {}),
    )
    before = {"right_wrist_joint": 0.0, "LZ_mt_Joint": 0.0}
    after = {"right_wrist_joint": 0.0, "LZ_mt_Joint": 0.006}
    clear, certificate = RobotGeometry.certify_segment(geometry, before, after, [0, 0, 0, 1, 0, 0, 0], "right")
    assert clear
    assert certificate["samples"] >= 5
    assert certificate["displacement_bound_m"] <= 0.0015


def test_replay_recovers_its_recorded_column_motion_profile(tmp_path, monkeypatch):
    import json

    from scripts.g1d.rack_native import motion_profile

    monkeypatch.delenv("RACK_MOTION_PROFILE", raising=False)
    monkeypatch.delenv("ROBODOJO_REPLAY", raising=False)
    profile = motion_profile()
    profile.update(transport_strategy="joint", lift_assist_m=0.2, place_endpoint_seed=[0.0] * 7)
    source = tmp_path / "episode_000000.json"
    source.write_text(json.dumps({"rack_motion_profile": profile}))
    monkeypatch.setenv("ROBODOJO_REPLAY", json.dumps({"episodes": {"0": str(source.with_suffix(".hdf5"))}}))
    assert motion_profile() == profile


def test_rack_can_hold_constant_grasp_pressure_without_changing_legacy_default():
    from scripts.g1d.rack_native import motion_profile

    parameters = motion_profile()
    parameters["freeze_carry_pressure"] = True
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        module = controller_module()
    assert not module.DesktopFolder.adaptive_carry_pressure
    assert adapted().DesktopFolder.adaptive_carry_pressure


def test_column_entry_is_emitted_before_the_recorded_arm_expert():
    from scripts.g1d.rack_native import motion_profile

    parameters = motion_profile()
    parameters.update(entry_lift_m=0.0, lift_assist_m=0.2)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        module = controller_module()
    controller = module.DesktopFolder.__new__(module.DesktopFolder)
    controller.entry_lift = 0.0
    controller.lift_position = lambda: 0.035
    requests = []

    def lift(height, count, phase, carry):
        requests.append((height, count, phase, carry))
        yield {"phase": phase}

    controller.lift_to = lift
    parent = module.DesktopFolder.__mro__[1]
    with patch.object(parent, "run", lambda self: iter([{"phase": "arm_expert"}])):
        actions = list(controller.run())
    assert [action["phase"] for action in actions] == ["rack_column_entry", "arm_expert"]
    assert requests[0][0] == 0.0 and not requests[0][3]
    assert 1.875 * 0.035 * 30 / requests[0][1] <= 0.05


def test_carried_rrt_rejects_edges_that_only_pass_coarse_samples():
    import pytest

    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, plan_joint_entry

    sweeps = []

    def segment(before, after, *args, **kwargs):
        sweeps.append((before, after))
        return False, {"kind": "carried_object_scene_clearance", "samples": 3}

    planner = SimpleNamespace(
        q={"joint": 0.0},
        names=["joint"],
        limits=np.array([[-1.0, 1.0]]),
        hz=30,
        velocity=0.45,
        acceleration=1.5,
        base=[0, 0, 0, 1, 0, 0, 0],
        side="right",
        obstacles=[],
        carried=[{"name": "folder"}],
        sigma_min=lambda q: 0.1,
        geometry=SimpleNamespace(clear=lambda *args, **kwargs: (True, {}), certify_segment=segment),
    )
    with pytest.raises(JointEntryFailure, match="RRT candidate edge failed full carried sweep"):
        plan_joint_entry(planner, [0.2], allow_rrt=True, max_iterations=3)
    assert len(sweeps) > 1


def test_joint_rrt_does_not_shortcut_through_rejected_singularity():
    import pytest

    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, plan_joint_entry

    planner = SimpleNamespace(
        q={"joint": 0.0},
        names=["joint"],
        limits=np.array([[-1.0, 1.0]]),
        hz=30,
        velocity=0.45,
        acceleration=1.5,
        base=[0, 0, 0, 1, 0, 0, 0],
        side="right",
        obstacles=[],
        carried=[],
        sigma_min=lambda q: 0.0 if 0.08 < q[0] < 0.16 else 0.1,
        geometry=SimpleNamespace(
            clear=lambda *args, **kwargs: (True, {}), certify_segment=lambda *args, **kwargs: (True, {"samples": 2})
        ),
    )
    for iterations in (0, 3):
        with pytest.raises(JointEntryFailure, match="Finite RRT search exhausted"):
            plan_joint_entry(planner, [0.2], allow_rrt=True, max_iterations=iterations, search_singularity=True)


def test_rack_joint_guides_require_finite_full_arm_targets(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(transport_strategy="joint", lift_assist_m=0.3, place_endpoint_seed=[0.0] * 7)
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for guides in [[[0.0] * 6], [[float("nan")] * 7]]:
        profile["transport_joint_waypoints"] = guides
        path.write_text(json.dumps(profile))
        with pytest.raises(ValueError, match="seven-joint waypoints"):
            motion_profile()
    profile["transport_joint_waypoints"] = [[0.0] * 7]
    path.write_text(json.dumps(profile))
    assert motion_profile()["transport_joint_waypoints"] == [[0.0] * 7]


def test_historical_counter_station_retains_nominal_arm_channels():
    import json

    from scripts.g1d.five_scene_tasks import ROOT, runtime_environment

    info = json.loads((ROOT / "env_cfg/robot/_robot_info.json").read_text())
    station = runtime_environment("g1d_counter")
    assert info[station] == info["g1d_counter"]
    assert info[station]["arm_dim"] == [7, 7]
    assert info[station]["ee_dim"] == [1, 1]


def test_replay_observer_supplies_native_arm_joint_order(tmp_path):
    import json

    from scripts.g1d.folder_runtime.prepare import prepare_observer

    names = [f"joint_{i}" for i in range(7)]
    positions = np.arange(7, dtype=float) / 10
    key = SimpleNamespace(
        joint_names=names,
        body_names=["AGV_link"],
        data=SimpleNamespace(
            joint_pos=positions[None], body_link_pose_w=np.array([[[0, 0, 0, 1, 0, 0, 0]]], dtype=float)
        ),
    )
    arm = SimpleNamespace(arm_key="right_arm_joint_state", cols=list(range(7)), key=key, q=lambda: positions)
    robot = SimpleNamespace(arms=[arm])
    with (
        patch("scripts.g1d.folder_runtime.prepare.capture", return_value=({"colliders": []}, {})),
        patch("scripts.g1d.folder_runtime.prepare.demo.Robot", return_value=robot),
        patch("scripts.g1d.folder_runtime.prepare.RobotGeometry", return_value=SimpleNamespace(colliders=[])),
    ):
        prepare_observer(object(), tmp_path, goal_label="file_rack")
    prefix = json.loads((tmp_path / "input_approach.json").read_text())
    assert prefix["joint_names"] == names
    assert prefix["observer_only"] and prefix["arm"] == "right"
    assert prefix["motor"] == [positions.tolist()]


def test_transport_pressure_is_ramped_before_joint_carry():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(
        transport_strategy="joint",
        lift_assist_m=0,
        place_endpoint_seed=[0.0] * 7,
        transport_preload_m=0.002,
        transport_pressure_steps=3,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        module = controller_module()
    controller = module.DesktopFolder.__new__(module.DesktopFolder)
    controller.arm = SimpleNamespace(
        arm_key="arm",
        grip_key="grip",
        robot=SimpleNamespace(
            gripper_joint_indices=[0, 1], gripper_scale=[0, 1], gripper_move={"sign": 1, "mimic": [None, 1, 0]}
        ),
    )
    controller.key = SimpleNamespace(data=SimpleNamespace(joint_pos=np.array([[0.1, 0.1]])))
    controller.robot = SimpleNamespace(grip={"grip": [0.8]}, hold={"arm": np.zeros(7)})
    controller.allowed = []
    requests = []

    def emit(target, grip, phase, **kwargs):
        requests.append((grip, phase, kwargs))
        yield {"phase": phase}

    controller.emit = emit
    controller.hold = lambda count, phase, **kwargs: iter([{"phase": phase}])
    controller.joint_transfer_to_slot = lambda: iter([{"phase": "transport"}])
    controller.release_from_slot = lambda: iter([{"phase": "release"}])
    with patch("scripts.g1d.rack_native.preload_opening", return_value=0.7):
        actions = list(controller.transfer_to_goal())
    np.testing.assert_allclose([r[0] for r in requests], [0.8, 0.75, 0.7])
    assert all(r[2]["carry"] for r in requests)
    assert [a["phase"] for a in actions][-3:] == ["rack_transport_pressure_settle", "transport", "release"]
    assert controller.preload == 0.002


def test_rack_grasp_height_is_bounded_and_replayable(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for offset in (0.016, float("nan")):
        path.write_text(json.dumps(dict(profile, grasp_vertical_offset_m=offset)))
        with pytest.raises(ValueError, match="Vertical grasp"):
            motion_profile()
    path.write_text(json.dumps(dict(profile, grasp_vertical_offset_m=-0.007)))
    assert motion_profile()["grasp_vertical_offset_m"] == -0.007


def test_rack_liftoff_retiming_preserves_legacy_default():
    from scripts.g1d.folder_runtime.controller import DesktopFolder
    from scripts.g1d.rack_native import motion_profile

    assert DesktopFolder.lift_clearance_steps == 100
    profile = motion_profile()
    profile["lift_clearance_steps"] = 220
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        module = controller_module()
    assert module.DesktopFolder.lift_clearance_steps == 220


def test_turn_feedback_pressure_is_opt_in_and_bounded(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for value in (-0.001, 0.013, float("nan")):
        path.write_text(json.dumps(dict(profile, transport_feedback_preload_m=value)))
        with pytest.raises(ValueError, match="Transport feedback preload"):
            motion_profile()
    path.write_text(json.dumps(dict(profile, transport_feedback_preload_m=0.00075)))
    assert motion_profile()["transport_feedback_preload_m"] == 0.00075


def test_turn_feedback_starts_after_column_raise():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(transport_strategy="joint", lift_assist_m=0.3, transport_feedback_preload_m=0.00075)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        module = controller_module()
    controller = module.DesktopFolder.__new__(module.DesktopFolder)
    controller.placement_lift = 0
    controller.preload = 0.001
    controller.adaptive_carry_pressure = False
    controller.lift_position = lambda: 0
    observed = []

    def lift(*args, **kwargs):
        observed.append((args[2], controller.adaptive_carry_pressure))
        yield {}

    def transfer():
        observed.append(("turn", controller.adaptive_carry_pressure, controller.preload))
        yield {}

    controller.lift_to = lift
    controller.joint_transfer_to_slot = transfer
    controller.release_from_slot = lambda: iter([{}])
    list(controller.transfer_to_goal())
    assert observed[0] == ("rack_column_raise", False)
    assert observed[1] == ("turn", True, 0.00075)


def test_feedback_slew_only_tightens_legacy_rate(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.folder_runtime.controller import DesktopFolder
    from scripts.g1d.rack_native import motion_profile

    assert DesktopFolder.carry_pressure_slew_m == 0.0001
    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for value in (0, -0.00001, 0.00011, float("nan")):
        path.write_text(json.dumps(dict(profile, transport_feedback_slew_m=value)))
        with pytest.raises(ValueError, match="Transport pressure slew"):
            motion_profile()
    path.write_text(json.dumps(dict(profile, transport_feedback_slew_m=0.00001)))
    with patch("scripts.g1d.rack_native.motion_profile", return_value=motion_profile()):
        cls = controller_module().DesktopFolder
    assert cls.carry_pressure_slew_m == 0.00001


def test_feedback_settle_is_before_carry_and_preserves_control_limits():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(
        transport_strategy="joint",
        lift_assist_m=0.3,
        transport_feedback_preload_m=0.002,
        transport_feedback_slew_m=0.00001,
        transport_feedback_settle_steps=120,
        column_lower_steps=240,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.placement_lift = 0
    c.lift_position = lambda: 0.3
    calls = []

    def lift(height, count, phase, **kwargs):
        calls.append((phase, count))
        yield {}

    def hold(count, phase, **kwargs):
        calls.append((phase, count, c.adaptive_carry_pressure, c.preload))
        yield {}

    def transfer():
        calls.append(("turn",))
        yield {}

    c.lift_to, c.hold, c.joint_transfer_to_slot = lift, hold, transfer
    c.release_from_slot = lambda: iter([{}])
    list(c.transfer_to_goal())
    assert calls[1] == ("rack_feedback_pressure_settle", 120, True, 0.002)
    assert calls[2] == ("turn",)
    assert calls[3] == ("lower_to_home", 240)


def test_transit_height_preserves_measured_grasp_prefix():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(
        transport_strategy="joint",
        lift_assist_m=0.3,
        column_raise_height_m=0.38,
        column_lower_steps=240,
        release_column_clearance_m=0,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.placement_lift = 0.06
    c.lift_position = lambda: 0.38
    calls = []

    def lift(height, count, phase, **kwargs):
        calls.append((phase, height, count))
        yield {}

    c.lift_to = lift
    c.joint_transfer_to_slot = lambda: iter([{}])
    c.release_from_slot = lambda: iter([{}])
    list(c.transfer_to_goal())
    assert calls[0][1] == 0.38
    assert calls[1] == ("lower_to_home", 0.06, 240)


def test_transit_height_keeps_native_stroke_bounds(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for height in (-0.01, 0.43, float("nan")):
        path.write_text(json.dumps(dict(profile, column_raise_height_m=height)))
        with pytest.raises(ValueError, match="Transit column height"):
            motion_profile()


def test_established_pressure_can_be_frozen_before_arm_motion():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(
        transport_strategy="joint",
        lift_assist_m=0,
        transport_feedback_preload_m=0.002,
        transport_feedback_settle_steps=60,
        transport_feedback_freeze_after_settle=True,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    observed = []

    def hold(count, phase, **kwargs):
        observed.append((phase, count, c.adaptive_carry_pressure))
        yield {}

    def transfer():
        observed.append(("turn", c.adaptive_carry_pressure))
        yield {}

    c.hold, c.joint_transfer_to_slot = hold, transfer
    c.release_from_slot = lambda: iter([{}])
    list(c.transfer_to_goal())
    assert observed == [("rack_feedback_pressure_settle", 60, True), ("turn", False)]


def test_post_turn_alignment_uses_fresh_pose_before_lowering():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(transport_strategy="joint", lift_assist_m=0.3, post_turn_alignment=True)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        cls = controller_module().DesktopFolder
    controller = cls.__new__(cls)
    controller.placement_lift = 0.095
    controller.lift_position = lambda: 0.38
    calls = []

    def lift(height, count, phase, **kwargs):
        calls.append(phase)
        yield {}

    def transfer(*, align=False):
        calls.append("alignment" if align else "transport")
        yield {}

    controller.lift_to = lift
    controller.joint_transfer_to_slot = transfer
    controller.release_from_slot = lambda: iter([{}])
    list(controller.transfer_to_goal())
    assert calls == ["rack_column_raise", "transport", "alignment", "lower_to_home"]


def test_release_clearance_raises_only_the_final_column_stop():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(
        transport_strategy="joint",
        lift_assist_m=0.3,
        column_raise_height_m=0.38,
        column_lower_steps=300,
        release_column_clearance_m=0.010,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        cls = controller_module().DesktopFolder
    controller = cls.__new__(cls)
    controller.placement_lift = 0.095
    controller.lift_position = lambda: 0.38
    calls = []

    def lift(height, count, phase, **kwargs):
        calls.append((phase, height, count))
        yield {}

    controller.lift_to = lift
    controller.joint_transfer_to_slot = lambda: iter([{}])
    controller.release_from_slot = lambda: iter([{}])
    list(controller.transfer_to_goal())
    assert calls[0][1] == 0.38
    assert calls[1] == ("lower_to_home", 0.105, 300)


def test_slot_depth_and_release_clearance_are_bounded(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(transport_strategy="joint", place_endpoint_seed=[0.0] * 7)
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for key, value in [
        ("slot_y_offset_m", 0.021),
        ("slot_y_offset_m", float("nan")),
        ("release_column_clearance_m", -0.001),
        ("release_column_clearance_m", 0.021),
    ]:
        path.write_text(json.dumps(dict(profile, **{key: value})))
        with pytest.raises(ValueError):
            motion_profile()
    path.write_text(json.dumps(dict(profile, slot_y_offset_m=0.004, release_column_clearance_m=0.010)))
    assert motion_profile()["slot_y_offset_m"] == 0.004


def test_scene_grasp_seed_is_validated_and_preserved(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    monkeypatch.delenv("ROBODOJO_REPLAY", raising=False)
    monkeypatch.delenv("RACK_MOTION_PROFILE", raising=False)
    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for invalid in ([0] * 6, [[0] * 7], [float("nan")] * 7):
        path.write_text(json.dumps(dict(profile, grasp_endpoint_seed=invalid)))
        with pytest.raises(ValueError, match="seven finite joint angles"):
            motion_profile()
    path.write_text(json.dumps(dict(profile, grasp_endpoint_seed=[0.1] * 7)))
    assert motion_profile()["grasp_endpoint_seed"] == [0.1] * 7


def test_recorded_column_prior_requires_matching_hash_and_native_bounds(tmp_path, monkeypatch):
    import hashlib
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    monkeypatch.delenv("RACK_MOTION_PROFILE", raising=False)
    monkeypatch.delenv("ROBODOJO_REPLAY", raising=False)
    profile = motion_profile()
    monkeypatch.setattr("scripts.g1d.rack_native.ROOT", tmp_path)
    prior_path, motion_path = tmp_path / "prior.json", tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(motion_path))
    valid = dict(motor=[0.1] * 7, height_m=0.22)
    for invalid in [
        dict(valid, height_m=0.421),
        dict(valid, height_m=float("nan")),
        dict(valid, motor=[0] * 6),
        dict(valid, motor=[float("nan")] * 7),
    ]:
        prior_path.write_text(json.dumps(dict(controls=[invalid])))
        binding = dict(path="prior.json", sha256=hashlib.sha256(prior_path.read_bytes()).hexdigest())
        motion_path.write_text(json.dumps(dict(profile, recorded_joint_column_prior=binding)))
        with pytest.raises(ValueError):
            motion_profile()
    prior_path.write_text(json.dumps(dict(controls=[valid])))
    binding = dict(path="prior.json", sha256=hashlib.sha256(prior_path.read_bytes()).hexdigest())
    motion_path.write_text(json.dumps(dict(profile, recorded_joint_column_prior=binding)))
    assert motion_profile()["recorded_joint_column_prior"] == binding
    prior_path.write_text("{}")
    with pytest.raises(ValueError, match="hash differs"):
        motion_profile()


def test_recorded_prior_retains_online_payload_checks_and_refits_native_grasp(tmp_path):
    import json

    from scripts.g1d.rack_native import motion_profile

    rows = [dict(motor=[0.1] * 7, height_m=0.22), dict(motor=[0.1001] * 7, height_m=0.2201)]
    prior = tmp_path / "prior.json"
    prior.write_text(json.dumps(dict(controls=rows)))
    parameters = dict(
        motion_profile(),
        recorded_joint_column_prior=dict(path=str(prior)),
        coordinated_slot=True,
        coordinated_slot_steps=300,
        coordinated_alignment_steps=100,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.g = SimpleNamespace(certify_segment=lambda *a, **k: (True, {}), world=lambda *a: ({}, {}))
    c.room = SimpleNamespace(check=lambda *a: {"passed": True})
    c.allowed, c.plans, c.out = [("finger", "folder")], [], tmp_path
    c.key = SimpleNamespace(joint_names=["q"], data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-1.0, 1.0]]])))
    c.arm = SimpleNamespace(
        arm_key="arm",
        grip_key="grip",
        pose=lambda: (np.zeros(3), Rotation.identity()),
        grasp_point=lambda: np.array([0, -0.15, 0.7]),
    )
    c.t = SimpleNamespace(
        pose=lambda label: np.array([0, 0, 0.7, 1, 0, 0, 0]),
        profile={"points": np.array([[0, -0.16, 0], [0, 0.16, 0]])},
    )
    c.placement_lift = 0.1
    c.robot = SimpleNamespace(grip={"grip": [0.4]}, hold={})
    c.guard = SimpleNamespace(prev_velocity={"arm": np.zeros(7)})
    c.lift_position = lambda: 0.22
    c.joints, c.base = lambda: {}, lambda: [0, 0, 0, 1, 0, 0, 0]
    c.command_joints = lambda *args: {}
    payload = [{"name": "native_folder"}]
    c.carried, c.obstacles = lambda: payload, lambda **kw: []
    calls = []

    def emit(target, grip, phase, **kwargs):
        calls.append((phase, kwargs))
        yield {}

    def coordinated(point, rotation, *, phase, control_count=None):
        calls.append((phase, parameters["coordinated_slot_steps"] if control_count is None else control_count))
        yield {}

    c.emit, c.coordinated_pose = emit, coordinated
    with (
        patch("scripts.g1d.unscrew_runtime.tabletop_planner.TabletopPlanner") as planner,
        patch(
            "scripts.g1d.unscrew_runtime.tabletop_joint_entry.certify_joint_path",
            return_value={"motor": [[0.1] * 7], "geometry_certified": True},
        ) as certificate,
    ):
        list(cls.joint_transfer_to_slot(c))
    assert planner.call_args.kwargs["carried"] is payload
    assert certificate.call_args.kwargs["allowed_pairs"] is c.allowed
    assert calls == [
        ("rack_shared_prior_entry", {"carry": True}),
        ("rack_shared_native_prior", {"carry": True}),
        ("rack_coordinated_slot", 300),
    ]


def test_optional_waist_channels_preserve_legacy_column_recording():
    from scripts.datagen.plugins.g1d_folder_return_to_rack import extra_state_keys
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    with patch("scripts.datagen.plugins.g1d_folder_return_to_rack.motion_profile", return_value=profile):
        assert extra_state_keys(None) == ["lift_joint_state"]
    profile = dict(profile, entry_waist_joint_state=[0.1, 0.27])
    with patch("scripts.datagen.plugins.g1d_folder_return_to_rack.motion_profile", return_value=profile):
        assert extra_state_keys(None) == ["lift_joint_state", "waist_joint_state"]


def test_native_waist_target_uses_existing_yaw_pitch_joint_order():
    from scripts.g1d.rack_native import motion_profile

    profile = dict(motion_profile(), entry_waist_joint_state=[0.1, 0.27])
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.robot = SimpleNamespace(hold={"lift_joint_state": [0.12], "waist_joint_state": [0.1, 0.27]})
    with patch.object(cls.__mro__[1], "command_joints", return_value={}):
        target = c.command_joints(np.zeros(7), 0.4)
    assert target == {"LZ_mt_Joint": 0.06, "LZ_it_Joint": 0.06, "torso_Joint": 0.1, "Yaw_Joint": 0.27}


def test_task_action_gate_admits_registered_waist_and_keeps_chassis_fixed():
    import ast
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "task/RoboDojo/tasks/g1d_folder_return_to_rack.py"
    tree = ast.parse(path.read_text())
    node = next(item for item in tree.body if isinstance(item, ast.ClassDef))
    namespace = {
        "__name__": "rack_task_action_gate_test",
        "G1dFolderReturnCommon": type("Common", (), {"__init__": lambda self, *a, **kw: None}),
        "TaskEnv": type("TaskEnv", (), {}),
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    cls = namespace["g1d_folder_return_to_rack"]
    with patch("scripts.g1d.rack_native.motion_profile", return_value={"entry_waist_joint_state": [0.1, 0.27]}):
        instance = cls(None, None)
    assert instance.auxiliary_action_keys == ("lift_joint_state", "waist_joint_state")
    assert "base_velocity" not in instance.auxiliary_action_keys
    with patch("scripts.g1d.rack_native.motion_profile", return_value={}):
        assert cls(None, None).auxiliary_action_keys == ("lift_joint_state",)


def test_coordinated_slot_keeps_payload_sweeps_before_each_native_dispatch(tmp_path):
    from unittest.mock import Mock

    from scripts.g1d.rack_native import motion_profile

    parameters = dict(motion_profile(), entry_waist_joint_state=[0, 0], coordinated_slot=True)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    names = ["arm" + str(i) for i in range(7)] + ["torso_Joint", "Yaw_Joint"]
    c.key = SimpleNamespace(
        joint_names=names, data=SimpleNamespace(soft_joint_pos_limits=np.array([[[-2.0, 2.0]] * 9]))
    )
    c.arm = SimpleNamespace(arm_key="arm", grip_key="grip")
    c.robot = SimpleNamespace(
        hold={"arm": np.zeros(7), "waist_joint_state": [0, 0], "lift_joint_state": [0.3]}, grip={"grip": [0.4]}
    )
    c.guard = SimpleNamespace(prev_velocity={"arm": np.zeros(7)})
    c.allowed, c.plans, c.out = [], [], tmp_path
    c.g = SimpleNamespace(
        urdf=tmp_path / "robot.urdf", certify_segment=Mock(return_value=(True, {})), world=lambda *a: ({}, {})
    )
    c.room = SimpleNamespace(check=lambda *a: {"passed": True})
    payload = [{"name": "native_folder"}]
    c.carried, c.obstacles = lambda: payload, lambda **kw: []
    c.base, c.joints, c.command_joints = lambda: [0, 0, 0, 1, 0, 0, 0], lambda: {}, lambda *a: {}
    dispatched = []

    def emit(*args, **kwargs):
        dispatched.append(kwargs)
        yield {}

    c.emit = emit
    planner = SimpleNamespace(
        limits=np.array([[-2.0, 2.0]] * 7),
        tcp=lambda *a: (np.array([0.12, 0, 0]), Rotation.identity()),
        chain=SimpleNamespace(fk=lambda *a: np.eye(4)),
        sigma_min=lambda *a: 0.01,
    )
    with (
        patch("scripts.g1d.unscrew_runtime.tabletop_planner.TabletopPlanner", return_value=planner),
        patch("scripts.g1d.unscrew_runtime.kinematics.Chain", return_value=SimpleNamespace(fk=lambda *a: np.eye(4))),
        patch("scipy.optimize.least_squares", return_value=SimpleNamespace(x=np.zeros(9))),
    ):
        assert len(list(c.coordinated_pose(np.array([0.12, 0, 0]), Rotation.identity()))) == 300
    assert c.g.certify_segment.call_count == 300
    assert all(call.args[-1] is payload for call in c.g.certify_segment.call_args_list)
    assert all(item == {"carry": True, "allowed": c.allowed} for item in dispatched)
    assert c.plans[-1]["native_segment_certification_required"]
    parameters["coordinated_wrist_yaw_floor_rad"] = -1.34
    c.robot.hold["arm"][6] = -1.364823444
    with (
        patch("scripts.g1d.unscrew_runtime.tabletop_planner.TabletopPlanner", return_value=planner),
        patch("scripts.g1d.unscrew_runtime.kinematics.Chain", return_value=SimpleNamespace(fk=lambda *a: np.eye(4))),
        patch("scipy.optimize.least_squares", side_effect=lambda fun, x, **kw: SimpleNamespace(x=x)),
    ):
        list(c.coordinated_pose(np.array([0.12, 0, 0]), Rotation.identity(), control_count=60))
    yaw = np.array([command["motor"][6] for command in c.plans[-1]["commands"]])
    assert yaw[0] > -1.364823444
    assert np.all(np.diff(yaw) >= -1e-10)
    assert yaw[-1] >= -1.34 - 1e-9
    assert abs(np.diff(yaw) * 30).max() < 0.45

    parameters.pop("coordinated_wrist_yaw_floor_rad")
    c.robot.hold["arm"] = np.zeros(7)
    c.robot.hold["waist_joint_state"] = [0, 0]
    with (
        patch("scripts.g1d.unscrew_runtime.tabletop_planner.TabletopPlanner", return_value=planner),
        patch("scripts.g1d.unscrew_runtime.kinematics.Chain", return_value=SimpleNamespace(fk=lambda *a: np.eye(4))),
        patch(
            "scipy.optimize.least_squares",
            side_effect=lambda fun, x, **kw: SimpleNamespace(x=kw["bounds"][1] - 1e-9),
        ),
    ):
        list(
            c.coordinated_pose(
                np.array([0.12, 0, 0]),
                Rotation.identity(),
                phase="rack_post_turn_alignment",
                control_count=40,
            )
        )
    commands = c.plans[-1]["commands"]
    values = np.array([command["motor"] + command["waist"] for command in commands])
    velocities = np.diff(np.vstack([np.zeros(9), values]), axis=0) * 30
    acceleration = np.diff(np.vstack([np.zeros(9), velocities, np.zeros(9)]), axis=0) * 30
    assert np.all(abs(acceleration) <= np.r_[np.full(7, 1.5), 0.3, 0.3] + 1e-5)
    assert np.all(abs(velocities[-1]) <= np.r_[np.full(7, 0.05), 0.01, 0.01] + 1e-8)

    c.robot.hold["arm"], c.robot.hold["waist_joint_state"] = np.zeros(7), [0, 0]
    c.allowed = [("right_finger", "folder")]
    c.carried = Mock(side_effect=AssertionError("Released payload must never be attached to the hand"))
    c.g.certify_segment.reset_mock()
    dispatched.clear()
    with (
        patch("scripts.g1d.unscrew_runtime.tabletop_planner.TabletopPlanner", return_value=planner) as planning,
        patch("scripts.g1d.unscrew_runtime.kinematics.Chain", return_value=SimpleNamespace(fk=lambda *a: np.eye(4))),
        patch("scipy.optimize.least_squares", return_value=SimpleNamespace(x=np.zeros(9))),
    ):
        list(c.coordinated_pose(np.array([0.12, 0, 0]), Rotation.identity(), control_count=30, carry=False))
    assert planning.call_args.kwargs["carried"] == ()
    assert all(call.args[-1] == () for call in c.g.certify_segment.call_args_list)
    assert all(item == {"carry": False, "allowed": c.allowed} for item in dispatched)


def test_clip_depth_engagement_uses_the_native_column():
    from scripts.g1d.rack_native import motion_profile

    parameters = dict(motion_profile(), grasp_affordance="metal_clip_depth")
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.lift_position = lambda: 0.1242590765
    moves = []

    def lift(height, count, phase, **kwargs):
        moves.append((height, count, phase, kwargs))
        yield {}

    c.lift_to = lift
    with patch.object(cls.__mro__[1], "align_before_close", return_value=iter([{}])):
        assert len(list(c.align_before_close())) == 2
    assert len(moves) == 1
    np.testing.assert_allclose(moves[0][0], 0.1099590765, rtol=0, atol=1e-12)
    assert moves[0][1:] == (60, "rack_clip_engage", {"carry": False})


def test_clip_engagement_depth_is_bounded(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for depth in [0, -0.001, 0.021, float("nan")]:
        path.write_text(json.dumps(dict(profile, grasp_engage_depth_m=depth)))
        with pytest.raises(ValueError, match="engagement depth"):
            motion_profile()
    path.write_text(json.dumps(dict(profile, grasp_engage_depth_m=0.0153)))
    assert motion_profile()["grasp_engage_depth_m"] == 0.0153


def test_supported_clip_peel_preserves_support_and_delays_yaw():
    from scripts.g1d.folder_runtime.clip_peel import supported_target

    corners = np.array([[x, y, z] for x in [-0.1175, 0.1175] for y in [-0.16, 0.16] for z in [-0.008, 0.008]])
    clip = np.array([0, 0.127, 0.00525])
    identity = Rotation.identity()
    previous_bottom = -0.008
    for control in range(501):
        point, rotation, _ = supported_target(identity, corners, clip, clip, np.zeros(3), identity, control, 500)
        transformed = rotation.apply(corners - clip) + point
        bottom = transformed[:, 2].min()
        assert bottom >= previous_bottom - 1e-10
        assert abs(rotation.apply([1, 0, 0])[1]) < 1e-10
        previous_bottom = bottom
    assert np.allclose(rotation.apply([0, 1, 0]), [0, 0, 1])
    assert abs(previous_bottom - (-0.008 + 0.062)) < 1e-10


def test_supported_peel_requires_recorded_native_actuators(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    original = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    enabled = dict(
        original,
        supported_clip_peel=True,
        grasp_affordance="metal_clip_depth",
        entry_waist_joint_state=[0.1, 0.27],
        direct_column_liftoff=True,
    )
    for changes in [
        dict(grasp_affordance="cover"),
        dict(entry_waist_joint_state=None),
        dict(direct_column_liftoff=False),
    ]:
        path.write_text(json.dumps(dict(enabled, **changes)))
        with pytest.raises(ValueError, match="Supported clip peel requires"):
            motion_profile()
    path.write_text(json.dumps(enabled))
    assert motion_profile()["supported_clip_peel"]


def test_coordinated_wrist_hint_is_bounded(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    original = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for hint in [float("nan"), float("inf"), 3.2, -3.2]:
        path.write_text(json.dumps(dict(original, coordinated_wrist_pitch_hint_rad=hint)))
        with pytest.raises(ValueError, match="wrist pitch hint"):
            motion_profile()
    path.write_text(json.dumps(dict(original, coordinated_wrist_pitch_hint_rad=-0.9)))
    assert motion_profile()["coordinated_wrist_pitch_hint_rad"] == -0.9


def test_depth_clip_withdrawal_uses_registered_offset_and_native_speed():
    from scripts.g1d.rack_native import motion_profile

    parameters = dict(motion_profile(), placement_lift_m=0.08, withdraw_offset_m=[0, 0, 0.14])
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.t = SimpleNamespace(pose=lambda *a: np.array([0, 0, 0, 1, 0, 0, 0]))
    c.arm = SimpleNamespace(pose=lambda: (np.zeros(3), Rotation.identity()), arm_key="arm", grip_key="grip")
    c.robot = SimpleNamespace(hold={"arm": np.zeros(7)}, grip={"grip": [0.4]})
    c.allowed = []
    c.placement_lift, c.lift_position = 0.08, lambda: 0.09
    c.hold, c.emit = lambda *a, **kw: iter([{}]), lambda *a, **kw: iter([{}])
    moves = []

    def lift(height, count, phase, **kwargs):
        moves.append((height, count, phase, kwargs))
        yield {}

    c.lift_to = lift
    list(c.release_from_slot())
    assert len(moves) == 1
    assert abs(moves[0][0] - 0.22) < 1e-12
    assert moves[0][1:] == (147, "rack_column_withdraw", {"carry": False})
    assert 1.875 * (moves[0][0] - 0.09) * 30 / moves[0][1] < 0.0765


def test_coordinated_wrist_yaw_floor_is_bounded(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    original = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for floor in [float("nan"), float("inf"), 3.2, -3.2]:
        path.write_text(json.dumps(dict(original, coordinated_wrist_yaw_floor_rad=floor)))
        with pytest.raises(ValueError, match="wrist yaw floor"):
            motion_profile()
    path.write_text(json.dumps(dict(original, coordinated_wrist_yaw_floor_rad=-1.34)))
    assert motion_profile()["coordinated_wrist_yaw_floor_rad"] == -1.34


def test_coordinated_pre_raise_duration_is_bounded(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    original = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for count in [0, -1, 601, 210.5, True]:
        path.write_text(json.dumps(dict(original, coordinated_pre_raise_steps=count)))
        with pytest.raises(ValueError, match="pre-raise duration"):
            motion_profile()
    path.write_text(json.dumps(dict(original, coordinated_pre_raise_steps=210)))
    assert motion_profile()["coordinated_pre_raise_steps"] == 210


def test_registered_floor_support_preserves_side_clearance_and_penetration_bound():
    import itertools

    from scripts.g1d.rack_native import rack_floor_contacts
    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    def box(name, lower, upper, label):
        item = RobotGeometry.hull(name, list(itertools.product(*zip(lower, upper))))
        item["label"] = label
        return item

    floor = box("floor", [-0.12, -0.12, 0], [0.12, 0.12, 0.004], "file_rack")
    table = box("table", [-0.5, -0.5, -0.05], [0.5, 0.5, 0], "room")
    wall = box("wall", [0.04, -0.12, 0], [0.0425, 0.12, 0.275], "file_rack")
    unrelated = box("other", [-0.1, -0.1, 0], [0.1, 0.1, 0.004], "distractor")
    vertices = box("folder", [-0.01, -0.05, 0.006], [0.01, 0.05, 0.326], "folder")["vertices"]
    obstacles = [floor, table, wall]
    rack = [0, 0, 0.1375, 1, 0, 0, 0]
    contacts = rack_floor_contacts(obstacles + [unrelated], rack, vertices, 0.003)
    assert set(contacts) == {"floor", "table"}
    geometry = RobotGeometry.__new__(RobotGeometry)
    geometry.margin = 0.003
    geometry.self_pairs = {"right": np.empty((0, 2), dtype=int)}
    geometry.active_indices = {"right": np.array([0])}
    far = box("robot", [2, 2, 2], [2.1, 2.1, 2.1], "robot")
    geometry.world = lambda *a: ([far], {"anchor": np.eye(4)})

    def certified(points, allowed):
        body = dict(name="folder", anchor_link="anchor", vertices_local=points, support_contacts=allowed)
        return geometry.clear({}, None, "right", obstacles, carried=[body])

    assert not certified(vertices, {})[0]
    assert certified(vertices, contacts)[0]
    assert certified(vertices - [0, 0, 0.0022], contacts)[0]
    assert not certified(vertices - [0, 0, 0.003], contacts)[0]
    assert not certified(vertices + [0.003, 0, 0], contacts)[0]
    near_wall = vertices + [0.028, 0, 0]
    wall_contacts = rack_floor_contacts(obstacles, rack, near_wall, 0.003)
    clear, reason = certified(near_wall, wall_contacts)
    assert not clear and reason["b"] == "wall"


def test_supported_release_requires_slow_native_support_before_opening():
    import pytest

    from scripts.g1d.rack_native import motion_profile

    parameters = dict(motion_profile(), supported_slot_release=True)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    height, bottom, commands = [0.1], [0.008], []
    contact_enabled = [True]

    def measure():
        return dict(
            diagnostics=dict(bottom_error_m=bottom[0]),
            folder=dict(stable=False),
            raw=dict(
                rack_pose=[0, 0, 0, 1, 0, 0, 0],
                rack_support_impulse=[0, 0, 0.006 if contact_enabled[0] and bottom[0] <= 0.00005 else 0],
            ),
        )

    def lift(target, count, phase, carry, settle_steps):
        change = target - height[0]
        height[0], bottom[0] = target, bottom[0] + change
        commands.append((change, count, phase, carry, settle_steps))
        yield {}

    c.t = SimpleNamespace(measure=measure)
    c.lift_position, c.lift_to = lambda: height[0], lift
    c.hold = lambda *a, **kw: iter([{}])
    c.arm = SimpleNamespace(arm_key="arm", grip_key="grip")
    c.robot = SimpleNamespace(hold={"arm": np.zeros(7)}, grip={"grip": [0.1]})
    c.allowed = []
    unloads = []

    def unload(motor, opening, phase, **kwargs):
        unloads.append(opening - c.robot.grip["grip"][0])
        c.robot.grip["grip"] = [opening]
        yield {}

    c.emit = unload
    list(c.seat_on_rack())
    assert 3 < len(commands) < 120 and -0.0005 <= bottom[0] <= 0.00005
    assert all(-0.000150001 <= row[0] <= 0 and row[1:] == (1, "rack_supported_seat", True, 0) for row in commands)
    contact_enabled[0] = False
    reports = [0]

    def transient_contact():
        result = measure()
        result["raw"]["rack_support_impulse"] = [0, 0, 0.006 if reports[0] == 1 else 0]
        reports[0] += 1
        return result

    c.t.measure = transient_contact
    before = len(commands)
    with pytest.raises(RuntimeError, match="failed to establish native rack support"):
        list(c.seat_on_rack())
    assert len(commands) == before  # First contact latches even if following reports are zero.
    assert unloads and all(0 <= change <= 0.001001 for change in unloads)


def test_supported_slot_release_requires_column_transport(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    original = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for changes in [dict(supported_slot_release=1), dict(supported_slot_release=True, lift_assist_m=0)]:
        path.write_text(json.dumps(dict(original, **changes)))
        with pytest.raises(ValueError, match="Supported slot release"):
            motion_profile()
    path.write_text(json.dumps(dict(original, supported_slot_release=True)))
    assert motion_profile()["supported_slot_release"]


def test_native_seating_bounds_each_lateral_step_without_blocking_valid_settling():
    import pytest

    cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    pose = np.array([0.0, 0, 0, 1, 0, 0, 0])
    c.seating_support = True
    c.t = SimpleNamespace(
        pose=lambda label: pose.copy(),
        measure=lambda: dict(
            diagnostics=dict(
                inside_slot=True,
                folder_upright_deg=0,
                rack_tilt_deg=0,
                bottom_error_m=0.001,
            )
        ),
    )
    c.obstacles = lambda: []
    with patch.object(cls.__mro__[1], "carried", return_value=[]):
        c.carried()
        pose[0] = 0.0015
        c.carried()
        pose[0] = 0.003
        c.carried()
        pose[0] = 0.0051
        with pytest.raises(RuntimeError, match="lateral step"):
            c.carried()


def test_supported_release_opens_after_floor_support_without_virtual_carry_dwell():
    from scripts.g1d.rack_native import motion_profile

    parameters = dict(motion_profile(), supported_slot_release=True)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    c.t = SimpleNamespace(pose=lambda label: np.array([0, 0, 0, 1, 0, 0, 0]))
    c.arm = SimpleNamespace(arm_key="arm", grip_key="grip", pose=lambda: (np.zeros(3), Rotation.identity()))
    c.robot = SimpleNamespace(hold={"arm": np.zeros(7)}, grip={"grip": [0.1]})
    c.allowed, events = [], []
    c.placement_lift, c.lift_position = 0.1, lambda: 0.09

    def support():
        assert c.seating_support
        events.append("support")
        yield {}

    def emit(motor, opening, phase, **kwargs):
        assert not c.seating_support and not kwargs.get("carry", False)
        events.append(phase)
        yield {}

    c.seat_on_rack, c.emit = support, emit
    c.hold = lambda count, phase, **kw: iter([events.append(phase)])
    c.lift_to = lambda *a, **kw: iter([events.append("withdraw")])
    list(c.release_from_slot())
    assert events[0] == "support"
    assert events[1:31] == ["rack_release"] * 30
    assert events[31:] == ["withdraw", "rack_final_stability"]


def test_tool_axis_retreat_releases_before_disengaging_and_keeps_legacy_default():
    from scripts.g1d.rack_native import motion_profile

    parameters = dict(
        motion_profile(),
        supported_slot_release=True,
        coordinated_slot=True,
        entry_waist_joint_state=[0, 0],
        release_retreat_tool_m=0.1,
    )
    with patch("scripts.g1d.rack_native.motion_profile", return_value=parameters):
        cls = controller_module().DesktopFolder
    c = cls.__new__(cls)
    rotation = Rotation.from_euler("z", 30, degrees=True)
    point = np.array([0.4, -0.3, 1.0])
    c.t = SimpleNamespace(pose=lambda label: np.array([0, 0, 0, 1, 0, 0, 0]))
    c.arm = SimpleNamespace(arm_key="arm", grip_key="grip", pose=lambda: (point, rotation), grasp_point=lambda: point)
    c.robot = SimpleNamespace(hold={"arm": np.zeros(7)}, grip={"grip": [0.1]})
    c.allowed, events = [], []
    c.seat_on_rack = lambda: iter([events.append("support")])
    c.emit = lambda motor, opening, phase, **kw: iter([events.append(phase)])
    c.hold = lambda count, phase, **kw: iter([events.append(phase)])

    def move(target, wanted_rotation, *, control_count, phase, carry):
        assert events[-1] == "rack_release"
        assert np.allclose(target, point - rotation.apply([0.1, 0, 0]))
        assert np.allclose(wanted_rotation.as_matrix(), rotation.as_matrix())
        assert control_count == 120 and phase == "rack_grip_disengage" and not carry
        events.append(phase)
        yield {}

    c.coordinated_pose = move
    list(c.release_from_slot())
    assert events == ["support"] + ["rack_release"] * 30 + ["rack_grip_disengage", "rack_final_stability"]
    assert motion_profile().get("release_retreat_tool_m", 0) == 0


def test_tool_axis_retreat_rejects_invalid_parameters(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    original = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for update in [
        dict(release_retreat_tool_m=-0.1),
        dict(release_retreat_tool_m=0.151),
        dict(release_retreat_steps=0),
    ]:
        path.write_text(json.dumps(dict(original, **update)))
        with pytest.raises(ValueError, match="Tool-axis release retreat"):
            motion_profile()
