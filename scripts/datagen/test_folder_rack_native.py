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
    with pytest.raises(JointEntryFailure, match="RRT candidate edge failed full collision sweep"):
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
    with pytest.raises(JointEntryFailure, match="RRT candidate edge failed full collision sweep"):
        plan_joint_entry(planner, [0.2], allow_rrt=True, max_iterations=3)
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
        geometry=SimpleNamespace(clear=lambda candidate, *args: (candidate["joint4"] == 0.0, None)),
    )
    joints = dict(zip(planner.names, np.ones(7)))
    result = alternate_entry_endpoint(planner, np.zeros(3), Rotation.identity(), joints, [], [], 0.12)
    assert len(calls) == 2 and np.array_equal(result[4:], np.zeros(3))
    assert all(joints[name] == 1.0 for name in planner.names)
    planner.geometry.clear = lambda *args: (False, {"kind": "robot_self_clearance"})
    assert alternate_entry_endpoint(planner, np.zeros(3), Rotation.identity(), joints, [], [], 0.12) is None
