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
    original = adapted().DesktopFolder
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
        pose=lambda: (grip, Rotation.identity()),
        grasp_point=lambda: grip,
        arm_key="right",
        grip_key="gripper",
        robot=SimpleNamespace(asset_name="g1d", gripper_scale=(-0.02, 0.0245)),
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
        sweep_margin=lambda *args: 0.003,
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
    with pytest.raises(JointEntryFailure, match="Finite RRT search exhausted") as failure:
        plan_joint_entry(planner, [0.2], allow_rrt=True, max_iterations=3)
    assert "'nodes': [1, 1]" in str(failure.value)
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
    with pytest.raises(JointEntryFailure, match="Finite RRT search exhausted"):
        plan_joint_entry(planner, [0.2], allow_rrt=True, max_iterations=3, search_singularity=True)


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


def test_native_task_dispatch_allows_only_declared_column_extension():
    import ast
    from pathlib import Path

    import pytest

    source = Path(__file__).resolve().parents[2] / "task/RoboDojo/tasks/g1d_folder_return.py"
    tree = ast.parse(source.read_text())
    definition = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "G1dFolderReturnCommon"
    )

    class Parent:
        def _post_setup_scene(self, sim):
            self.take_action_batch = lambda actions, env_idx_list=None: actions

    definition.bases = [ast.Name(id="Parent", ctx=ast.Load())]
    namespace = {"Parent": Parent, "__name__": __name__}
    exec(
        compile(ast.fix_missing_locations(ast.Module(body=[definition], type_ignores=[])), str(source), "exec"),
        namespace,
    )
    common = namespace["G1dFolderReturnCommon"]
    legacy = common.__new__(common)
    legacy.reward_manager = SimpleNamespace(initialize=lambda env: None, func_parser=SimpleNamespace())
    legacy._post_setup_scene(None)
    with pytest.raises(ValueError, match="sixteen"):
        legacy.take_action_batch([{"lift_joint_state": [0.1]}])
    rack_type = type("Rack", (common,), {"auxiliary_action_keys": ("lift_joint_state",)})
    rack = rack_type.__new__(rack_type)
    rack.reward_manager = legacy.reward_manager
    rack._post_setup_scene(None)
    assert rack.take_action_batch([{"lift_joint_state": [0.1]}])[0]["lift_joint_state"].dtype == np.float32
    for key in ("base_velocity", "waist_joint_state"):
        with pytest.raises(ValueError, match="sixteen"):
            rack.take_action_batch([{key: [0.1]}])


def test_free_hand_rrt_shortcuts_preserve_full_finger_sweeps():
    import pytest

    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, plan_joint_entry

    sweeps = []

    def segment(before, after, *args, **kwargs):
        sweeps.append((before, after))
        return False, {"kind": "robot_self_clearance", "samples": 3}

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
        sigma_min=lambda q: 0.1,
        geometry=SimpleNamespace(clear=lambda *args, **kwargs: (True, {}), certify_segment=segment),
    )
    with pytest.raises(JointEntryFailure, match="Finite RRT search exhausted") as failure:
        plan_joint_entry(planner, [0.2], allow_rrt=True, max_iterations=3)
    assert "'nodes': [1, 1]" in str(failure.value)
    assert len(sweeps) > 1


def test_explicit_wrist_clearance_preserves_fine_cloth_checks(tmp_path, monkeypatch):
    import json

    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    path = tmp_path / "g1d_dex1.urdf"
    path.write_text("""<robot name="test"><link name="AGV_link"/>
    <link name="right_wrist_roll_link"><collision><geometry><box size=".01 .01 .01"/></geometry></collision></link>
    <link name="right_wrist_yaw_link"><collision><geometry><box size=".01 .01 .01"/></geometry></collision></link>
    <joint name="roll" type="fixed"><parent link="AGV_link"/><child link="right_wrist_roll_link"/></joint>
    <joint name="yaw" type="fixed"><parent link="AGV_link"/><child link="right_wrist_yaw_link"/>
    <origin xyz=".0145 0 0"/></joint>
    </robot>""")
    (tmp_path / "physics_contract.json").write_text(json.dumps({"filtered_pairs": {}}))
    monkeypatch.delenv("DEX1_WRIST_CLEARANCE_M", raising=False)
    default = RobotGeometry(path)
    default.self_pairs["right"] = np.array([[0, 1]])
    assert not default.clear({}, [0, 0, 0, 1, 0, 0, 0], "right")[0]
    monkeypatch.setenv("DEX1_WRIST_CLEARANCE_M", "0.002")
    candidate = RobotGeometry(path)
    candidate.self_pairs["right"] = np.array([[0, 1]])
    assert candidate.clear({}, [0, 0, 0, 1, 0, 0, 0], "right")[0]
    fine = RobotGeometry(path, margin=0.0001)
    assert fine.wrist_margin == 0.0001


def test_smaller_wrist_margin_increases_full_sweep_sampling():
    import xml.etree.ElementTree as ET

    from scripts.g1d.unscrew_runtime.tabletop_geometry import RobotGeometry

    geometry = SimpleNamespace(
        active_prefixes={},
        margin=0.003,
        wrist_margin=0.002,
        sweep_margin=lambda *args: 0.003,
        root=ET.fromstring('<robot><joint name="LZ_mt_Joint" type="prismatic" /></robot>'),
        clear=lambda *args: (True, {}),
    )
    clear, certificate = RobotGeometry.certify_segment(
        geometry, {"LZ_mt_Joint": 0.0}, {"LZ_mt_Joint": 0.006}, [0, 0, 0, 1, 0, 0, 0], "right"
    )
    assert clear and certificate["full_geometry_samples"] >= 7
    assert certificate["displacement_bound_m"] <= 0.001


def test_folder_alternate_endpoint_keeps_only_geometry_clear_ik_branches():
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    from scripts.g1d.folder_runtime.prepare import alternate_entry_endpoint

    calls = []

    def solve(seed, *args, **kwargs):
        calls.append(np.array(seed))
        return np.array(seed), 0.0

    planner = SimpleNamespace(
        names=["joint" + str(i) for i in range(7)],
        br=Rotation.identity(),
        bp=np.zeros(3),
        limits=np.array([[-2.0, 2.0]] * 7),
        chain=SimpleNamespace(solve=solve),
        tcp=lambda q: (np.zeros(3), Rotation.identity()),
        carried=[],
        geometry=SimpleNamespace(clear=lambda candidate, *args, **kwargs: (candidate["joint4"] == 0.0, None)),
    )
    joints = dict(zip(planner.names, np.ones(7)))
    result = alternate_entry_endpoint(planner, np.zeros(3), Rotation.identity(), joints, [], [], 0.12)
    assert len(calls) == 2 and np.array_equal(result[4:], np.zeros(3))
    assert all(joints[name] == 1.0 for name in planner.names)
    sides = []
    planner.geometry.clear = lambda candidate, base, side, *args, **kwargs: (sides.append(side) or True, None)
    assert (
        alternate_entry_endpoint(planner, np.zeros(3), Rotation.identity(), joints, [], [], 0.12, active_side="left")
        is not None
    )
    assert sides == ["left"]
    planner.geometry.clear = lambda *args, **kwargs: (False, {"kind": "robot_self_clearance"})
    assert alternate_entry_endpoint(planner, np.zeros(3), Rotation.identity(), joints, [], [], 0.12) is None


def test_rack_default_exposes_folder_edge_in_every_registered_room(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from scripts.g1d import rack_layouts

    for category in ["rsr_a4_folder", "file_rack"]:
        root = tmp_path / "Object/RoboDojo/Rigid" / category / "00000"
        root.mkdir(parents=True)
        (root / "metadata.json").write_text(json.dumps({"physics": {}}))
    cases = [
        ("g1d", "real_scene1_office", -0.305, 0.0),
        ("g1d_counter", "real_scene2_counter", -0.32, -0.07),
        ("g1d_lab", "real_scene3_lab", -0.257, 0.0),
        ("g1d_school", "real_scene4_school", -0.302, -0.06),
        ("g1d_shenzhen_lab", "real_scene5_shenzhen_lab", -0.3, 0.0),
    ]
    for scene, directory, room_y, shift_y in cases:
        spec = dict(
            scene=directory, room=directory, room_pos=[0, room_y, 0], object_shift=[0, shift_y], table_top_m=0.75
        )
        monkeypatch.setattr(rack_layouts, "scene_spec", lambda *args, spec=spec, **kwargs: spec)
        path = rack_layouts.build(tmp_path, scene)
        data = json.loads(path.read_text())
        parameters = json.loads(
            (
                Path(rack_layouts.__file__).resolve().parents[2]
                / "real2sim/scenes"
                / directory
                / "usd/build_params.json"
            ).read_text()
        )["table"]
        front = parameters.get("front_y", -parameters["width"] / 2) + room_y
        folder_y = data["Rigid"]["rsr_a4_folder"][0]["default_pos"][1]
        assert np.isclose(folder_y - 0.16, front - 0.04)
        custom = json.loads(rack_layouts.build(tmp_path, scene, 1, folder_xy=(0.1, -0.3)).read_text())
        assert np.isclose(custom["Rigid"]["rsr_a4_folder"][0]["default_pos"][1], -0.3 + shift_y)


def test_joint_carry_can_cross_a_singular_pose_with_all_motor_and_mesh_checks():
    import pytest

    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure, certify_joint_path

    checks = []

    def clear(*args, **kwargs):
        checks.append(args)
        return True, {"samples": 2}

    planner = SimpleNamespace(
        q={"joint": 0.0},
        names=["joint"],
        limits=np.array([[-1.0, 1.0]]),
        hz=30,
        velocity=0.45,
        acceleration=1.5,
        base=[],
        side="right",
        obstacles=[],
        carried=[{"name": "folder"}],
        sigma_min=lambda q: 1e-6,
        geometry=SimpleNamespace(certify_segment=clear),
    )
    with pytest.raises(JointEntryFailure, match="near_singular"):
        certify_joint_path(planner, [[0.1]])
    result = certify_joint_path(planner, [[0.1]], require_nonsingular=False)
    assert result["geometry_certified"] and checks
    assert result["min_jacobian_sigma"] == 1e-6 and not result["nonsingular_path_required"]
    assert result["max_velocity_rad_s"] <= 0.45 and result["max_acceleration_rad_s2"] <= 1.5


def test_shared_rack_entry_guide_is_fully_revalidated_before_reuse():
    from scripts.g1d.folder_runtime import prepare
    from scripts.g1d.unscrew_runtime.tabletop_joint_entry import JointEntryFailure

    planner, goal = object(), [0.4] * 7
    guides = [[0.1] * 7, [0.2] * 7]
    with (
        patch.object(prepare, "certify_joint_path", return_value={"motor": [goal]}) as certify,
        patch.object(prepare, "plan_joint_entry") as search,
    ):
        plan = prepare.plan_open_entry(planner, goal, {"entry_joint_waypoints": guides})
    certify.assert_called_once_with(planner, [*guides, goal])
    search.assert_not_called()
    assert plan["source_guide_revalidated"]
    with (
        patch.object(prepare, "certify_joint_path", side_effect=JointEntryFailure("new table collision")),
        patch.object(prepare, "plan_joint_entry", return_value={"motor": [goal]}) as search,
    ):
        plan = prepare.plan_open_entry(planner, goal, {"entry_joint_waypoints": guides})
    search.assert_called_once_with(planner, goal, allow_rrt=True)
    assert plan["source_guide_rejection"] == "new table collision"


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


def test_transport_pressure_collision_retains_last_certified_opening(tmp_path):
    from unittest.mock import Mock

    import pytest

    from scripts.g1d.folder_runtime import controller as native

    expert = native.DesktopFolder.__new__(native.DesktopFolder)
    expert.arm = SimpleNamespace(
        arm_key="right",
        grip_key="grip",
        q=lambda: np.zeros(7),
        robot=SimpleNamespace(gripper_joint_indices=[0, 1]),
    )
    expert.robot = SimpleNamespace(grip={"grip": [0.06]}, hold={"right": np.zeros(7)}, arms=[expert.arm])
    expert.key = SimpleNamespace(data=SimpleNamespace(joint_pos=np.zeros((1, 2))))
    expert.frames, expert.pressure_proposals = [], []
    expert.adaptive_carry_pressure = False
    expert.allowed, expert.out = [], tmp_path
    expert.joints = lambda: {}
    expert.command_joints = lambda target, opening: {"opening": opening}
    expert.base = lambda: []
    expert.obstacles = lambda **kwargs: []
    expert.carried = lambda **kwargs: []
    expert.g = SimpleNamespace(
        certify_segment=Mock(side_effect=[(False, {"kind": "robot_self_clearance"}), (True, {})])
    )
    expert.guard = SimpleNamespace(check=Mock(side_effect=RuntimeError("test before native dispatch")))
    with patch.object(native, "force_grasp_opening", side_effect=lambda robot, fingers, opening: opening):
        with pytest.raises(RuntimeError, match="test before native dispatch"):
            expert.emit(np.zeros(7), 0.05, "rack_transport_pressure", carry=True)
    assert expert.robot.grip["grip"] == [0.06]
    assert expert.pressure_proposals[0]["retained"] == 0.06
    assert expert.g.certify_segment.call_args.args[1] == {"opening": 0.06}


def test_scene_pickup_offset_is_bounded_and_delivered_to_controller(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    for offset in ([0, 0], [0, float("nan"), 0.03], [0, 0.061, 0.03], [0, 0, -0.01]):
        profile["pickup_offset_m"] = offset
        path.write_text(json.dumps(profile))
        with pytest.raises(ValueError, match="pickup"):
            motion_profile()
    profile["pickup_offset_m"] = [0, 0.02, 0.03]
    path.write_text(json.dumps(profile))
    assert controller_module().DesktopFolder.lift_offset == (0, 0.02, 0.03)


def test_reused_rack_prior_accepts_bounded_finish_controls(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(
        lift_assist_m=0.3,
        placement_lift_m=0.095,
        column_raise_height_m=0.38,
        column_raise_steps=500,
        column_lower_steps=360,
        lift_clearance_steps=240,
        grasp_vertical_offset_m=-0.007,
        release_descent_m=0.004,
        controller_step_budget=2900,
    )
    path = tmp_path / "motion.json"
    monkeypatch.setenv("RACK_MOTION_PROFILE", str(path))
    path.write_text(json.dumps(profile))
    expert = controller_module().DesktopFolder
    assert expert.lift_clearance_steps == 240 and expert.control_step_budget == 2900
    for key, value in [
        ("column_raise_height_m", 0.43),
        ("column_lower_steps", 0),
        ("grasp_vertical_offset_m", -0.016),
        ("release_descent_m", 0.021),
        ("controller_step_budget", 3000),
    ]:
        changed = dict(profile, **{key: value})
        path.write_text(json.dumps(changed))
        with pytest.raises(ValueError):
            motion_profile()


def test_rack_seats_lower_before_release_then_withdraws():
    from scripts.g1d.rack_native import motion_profile

    profile = motion_profile()
    profile.update(lift_assist_m=0.3, placement_lift_m=0.095, release_descent_m=0.004)
    with patch("scripts.g1d.rack_native.motion_profile", return_value=profile):
        module = controller_module()
        expert = module.DesktopFolder.__new__(module.DesktopFolder)
    expert.placement_lift = 0.095
    expert.t = SimpleNamespace(pose=lambda label: [0, 0, 0, 1, 0, 0, 0])
    expert.arm = SimpleNamespace(
        arm_key="arm",
        grip_key="grip",
        pose=lambda: (np.zeros(3), Rotation.identity()),
        robot=SimpleNamespace(asset_name="g1d", gripper_scale=(0.0112, 0.0332)),
    )
    expert.robot = SimpleNamespace(grip={"grip": [0.2]}, hold={"arm": np.zeros(7)})
    expert.allowed = []
    events = []

    def lift(height, count, phase, carry):
        events.append((phase, height, carry))
        yield {"phase": phase}

    def hold(count, phase, **kwargs):
        events.append((phase, count))
        yield {"phase": phase}

    expert.lift_to, expert.hold = lift, hold
    expert.emit = lambda target, opening, phase, **kwargs: iter([{"phase": phase}])
    actions = list(expert.release_from_slot())
    assert events[0] == ("rack_final_seating", 0.091, True)
    assert events[1] == ("rack_pre_release_dwell", 60)
    assert events[-2][0] == "rack_column_withdraw" and not events[-2][2]
    assert actions[-1]["phase"] == "rack_final_stability"


def test_rack_telemetry_uses_registered_aurora_hand_geometry():
    from scripts.g1d import rack_native
    from scripts.g1d.folder_runtime.telemetry import FolderTelemetry

    robot = SimpleNamespace(asset_name="g1d_aurora_lite_ws")
    points = np.array([[0.0, 0.0, 0.0]])
    rack = SimpleNamespace(usd_prim_path="/rack")
    lm = SimpleNamespace(get_instance_name=lambda *args: "file_rack", get_scene_object=lambda *args: rack)
    env = SimpleNamespace(scene_manager=SimpleNamespace(layout_manager=lm))

    def base_init(self, *args, **kwargs):
        self.robot = SimpleNamespace(arms=[SimpleNamespace(robot=robot)])
        self.key = SimpleNamespace(body_names=["right_aurora_positive_gel_link"])
        view = SimpleNamespace(create_rigid_contact_view=lambda *args, **kwargs: SimpleNamespace(sensor_count=1))
        self.contact = SimpleNamespace(source=SimpleNamespace(sim_view=view, phone_path="/folder"))

    geometry = SimpleNamespace(colliders=[("right_aurora_positive_gel_link", None, points, None)])
    with (
        patch.object(FolderTelemetry, "__init__", base_init),
        patch.object(rack_native, "rack_binding", return_value={}),
        patch("scripts.g1d.unscrew_runtime.robot.registered_urdf", return_value="registered.urdf"),
        patch("env.robot_manager.aurora_contract.planning_collision_contract", return_value={"registered": True}),
        patch.object(rack_native, "RobotGeometry", return_value=geometry) as build,
    ):
        telemetry = RackTelemetry(env, 0.75)
    build.assert_called_once_with("registered.urdf", margin=0, physics_contract={"registered": True})
    np.testing.assert_array_equal(telemetry.hand_points[0], points)
