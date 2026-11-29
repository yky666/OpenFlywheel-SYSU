# ruff: noqa: E402
"""Native motor-only G1-D grasp, transfer, release and gravity nesting demonstration."""

from pathlib import Path
import time
import argparse
import os
import json
import hashlib
import numpy as np
from scipy.spatial.transform import Rotation
from g1d_kinematics import Kinematics
from nest_acceptance import NativeSupportLedger
from robot_profile import load_profile, fixed_assembly_pairs
from scene_profile import load_scene

p = argparse.ArgumentParser()
p.add_argument("--output", type=Path, required=True)
p.add_argument("--asset", type=Path, required=True)
p.add_argument("--robot-root", type=Path, required=True)
p.add_argument("--capture", action="store_true")
p.add_argument(
    "--scene", choices=["office", "counter", "shanghai", "school", "shenzhen"]
)
p.add_argument("--platform-root", type=Path)
p.add_argument("--dual-view", action="store_true")
p.add_argument("--render-stride", type=int, choices=[1, 8], default=1)
p.add_argument("--robot-variant", choices=["dex1", "aurora"], default="dex1")
p.add_argument("--replay", type=Path)
p.add_argument("--view", choices=["overview", "detail"], default="overview")
args = p.parse_args()
profile = load_profile(args.robot_root, args.robot_variant)
platform_root = args.platform_root or args.robot_root.parents[3]
scene_profile = load_scene(platform_root, args.scene)
heading_delta = Rotation.from_euler(
    "z", (scene_profile["root_yaw_deg"] - 90) if scene_profile else 0, degrees=True
)


def task_frame(point):
    if scene_profile is None:
        return np.asarray(point, dtype=float)
    return (
        np.asarray(scene_profile["root_position"])
        + heading_delta.apply(np.asarray(point) - [0, -0.76, 0.1115])
        + [0, 0, scene_profile["table_top_z"] - 0.75]
    )


out = args.output
out.mkdir(parents=True, exist_ok=False)
from isaacsim import SimulationApp

app = SimulationApp(
    {
        "headless": True,
        "hide_ui": False,
        "active_gpu": int(os.environ.get("R2W_GPU_INDEX", "1")),
        "physics_gpu": int(os.environ.get("R2W_GPU_INDEX", "1")),
        "disable_viewport_updates": False,
        "width": 960,
        "height": 720,
        "multi_gpu": False,
        "extra_args": [
            "--/app/userConfigPath=" + str(out / "kit-config"),
            "--/persistent/isaac/asset_root/default="
            + str(args.robot_root.parent.parent),
        ],
    }
)
import omni.usd
import omni.physx
from pxr import (
    Usd,
    UsdGeom,
    UsdPhysics,
    PhysxSchema,
    Gf,
    PhysicsSchemaTools,
    UsdShade,
    Sdf,
)
from isaacsim.core.api import World
from isaacsim.core.prims import SingleArticulation
from isaacsim.core.utils.types import ArticulationAction
import cv2
from omni.physx.bindings._physx import ContactEventType

world = World(
    stage_units_in_meters=1.0,
    physics_dt=1 / 240,
    rendering_dt=1 / 240,
    backend="numpy",
    device="cpu",
)
stage = omni.usd.get_context().get_stage()
# Reference the original cups, retaining their geometry, mass, SDF and materials.
scene = stage.DefinePrim("/World/Example", "Xform")
scene.GetReferences().AddReference(str(args.asset), "/World")
for name in ["Plinth"]:
    q = stage.GetPrimAtPath("/World/Example/" + name)
    if q:
        q.SetActive(False)
blue = "/World/Example/Objects/blue_cup"
white = "/World/Example/Objects/white_cup"
table = scene_profile["table_top_z"] if scene_profile else 0.75
for path, position in [
    (blue, task_frame([0.13, -0.43, 0.75])),
    (white, task_frame([0.23, -0.34, 0.75])),
]:
    x = UsdGeom.Xformable(stage.GetPrimAtPath(path))
    x.ClearXformOpOrder()
    position = np.array(position, dtype=float)
    position[2] += (
        scene_profile.get("initial_drop_clearance_m", 0.0) if scene_profile else 0.0
    )
    x.AddTranslateOp().Set(Gf.Vec3d(*position))
scene_hashes = {}
if scene_profile:
    room = stage.DefinePrim("/World/RegisteredScene", "Xform")
    room.GetReferences().AddReference(scene_profile["room_path"])
    UsdGeom.Xformable(room).AddTranslateOp().Set(
        Gf.Vec3d(*scene_profile["room_translation"])
    )
    room_source = Usd.Stage.Open(scene_profile["room_path"])
    scene_hashes = {
        layer.realPath: hashlib.sha256(Path(layer.realPath).read_bytes()).hexdigest()
        for layer in room_source.GetUsedLayers()
        if layer.realPath
    }
    scene_hashes.update(scene_profile["resolved_source_hashes"])
    configuration = Path(__file__).with_name("registered_scenes.json")
    scene_hashes[str(configuration)] = hashlib.sha256(
        configuration.read_bytes()
    ).hexdigest()
    scene_evidence = dict(
        scene_profile,
        usd_layer_hashes=scene_hashes,
        native_collision_paths=[
            str(v.GetPath())
            for v in Usd.PrimRange(room)
            if v.HasAPI(UsdPhysics.CollisionAPI)
        ],
        synthetic_support_added=False,
    )
    (out / "scene_binding.json").write_text(
        json.dumps(scene_evidence, ensure_ascii=False, indent=2)
    )
else:
    # Table is the only newly authored support; no cup scale/material changes.
    top = UsdGeom.Cube.Define(stage, "/World/Table")
    top.CreateSizeAttr(1.0)
    top.AddTranslateOp().Set(Gf.Vec3d(0, -0.24, 0.725))
    top.AddScaleOp().Set(Gf.Vec3f(0.8, 0.8, 0.05))
    top.CreateDisplayColorAttr([(0.45, 0.38, 0.29)])
    UsdPhysics.CollisionAPI.Apply(top.GetPrim())
robot_prim = stage.DefinePrim("/World/Robot", "Xform")
robot_usd = args.robot_root / "usd" / profile.usd_name
robot_prim.GetReferences().AddReference(str(robot_usd))
root_position = np.array(
    scene_profile["root_position"] if scene_profile else [0.0, -0.76, 0.1115]
)
root_rotation = Rotation.from_euler(
    "z", scene_profile["root_yaw_deg"] if scene_profile else 90, degrees=True
)
x = UsdGeom.Xformable(robot_prim)
x.ClearXformOpOrder()
x.AddTranslateOp().Set(Gf.Vec3d(*root_position))
q = root_rotation.as_quat()
x.AddOrientOp(UsdGeom.XformOp.PrecisionDouble).Set(
    Gf.Quatd(float(q[3]), Gf.Vec3d(*q[:3]))
)
contract = json.loads((args.robot_root / "physics_contract.json").read_text())
links = {pr.GetName(): pr for pr in Usd.PrimRange(robot_prim)}
for name, others in contract["filtered_pairs"].items():
    if name in links:
        api = UsdPhysics.FilteredPairsAPI.Apply(links[name])
        api.CreateFilteredPairsRel().SetTargets(
            [links[v].GetPath() for v in others if v in links]
        )
for a, b in contract["additional_internal_slider_carrier_pairs"]:
    if a in links and b in links:
        UsdPhysics.FilteredPairsAPI.Apply(links[a]).CreateFilteredPairsRel().AddTarget(
            links[b].GetPath()
        )
if args.robot_variant == "aurora":
    for a, b in fixed_assembly_pairs(args.robot_root / profile.urdf_name):
        UsdPhysics.FilteredPairsAPI.Apply(links[a]).CreateFilteredPairsRel().AddTarget(
            links[b].GetPath()
        )
for pr in Usd.PrimRange(robot_prim):
    if pr.HasAPI(UsdPhysics.RigidBodyAPI):
        PhysxSchema.PhysxRigidBodyAPI.Apply(pr).CreateDisableGravityAttr(True)
    if pr.IsA(UsdPhysics.Joint):
        linear = pr.IsA(UsdPhysics.PrismaticJoint)
        drive = UsdPhysics.DriveAPI.Apply(pr, "linear" if linear else "angular")
        finger = "finger_joint" in pr.GetName() or "_jaw_joint" in pr.GetName()
        body = pr.GetName() in [
            "LZ_mt_Joint",
            "LZ_it_Joint",
            "Yaw_Joint",
            "torso_Joint",
        ]
        drive.CreateStiffnessAttr(
            profile.stiffness if finger else 1e6 if body else 4400.0
        )
        drive.CreateDampingAttr(100.0 if finger else 1e4 if body else 40.0)
        drive.CreateMaxForceAttr(
            profile.force_limit if finger else 1e4 if body else 100.0
        )
        if linear:
            PhysxSchema.PhysxJointAPI.Apply(pr).CreateMaxJointVelocityAttr(
                profile.velocity_limit if finger else 0.03825
            )
# Apply the same documented G1-D finish palette as the platform; visuals only.
materials = {}
for label, color, metal in [
    ("black", (0.02, 0.02, 0.02), 0.0),
    ("metal", (0.62, 0.63, 0.65), 1.0),
    ("aurora_base", (0.35, 0.37, 0.40), 0.7),
    ("aurora_gel", (0.12, 0.18, 0.23), 0.0),
]:
    mat = UsdShade.Material.Define(stage, "/World/ReviewLooks/" + label)
    shader = UsdShade.Shader.Define(stage, str(mat.GetPath()) + "/Surface")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(color)
    shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metal)
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.5 if metal else 0.3)
    mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    materials[label] = mat
for prim in Usd.PrimRange(robot_prim):
    if prim.GetName() == "visuals" or (
        prim.IsA(UsdGeom.Mesh) and "/visuals/" in str(prim.GetPath())
    ):
        path = str(prim.GetPath())
        label = (
            "black"
            if any(
                k in path
                for k in ["dex1", "Yaw_Link", "Pitching_Link", "head_link", "Wheel"]
            )
            else "metal"
        )
        if "_aurora_" in path:
            label = (
                "aurora_gel"
                if "_gel_link" in path
                else "aurora_base"
                if "_base_link" in path
                else "black"
            )
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(
            materials[label], UsdShade.Tokens.strongerThanDescendants
        )
robot = world.scene.add(SingleArticulation("/World/Robot", name="g1d"))
# Native contact reports; no attachment, pose override, or suction proxy.
contacts = []
contact_samples = []
active = set()
pad_impulses = np.zeros(2)
support_impulse = np.zeros(1)
tactile_names = [
    side + "_aurora_" + jaw + "_gel_link"
    for side in ["left", "right"]
    for jaw in ["positive", "negative"]
]
tactile_impulses = np.zeros(4)
support_receipt = NativeSupportLedger()
forbidden_events = []
for path in [blue, white] + [
    str(v.GetPath()) for k, v in links.items() if v.HasAPI(UsdPhysics.RigidBodyAPI)
]:
    PhysxSchema.PhysxContactReportAPI.Apply(
        stage.GetPrimAtPath(path)
    ).CreateThresholdAttr(0.0)


def callback(headers, data):
    for h in headers:
        a = str(PhysicsSchemaTools.intToSdfPath(h.actor0))
        b = str(PhysicsSchemaTools.intToSdfPath(h.actor1))
        contacts.append((a, b))
        pair = tuple(sorted((a, b)))
        impulse = sum(
            float(np.linalg.norm(np.array(item.impulse)))
            for item in data[
                h.contact_data_offset : h.contact_data_offset + h.num_contact_data
            ]
        )
        samples = data[
            h.contact_data_offset : h.contact_data_offset + h.num_contact_data
        ]
        minimum_separation = min(
            (float(item.separation) for item in samples), default=float("inf")
        )
        if h.num_contact_data and (blue in a + b or white in a + b):
            contact_samples.append(
                dict(
                    step=globals().get("stepno", 0),
                    a=a,
                    b=b,
                    separation_m=minimum_separation,
                    impulse_ns=impulse,
                    points=[
                        dict(
                            position=list(v.position),
                            normal=list(v.normal),
                            impulse=list(v.impulse),
                            separation_m=float(v.separation),
                        )
                        for v in samples
                    ],
                )
            )
        room_contact = "/World/RegisteredScene" in a + b
        robot_actor = a if "/Robot/" in a else b
        scene_actor = b if "/Robot/" in a else a
        allowed_wheel_floor = (
            room_contact
            and any(k in robot_actor.lower() for k in ["wheel", "agv_link"])
            and any(k in scene_actor.lower() for k in ["floor", "ground"])
        )
        if (
            "/Robot/" in a + b
            and ("/World/Table" in a + b or white in a + b or room_contact)
            and not allowed_wheel_floor
        ):
            if minimum_separation < -0.001 or (
                minimum_separation < 0.003 and impulse > 0.0001
            ):
                forbidden_events.append(
                    dict(
                        a=a,
                        b=b,
                        minimum_separation_m=minimum_separation,
                        impulse_ns=impulse,
                        control_step=globals().get("stepno", 0),
                    )
                )
        if blue in a + b and white in a + b:
            support_impulse[0] += impulse
            support_receipt.observe(
                h.type == ContactEventType.CONTACT_LOST,
                impulse,
                globals().get("stepno", 0),
            )
        if args.robot_variant == "aurora":
            for channel, gel in enumerate(tactile_names):
                if gel in a + b and "/Robot/" not in (b if gel in a else a):
                    tactile_impulses[channel] += impulse
        for i, pad_name in enumerate(profile.pad_links):
            if blue in a + b and pad_name in a + b:
                pad_impulses[i] += impulse
        if h.type == ContactEventType.CONTACT_LOST:
            active.discard(pair)
        else:
            active.add(pair)


subscription = (
    omni.physx.get_physx_simulation_interface().subscribe_contact_report_events(
        callback
    )
)
material_evidence = {}
for prim in stage.Traverse():
    attrs = {
        a.GetName(): a.Get()
        for a in prim.GetAttributes()
        if any(k in a.GetName().lower() for k in ["friction", "restitution"])
    }
    if attrs:
        material_evidence[str(prim.GetPath())] = attrs
(out / "physics_materials.json").write_text(
    json.dumps(material_evidence, indent=2, default=str)
)
# Bootstrap the robot without exposing cups to its imported zero/rest pose.
# Cups enter the solver at their authored initial placement only after pose setup.
if scene_profile:
    for path in [blue, white]:
        stage.GetPrimAtPath(path).SetActive(False)
world.reset()
names = robot.dof_names
idx = {n: i for i, n in enumerate(names)}
initial = {n: 0.0 for n in names}
for n in names:
    if "elbow_joint" in n:
        initial[n] = -1.0
    if "finger_joint" in n or "_jaw_joint" in n:
        initial[n] = profile.open_q
initial.update(
    LZ_mt_Joint=scene_profile["task_lift"][0] if scene_profile else 0.035,
    LZ_it_Joint=scene_profile["task_lift"][1] if scene_profile else 0.035,
    Yaw_Joint=0.25,
)
q = np.array([initial[n] for n in names])
robot.set_joint_positions(q)
robot.set_joint_velocities(np.zeros_like(q))
robot.apply_action(ArticulationAction(joint_positions=q))
if scene_profile:
    for _ in range(24):
        world.step(render=True)
    for path in [blue, white]:
        stage.GetPrimAtPath(path).SetActive(True)
root = np.eye(4)
root[:3, :3] = root_rotation.as_matrix()
root[:3, 3] = root_position
kin = Kinematics(
    args.robot_root / profile.urdf_name, root, initial, profile.mount, profile.tcp
)
arm = [idx[n] for n in kin.names]
fingers = [idx[n] for n in profile.jaw_names]
rotation = (
    heading_delta
    * Rotation.from_euler("z", 180, degrees=True)
    * Rotation.from_euler("y", 90, degrees=True)
)
from omni.kit.viewport.utility import get_active_viewport, capture_viewport_to_file

camera = UsdGeom.Camera.Define(stage, "/World/ReviewCamera")
camera.CreateFocalLengthAttr(28.0 if args.view == "overview" else 35.0)
camera.CreateClippingRangeAttr(Gf.Vec2f(0.01, 20.0))
eye = (
    Gf.Vec3d(1.65, -2.1, 1.65) if args.view == "overview" else Gf.Vec3d(0.8, 0.15, 1.15)
)
target = (
    Gf.Vec3d(0, -0.4, 0.75) if args.view == "overview" else Gf.Vec3d(0.13, -0.34, 0.85)
)
UsdGeom.Xformable(camera).MakeMatrixXform().Set(
    Gf.Matrix4d(1)
    .SetLookAt(
        Gf.Vec3d(*task_frame(eye)), Gf.Vec3d(*task_frame(target)), Gf.Vec3d(0, 0, 1)
    )
    .GetInverse()
)
from omni.kit.viewport.utility import get_active_viewport_window

viewport_window = get_active_viewport_window()
if viewport_window is not None:
    viewport_window.visible = True
viewport = get_active_viewport()
viewport.updates_enabled = True
viewport.camera_path = "/World/ReviewCamera"
viewport.set_texture_resolution((960, 720))
detail_viewport = None
if args.dual_view:
    from omni.kit.viewport.utility import create_viewport_window

    detail_camera = UsdGeom.Camera.Define(stage, "/World/ContactCamera")
    detail_camera.CreateFocalLengthAttr(35.0)
    detail_camera.CreateClippingRangeAttr(Gf.Vec2f(0.01, 20.0))
    UsdGeom.Xformable(detail_camera).MakeMatrixXform().Set(
        Gf.Matrix4d(1)
        .SetLookAt(
            Gf.Vec3d(*task_frame([0.75, -0.05, 1.12])),
            Gf.Vec3d(*task_frame([0.18, -0.37, 0.84])),
            Gf.Vec3d(0, 0, 1),
        )
        .GetInverse()
    )
    detail_window = create_viewport_window(
        "Native contact detail",
        width=960,
        height=720,
        camera_path="/World/ContactCamera",
    )
    if detail_window is None:
        raise RuntimeError("Cannot create contact-detail viewport")
    detail_window.visible = True
    detail_viewport = detail_window.viewport_api
    detail_viewport.set_texture_resolution((960, 720))
    detail_viewport.updates_enabled = True
from pxr import UsdLux

light = UsdLux.DomeLight.Define(stage, "/World/ReviewLight")
light.CreateIntensityAttr(200.0 if scene_profile else 1200.0)
(out / "frames").mkdir()


# Drive physics and rendering from the same240Hz clock. Capture every eighth
# native step, so30Hz video never requires mixed manual/timeline stepping.
def capture_without_physics():
    before = world.current_time
    world.render()
    if abs(world.current_time - before) > 1e-8:
        raise RuntimeError("Rendering advanced native physics")


# Environment initialization: settle the untouched start and warm both sensor
# graphs before the recorded episode begins. No task action is omitted.
for _ in range(120):
    world.step(render=True)

writer = (
    cv2.VideoWriter(
        str(out / "complete.mp4"),
        cv2.VideoWriter_fourcc(*"mp4v"),
        30,
        (1920 if args.dual_view else 960, 720),
    )
    if args.capture
    else None
)
episode_start_time = world.current_time
trace = []
phase = "settle"
held_lift = False
stable = 0
stepno = 0
forbidden_seen = forbidden_events
held_lift_frames = 0
written_frames = 0
bbox = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default", "render", "proxy"])


def actual_tcp():
    T = UsdGeom.Xformable(links[profile.mount]).ComputeLocalToWorldTransform(0)
    return np.array(T.Transform(Gf.Vec3d(*profile.tcp)))


def geometry(path):
    bbox.Clear()
    b = bbox.ComputeWorldBound(stage.GetPrimAtPath(path)).ComputeAlignedRange()
    return np.array(b.GetMin()), np.array(b.GetMax())


def pose(path):
    T = UsdGeom.Xformable(stage.GetPrimAtPath(path)).ComputeLocalToWorldTransform(0)
    return np.array(T.ExtractTranslation()), Rotation.from_matrix(np.array(T)[:3, :3].T)


def emit(count=1):
    global stepno, held_lift, stable, held_lift_frames, written_frames
    for _ in range(count):
        pad_impulses[:] = 0
        support_impulse[:] = 0
        tactile_impulses[:] = 0
        robot.apply_action(ArticulationAction(joint_positions=q))
        control_start_time = world.current_time
        if writer is not None:
            image_path = out / "frames" / ("frame_%06d.png" % (stepno + 1))
            _capture = capture_viewport_to_file(viewport, str(image_path))
            if args.dual_view:
                detail_path = out / "frames" / ("detail_%06d.png" % (stepno + 1))
                _detail_capture = capture_viewport_to_file(
                    detail_viewport, str(detail_path)
                )

        for substep in range(8):
            tick_start = world.current_time
            world.step(
                render=(substep % args.render_stride == args.render_stride - 1),
                update_fabric=True,
            )
            if abs(world.current_time - tick_start - 1 / 240) > 1e-7:
                raise RuntimeError("Native physics tick differs from240Hz")
        if abs(world.current_time - control_start_time - 1.0 / 30) > 1e-7:
            raise RuntimeError(
                "A control did not consume exactly eight240Hz physics steps"
            )
        stepno += 1
        lo, hi = geometry(blue)
        wl, wh = geometry(white)
        bp, br = pose(blue)
        wp, wr = pose(white)
        tcp = actual_tcp()
        pairs = list(active)
        pad = [
            any(blue in a + b and pad_name in a + b for a, b in pairs)
            for pad_name in profile.pad_links
        ]
        force_grasp = all(pad) and bool(np.all(pad_impulses > 0.01))
        held_lift_frames = (
            held_lift_frames + 1 if force_grasp and lo[2] > table + 0.03 else 0
        )
        if held_lift_frames >= 15:
            held_lift = True
        tilt = float(np.degrees(np.arccos(np.clip(br.as_matrix()[2, 2], -1, 1))))
        lateral = float(np.linalg.norm((lo[:2] + hi[:2] - wl[:2] - wh[:2]) / 2))
        insert = float(wh[2] - lo[2])
        slide = (
            float(np.linalg.norm(wp[:2] - white_start[:2]))
            if "white_start" in globals()
            else 0.0
        )
        released = not any(blue in a + b and "/Robot/" in a + b for a, b in pairs)
        cup_contact = any(blue in a + b and white in a + b for a, b in pairs)
        velocity = (
            (bp - np.array(trace[-1]["blue_position"])) * 30 if trace else np.zeros(3)
        )
        white_tilt = float(np.degrees(np.arccos(np.clip(wr.as_matrix()[2, 2], -1, 1))))
        success = (
            not forbidden_seen
            and cup_contact
            and support_receipt.qualified(cup_contact)
            and white_tilt < 5
            and np.linalg.norm(velocity) < 0.01
            and held_lift
            and released
            and np.linalg.norm(tcp - (lo + hi) / 2) > 0.05
            and lateral < 0.022
            and insert > 0.051
            and tilt < 5
            and slide < 0.01
        )
        stable = stable + 1 if success else 0
        row = dict(
            step=stepno,
            physics_time_s=world.current_time - episode_start_time,
            phase=phase,
            blue_position=bp.tolist(),
            blue_velocity_m_s=velocity.tolist(),
            cup_contact=cup_contact,
            support_impulse_ns=float(support_impulse[0]),
            support_contact_proven=support_receipt.qualified(cup_contact),
            support_last_impulse_ns=support_receipt.impulse_ns,
            support_receipt_step=support_receipt.control_step,
            white_tilt_deg=white_tilt,
            held_lift_frames=held_lift_frames,
            blue_bottom=lo[2],
            inserted_m=insert,
            lateral_m=lateral,
            tilt_deg=tilt,
            goal_slide_m=slide,
            bilateral_pad=pad,
            pad_impulses_ns=pad_impulses.tolist(),
            tactile_impulses_ns=tactile_impulses.tolist()
            if args.robot_variant == "aurora"
            else None,
            force_grasp=force_grasp,
            held_lift_seen=held_lift,
            released=released,
            stable=stable,
            tcp=tcp.tolist(),
            q=robot.get_joint_positions().tolist(),
            target=q.tolist(),
        )
        trace.append(row)
        if writer is not None:
            # Native viewport readback avoids asynchronous sensor annotator
            # cadence. The simulator remains physically frozen while reading.
            frame = None
            for _ in range(300):
                capture_without_physics()
                time.sleep(0.01)
                if image_path.exists():
                    frame = cv2.imread(str(image_path))
                    if frame is not None:
                        if args.dual_view:
                            detail_frame = (
                                cv2.imread(str(detail_path))
                                if detail_path.exists()
                                else None
                            )
                            if detail_frame is None:
                                frame = None
                                continue
                            frame = np.hstack([frame, detail_frame])
                        break
            if frame is None:
                raise RuntimeError("Native viewport readback unavailable")
            if frame is not None:
                cv2.putText(
                    frame,
                    phase + " | step " + str(stepno),
                    (20, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (255, 255, 255),
                    2,
                )
                writer.write(frame)
                written_frames += 1
                if stepno in [60, 180, 300]:
                    cv2.imwrite(str(out / ("frame_" + str(stepno) + ".jpg")), frame)
        if stepno % 30 == 0:
            (out / "progress.json").write_text(json.dumps(row))
            print("PROGRESS", stepno, phase, lo[2], pad, flush=True)


def move(point, count, label):
    global phase, q
    phase = label
    start = q.copy()
    target = kin.solve(
        np.array(point),
        rotation,
        np.array([-0.8, -1.2, 1.0, -0.8, 0.3, 1.1, 0.7])
        if label == "hover"
        else q[arm],
    )
    count = max(count, int(np.ceil(1.875 * np.max(np.abs(target - q[arm])) / 0.8 * 30)))
    for i in range(1, count + 1):
        u = i / count
        s = u**3 * (10 + u * (-15 + 6 * u))
        q[arm] = start[arm] + s * (target - start[arm])
        emit()
    actual = actual_tcp()
    if np.linalg.norm(actual - point) > 0.006:
        raise RuntimeError("Actual TCP did not reach " + label + ": " + str(actual))


try:
    if args.replay:
        recorded = json.loads(args.replay.read_text())
        white_start = pose(white)[0]
        deviations = []
        for sample in recorded:
            phase = sample["phase"]
            q[:] = sample["target"]
            emit()
            deviations.append(
                float(
                    np.max(
                        np.abs(robot.get_joint_positions() - np.asarray(sample["q"]))
                    )
                )
            )
        replay_error = max(deviations, default=float("inf"))
        if stable < 30 or not held_lift or replay_error > 0.001:
            raise RuntimeError(
                "Recorded-action replay failed: stable="
                + str(stable)
                + " error="
                + str(replay_error)
            )
        result = dict(
            passed=True,
            controls=stepno,
            stable_frames=stable,
            forbidden_contacts=forbidden_seen,
            replay_max_joint_state_error=replay_error,
            final=trace[-1],
        )
    else:
        emit(60)
        white_start = pose(white)[0]
        if scene_profile:
            for path, expected in [
                (blue, task_frame([0.13, -0.43, 0.75])),
                (white, task_frame([0.23, -0.34, 0.75])),
            ]:
                settled, _ = pose(path)
                if (
                    np.linalg.norm(settled[:2] - expected[:2]) > 0.005
                    or abs(geometry(path)[0][2] - table) > 0.002
                ):
                    raise RuntimeError(
                        "Initial cup layout is not settled on the registered worktop: "
                        + path
                    )
        lo, hi = geometry(blue)
        grab = (lo + hi) / 2
        grab[2] = hi[2] + (0.002 if args.robot_variant == "dex1" else -0.003)
        # Pinch the near rim wall: one actual pad inside, the other outside.
        grab[:2] += heading_delta.apply([0, (hi[1] - lo[1]) / 2 - 0.002, 0])[:2]
        move([grab[0], grab[1], grab[2] + 0.15], 120, "hover")
        move(grab, 90, "descend")
        phase = "close"
        for value in np.linspace(
            profile.open_q,
            profile.close_q,
            120 if args.robot_variant == "aurora" else 90,
        ):
            q[fingers] = profile.closing_target(
                value, robot.get_joint_positions()[fingers]
            )
            emit()
            if trace[-1]["force_grasp"]:
                q[fingers] = profile.closing_target(
                    profile.close_q, robot.get_joint_positions()[fingers]
                )
                break
        emit(30)
        move(grab + [0, 0, 0.13], 120, "lift")
        if not held_lift:
            raise RuntimeError("No bilateral-pad grasp and native held lift")
        # Correct the measured held-cup tilt using the actual robot wrist,
        # rather than assuming a frictional rim grasp preserves orientation.
        for _ in range(2):
            cup_rotation = pose(blue)[1]
            cup_tilt = np.degrees(
                np.arccos(np.clip(cup_rotation.as_matrix()[2, 2], -1, 1))
            )
            if cup_tilt < 2:
                break
            T = UsdGeom.Xformable(links[profile.mount]).ComputeLocalToWorldTransform(0)
            rotation = cup_rotation.inv() * Rotation.from_matrix(np.array(T)[:3, :3].T)
            move(actual_tcp(), 120, "upright_held")
        if np.degrees(np.arccos(np.clip(pose(blue)[1].as_matrix()[2, 2], -1, 1))) > 3:
            raise RuntimeError("Held cup could not be made upright before insertion")
        lo, hi = geometry(blue)
        wl, wh = geometry(white)
        tcp = actual_tcp()
        offset = tcp - (lo + hi) / 2
        goal = (wl + wh) / 2
        move([goal[0] + offset[0], goal[1] + offset[1], tcp[2]], 120, "transfer")
        lo, hi = geometry(blue)
        tcp = actual_tcp()
        place = tcp + np.array([0, 0, wh[2] - 0.062 - lo[2]])
        move(place, 90, "lower_above_rim")
        phase = "release"
        for value in np.linspace(q[fingers[0]], profile.open_q, 60):
            q[fingers] = value
            emit()
        # Clear both full finger carriers vertically before any lateral retreat.
        # A diagonal 10mm rise swept the inner finger through the cup rim.
        move(place + [0, 0, 0.12], 90, "lift_clear")
        move(place + heading_delta.apply([0, -0.10, 0.12]), 120, "withdraw")
        phase = "settle_nested"
        emit(150)
        if stable < 30:
            raise RuntimeError("Nesting/release stability did not pass30 frames")
        result = dict(
            passed=True,
            controls=stepno,
            stable_frames=stable,
            forbidden_contacts=forbidden_seen,
            final=trace[-1],
        )
except Exception as e:
    result = dict(
        passed=False, error=repr(e), controls=stepno, final=trace[-1] if trace else None
    )
finally:
    if writer is not None:
        writer.release()
        result["video_frames"] = written_frames
        if written_frames != stepno:
            result["passed"] = False
            result["video_error"] = "Video frame count does not match controls"
    if args.robot_variant == "aurora":
        with (out / "tactile_contacts.jsonl").open("w") as stream:
            for row in trace:
                stream.write(
                    json.dumps(
                        dict(
                            frame_id=row["step"],
                            time_s=row["physics_time_s"],
                            channels=tactile_names,
                            impulse_ns=row["tactile_impulses_ns"],
                            mean_native_force_n=(
                                np.array(row["tactile_impulses_ns"]) * 30
                            ).tolist(),
                            mode="rigid-gel native contact; no calibrated optical tactile claim",
                        )
                    )
                    + "\n"
                )
    result["forbidden_contacts"] = forbidden_seen
    result["acceptance_version"] = "g1d_native_nest_v3_240hz_controlled_insertion"
    stage.GetRootLayer().Export(str(out / "scene.usda"))
    (out / "result.json").write_text(json.dumps(result, indent=2))
    (out / "trace.json").write_text(json.dumps(trace))
    (out / "contacts.json").write_text(json.dumps(contacts))
    (out / "contact_samples.json").write_text(json.dumps(contact_samples))
    bindings = {
        "robot_usd": str(robot_usd),
        "robot_asset": profile.asset_id,
        "physical_gpu_index": int(os.environ.get("R2W_GPU_INDEX", "1")),
        "gripper": "Aurora Lite V7" if args.robot_variant == "aurora" else "Dex1-1",
        "upstream_asset": str(args.asset),
        "cup_geometry_and_physics_unchanged": True,
        "attachment_constraints": False,
        "layout_adapted": True,
        "control_hz": 30,
        "joint_names": names,
        "tcp_mount": profile.mount,
        "tcp_offset_m": list(profile.tcp),
        "contact_pad_links": list(profile.pad_links),
        "physics_hz": 240,
        "scene": args.scene,
        "robot_initialized_before_cup_activation": bool(scene_profile),
        "dual_view": args.dual_view,
        "render_stride": args.render_stride,
        "sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [
                args.asset,
                args.robot_root / profile.urdf_name,
                args.robot_root / "physics_contract.json",
                robot_usd,
                *sorted((args.robot_root / "usd/configuration").glob("*.usd")),
                *[
                    args.robot_root / n
                    for n in ["model_contract.json", "fusion_contract.json"]
                    if (args.robot_root / n).exists()
                ],
            ]
        },
    }
    bindings["sha256"].update(scene_hashes)
    (out / "asset_binding.json").write_text(json.dumps(bindings, indent=2))
    print("RESULT", json.dumps(result), flush=True)
    app.close()
