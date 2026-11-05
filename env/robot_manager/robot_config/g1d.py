import json
import re

from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.assets.articulation import ArticulationCfg
import isaaclab.sim as sim_utils
from isaaclab.sim.spawners.from_files import from_files
import numpy as np
from pxr import Usd, UsdGeom, UsdPhysics, UsdShade, Vt

from env.global_configs import ROBOTS_PATH
from env.robot_manager.robot_config._g1d_trim import (
    BLACK_FACES,
    SCREWS,
    bumper_mesh,
    lidar_mesh,
    panel_meshes,
    screw_mesh,
)

# Real G1-D finish (product photo + head/wrist recordings). URDF colours are diffuse-only, so links matching
# these names get PBR materials; patterns are disjoint. add_black_trim adds the parts the meshes do not separate.
MATERIALS = {
    "metal": sim_utils.PreviewSurfaceCfg(diffuse_color=(0.62, 0.63, 0.65), metallic=1.0, roughness=0.5),  # matte
    "black": sim_utils.PreviewSurfaceCfg(diffuse_color=(0.02, 0.02, 0.02), roughness=0.3),  # smooth plastic
    "rubber": sim_utils.PreviewSurfaceCfg(diffuse_color=(0.02, 0.02, 0.02), roughness=0.85),
}
GLOSS_BLACK = sim_utils.PreviewSurfaceCfg(diffuse_color=(0.008, 0.008, 0.01), roughness=0.12)  # lidar, front panel
SCREW_STEEL = sim_utils.PreviewSurfaceCfg(diffuse_color=(0.55, 0.56, 0.58), metallic=1.0, roughness=0.2)
LINK_MATERIALS = {
    r"torso_link|AGV_link|LZ_.*_Link|.*_(shoulder_.*|elbow|wrist_.*)_link": "metal",
    r".*_dex1_.*|Yaw_Link|Pitching_Link|head_link|logo_link": "black",
    r".*_Wheel_Link": "rubber",
}


def _paint_faces(link, material, select):
    """Bind `material` to the faces of the link's meshes whose link-frame centroids pass `select`; the other faces
    keep the material bound to the link's visuals."""
    visuals = link.GetChild("visuals")
    visuals.SetInstanceable(False)
    base = UsdShade.MaterialBindingAPI(visuals).ComputeBoundMaterial()[0]
    UsdShade.MaterialBindingAPI(visuals).UnbindDirectBinding()  # a stronger-than-descendants binding hides subsets
    xform_cache = UsdGeom.XformCache()
    for p in Usd.PrimRange(visuals):
        if not p.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(p)
        to_link = np.array(xform_cache.ComputeRelativeTransform(p, link)[0])
        pts = np.array(mesh.GetPointsAttr().Get()) @ to_link[:3, :3] + to_link[3, :3]  # Gf acts on row vectors
        counts = np.array(mesh.GetFaceVertexCountsAttr().Get())
        centroids = np.add.reduceat(
            pts[np.array(mesh.GetFaceVertexIndicesAttr().Get())], np.r_[0, np.cumsum(counts)[:-1]]
        )
        faces = np.nonzero(select(centroids / counts[:, None]))[0].tolist()
        binding = UsdShade.MaterialBindingAPI.Apply(p)
        if base:
            binding.Bind(base)
        subset = binding.CreateMaterialBindSubset("black", Vt.IntArray(faces), UsdGeom.Tokens.face)
        UsdShade.MaterialBindingAPI.Apply(subset.GetPrim()).Bind(material)


def _link_triangles(link):
    """Triangles (n, 3, 3) of the link's visual meshes, in the link frame."""
    link.GetChild("visuals").SetInstanceable(False)
    xform_cache = UsdGeom.XformCache()
    tris = []
    for p in Usd.PrimRange(link.GetChild("visuals")):
        if not p.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(p)
        to_link = np.array(xform_cache.ComputeRelativeTransform(p, link)[0])
        pts = np.array(mesh.GetPointsAttr().Get()) @ to_link[:3, :3] + to_link[3, :3]
        counts, indices = mesh.GetFaceVertexCountsAttr().Get(), np.array(mesh.GetFaceVertexIndicesAttr().Get())
        start = 0
        for k in counts:
            face = indices[start : start + k]
            tris += [pts[[face[0], face[i], face[i + 1]]] for i in range(1, k - 1)]
            start += k
    return np.array(tris)


def _add_mesh(stage, path, mesh_data, material):
    points, counts, indices, normals = mesh_data
    mesh = UsdGeom.Mesh.Define(stage, path)  # visual only: no collision API
    mesh.CreatePointsAttr(points.tolist())
    mesh.CreateFaceVertexCountsAttr(counts)
    mesh.CreateFaceVertexIndicesAttr(indices.tolist())
    mesh.CreateDoubleSidedAttr(True)
    mesh.CreateNormalsAttr(normals.tolist())
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(material)


def add_black_trim(prim):
    """Parts of the G1-D articulation `prim` that its meshes do not separate (_g1d_trim.py): the arm faces in
    BLACK_FACES, the wrist SCREWS, and the chassis front panel with its windows, bumper and lidar. Call after binding
    the link materials."""
    stage = prim.GetStage()
    path = prim.GetPath().AppendPath("Looks/trim_black")
    MATERIALS["black"].func(str(path), MATERIALS["black"])
    black = UsdShade.Material(stage.GetPrimAtPath(path))
    path = prim.GetPath().AppendPath("Looks/trim_rubber")
    MATERIALS["rubber"].func(str(path), MATERIALS["rubber"])
    rubber = UsdShade.Material(stage.GetPrimAtPath(path))
    path = prim.GetPath().AppendPath("Looks/screw_steel")
    SCREW_STEEL.func(str(path), SCREW_STEEL)
    steel = UsdShade.Material(stage.GetPrimAtPath(path))
    for side in ("left", "right"):
        for suffix, select in BLACK_FACES.items():
            link = prim.GetChild(f"{side}_{suffix}")
            if link and link.GetChild("visuals"):
                _paint_faces(link, black, select)
        for suffix, sides, centres, radius in SCREWS:
            link = prim.GetChild(f"{side}_{suffix}")
            if side in sides and link and link.GetChild("visuals"):
                for part, mesh_data in screw_mesh(_link_triangles(link), centres, radius).items():
                    material = steel if part == "head" else rubber
                    _add_mesh(stage, link.GetPath().AppendChild(f"screw_{part}"), mesh_data, material)
    path = prim.GetPath().AppendPath("Looks/gloss_black")
    GLOSS_BLACK.func(str(path), GLOSS_BLACK)
    gloss = UsdShade.Material(stage.GetPrimAtPath(path))
    link = prim.GetChild("AGV_link")
    panel, windows = panel_meshes(_link_triangles(link))
    for name, mesh_data, material in (
        ("front_panel", panel, gloss),
        ("panel_windows", windows, rubber),
        ("bumper", bumper_mesh(), rubber),
        ("lidar", lidar_mesh(), gloss),
    ):
        _add_mesh(stage, link.GetPath().AppendChild(name), mesh_data, material)


@sim_utils.clone
def _spawn_g1d(prim_path, cfg, *args, **kwargs):
    prim = from_files.spawn_from_urdf.__wrapped__(prim_path, cfg, *args, **kwargs)
    materials = {}
    for name, material_cfg in MATERIALS.items():
        material_cfg.func(f"{prim_path}/Looks/{name}", material_cfg)  # returns the shader, not the material
        materials[name] = UsdShade.Material(prim.GetStage().GetPrimAtPath(f"{prim_path}/Looks/{name}"))
    for link in prim.GetChildren():
        visuals = link.GetChild("visuals")
        name = next((m for pattern, m in LINK_MATERIALS.items() if re.fullmatch(pattern, link.GetName())), None)
        if not visuals or name is None:
            continue
        visuals.SetInstanceable(False)  # material bindings are skipped on instanced prims
        sim_utils.bind_visual_material(str(visuals.GetPath()), str(materials[name].GetPath()))
    add_black_trim(prim)
    # Dex1-1 rack/carrier hulls overlap inside the gripper housing, and some neighbours are not parent-child:
    # filter the pairs listed with the v4 asset (scripts/g1d/build_asset.py).
    contract = json.loads(open(f"{ROBOTS_PATH}/g1d/physics_contract.json").read())
    pairs = [(a, b) for a, others in contract["filtered_pairs"].items() for b in others]
    for a, b in pairs + contract["additional_internal_slider_carrier_pairs"]:
        rel = UsdPhysics.FilteredPairsAPI.Apply(prim.GetChild(a)).CreateFilteredPairsRel()
        rel.AddTarget(prim.GetChild(b).GetPath())
    # The wrist camera's lens bezel is a solid shell 10-12 mm in front of the lens (the real one has the aperture),
    # so it blacked out the view unless the near plane sat at 3 cm, and a 3 cm near plane cut away a held cup's wall.
    # It stays a collider; only its visual is hidden, letting the camera's near plane come in to 1 cm (DEX1_RGB).
    for side in ("left", "right"):
        for p in Usd.PrimRange(prim.GetChild(f"{side}_dex1_model_base_link")):
            if "housing_visual" in p.GetName() and p.IsA(UsdGeom.Imageable):
                UsdGeom.Imageable(p).MakeInvisible()
    return prim


# Dex1-1 pad (Link{1,2}_3) of each finger joint; RobotManager puts a ContactSensor on them for the grip force.
FINGER_PADS = {f"{s}_dex1_finger_joint_{i}": f"{s}_dex1_finger_link_{i}_tip" for s in ("left", "right") for i in (1, 2)}


def get_robot_config(mobile=False):
    # Unitree G1-D with Dex1-1 grippers; URDFs built by scripts/g1d/build_asset.py. Tabletop (robot g1d, official
    # Standard version): chassis fixed. Mobile (robot g1d_mobile, Flagship): the chassis on virtual planar joints.
    name = "g1d_mobile_dex1" if mobile else "g1d_dex1"
    actuators = {
        # Official column speed 76.5 mm/s (AgvClient.HeightAdjust), shared by the two equal stages.
        "lift": ImplicitActuatorCfg(
            joint_names_expr=["LZ_.*_Joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=0.0765 / 2,
            stiffness=1e6,
            damping=1e4,
        ),
        "waist": ImplicitActuatorCfg(
            joint_names_expr=["Yaw_Joint", "torso_Joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=5.0,  # URDF
            stiffness=1e6,
            damping=1e4,
        ),
    }
    if mobile:
        # Official chassis limits (AgvClient.Move): 1.5 m/s, 0.6 rad/s.
        actuators["base_xy"] = ImplicitActuatorCfg(
            joint_names_expr=["base_[xy]_joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=1.5,
            stiffness=1e6,
            damping=1e4,
        )
        actuators["base_yaw"] = ImplicitActuatorCfg(
            joint_names_expr=["base_yaw_joint"],
            effort_limit_sim=1e4,
            velocity_limit_sim=0.6,
            stiffness=1e6,
            damping=1e4,
        )
    return ArticulationCfg(
        spawn=sim_utils.UrdfFileCfg(
            func=_spawn_g1d,
            asset_path=f"{ROBOTS_PATH}/g1d/{name}.urdf",
            usd_dir=f"{ROBOTS_PATH}/g1d/{'usd_mobile' if mobile else 'usd'}",  # reused while the URDF/config hash matches
            fix_base=True,
            activate_contact_sensors=True,  # FINGER_PADS
            merge_fixed_joints=False,  # keep d435_link / *_dex1_base_link for cameras and the EE frame
            joint_drive=sim_utils.UrdfConverterCfg.JointDriveCfg(
                gains=sim_utils.UrdfConverterCfg.JointDriveCfg.PDGainsCfg(stiffness=0.0, damping=0.0)
            ),
            rigid_props=sim_utils.RigidBodyPropertiesCfg(
                disable_gravity=True,
                max_depenetration_velocity=5.0,
            ),
            articulation_props=sim_utils.ArticulationRootPropertiesCfg(
                enabled_self_collisions=True,
                solver_position_iteration_count=8,
                solver_velocity_iteration_count=0,
                fix_root_link=True,
            ),
        ),
        init_state=ArticulationCfg.InitialStateCfg(
            joint_pos={
                "LZ_mt_Joint": 0.0,  # lift column stages, 0..0.21 m each; raise for taller tables
                "LZ_it_Joint": 0.0,
                "Yaw_Joint": 0.0,  # waist pitch (forward lean) despite the Unitree name
                "torso_Joint": 0.0,  # waist yaw
                ".*_shoulder_.*": 0.0,
                ".*_elbow_joint": -1.0,  # forearms raised (0 = forward at table height, through the objects)
                ".*_wrist_.*": 0.0,
                ".*_dex1_finger_joint_.*": -0.02,  # open (Dex1-1: positive closes)
                **({"base_.*_joint": 0.0} if mobile else {}),
            },
        ),
        actuators={
            **actuators,
            "arm": ImplicitActuatorCfg(
                joint_names_expr=[".*_shoulder_.*", ".*_elbow_joint", ".*_wrist_.*"],
                effort_limit_sim=100.0,
                velocity_limit_sim=5.0,
                stiffness=4400.0,
                damping=40.0,
                armature=0.01,
            ),
            "gripper": ImplicitActuatorCfg(
                joint_names_expr=[".*_dex1_finger_joint_.*"],
                # Real Dex1-1: motor PD kp=5 N*m/rad, target clipped 0.18 rad ahead (teleop); at ~8.3 mm/rad per
                # finger (assumed linear, uncalibrated) that is ~3.6e4 N/m and ~55 N per finger. Not measured.
                # Full force within ~1.5 mm, so thin handles are still squeezed before the stroke ends.
                effort_limit_sim=55.0,
                stiffness=3.6e4,
                # The real controllers clip each target near the current position (teleop +-0.18 rad plus smoothing),
                # so the real G1-D closes at ~0.064 m/s per finger (peak rate in the G1D teleop recordings, 30 Hz),
                # not the URDF's 0.2 m/s (Dex1-1 fastest setting, 0.24 s full stroke).
                velocity_limit_sim=0.064,
                damping=100,
            ),
        },
    )
