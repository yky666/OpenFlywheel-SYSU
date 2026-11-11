import os
import re

from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.assets.articulation import ArticulationCfg
import isaaclab.sim as sim_utils
from isaaclab.sim.spawners.from_files import from_files
import numpy as np
from pxr import Pcp, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade, Vt

from env.global_configs import ROBOTS_PATH
from env.robot_manager.robot_config import g1d_spec
from env.robot_manager.robot_config._g1d_trim import (
    BLACK_FACES,
    SCREWS,
    bumper_mesh,
    lidar_mesh,
    panel_meshes,
    screw_mesh,
)

FINGER_PADS = g1d_spec.FINGER_PADS

MATERIALS = {name: sim_utils.PreviewSurfaceCfg(**finish) for name, finish in g1d_spec.FINISHES.items()}
GLOSS_BLACK = sim_utils.PreviewSurfaceCfg(diffuse_color=(0.008, 0.008, 0.01), roughness=0.12)  # lidar, front panel
SCREW_STEEL = sim_utils.PreviewSurfaceCfg(diffuse_color=(0.55, 0.56, 0.58), metallic=1.0, roughness=0.2)
LINK_MATERIALS = g1d_spec.LINK_FINISHES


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


def _repair_imported_usd(usd):
    """Two defects of IsaacLab 3's URDF importer output, fixed in the generated layers:

    - it references a visual for every link, also links without one; Newton refuses the stage for those composition
      errors, so the dangling references are removed;
    - it puts a mesh collider's PhysicsCollisionAPI / PhysicsMeshCollisionAPI on the Xform above the mesh; Newton only
      collides geometry prims, so the fingers passed through what they grasped. The APIs move to the meshes (in the
      root layer, the collision prims made non-instanced)."""
    stage = Usd.Stage.Open(usd)
    _drop_dangling_references(stage)
    stage = Usd.Stage.Open(usd)
    proxies = Usd.TraverseInstanceProxies(Usd.PrimDefaultPredicate)
    holders = [p for p in stage.Traverse(proxies) if p.HasAPI(UsdPhysics.CollisionAPI) and not p.IsA(UsdGeom.Gprim)]
    if not holders:
        return
    for prim in stage.Traverse(proxies):
        if prim.GetName() == "collisions" and prim.IsInstance():
            stage.OverridePrim(prim.GetPath()).SetInstanceable(False)
    for path in [p.GetPath() for p in holders]:
        holder = stage.GetPrimAtPath(path)
        approximation = UsdPhysics.MeshCollisionAPI(holder).GetApproximationAttr().Get() or UsdPhysics.Tokens.convexHull
        for mesh in Usd.PrimRange(holder):
            if mesh.IsA(UsdGeom.Mesh):
                UsdPhysics.CollisionAPI.Apply(mesh)
                UsdPhysics.MeshCollisionAPI.Apply(mesh).CreateApproximationAttr(approximation)
        holder.RemoveAPI(UsdPhysics.MeshCollisionAPI)
        holder.RemoveAPI(UsdPhysics.CollisionAPI)
    stage.GetRootLayer().Save()


def _drop_dangling_references(stage):
    for error in stage.GetCompositionErrors():
        if error.errorType != Pcp.ErrorType_UnresolvedPrimPath:
            continue
        for spec in stage.GetPrimAtPath(error.rootSite.path).GetPrimStack():
            items = list(spec.referenceList.prependedItems)
            layers = [
                Sdf.Layer.FindOrOpen(spec.layer.ComputeAbsolutePath(r.assetPath)) if r.assetPath else spec.layer
                for r in items
            ]
            kept = [r for r, layer in zip(items, layers) if layer and layer.GetPrimAtPath(r.primPath)]
            if len(kept) != len(items):
                spec.referenceList.prependedItems = kept
                spec.layer.Save()


@sim_utils.clone
def _spawn_g1d(prim_path, cfg, *args, **kwargs):
    if hasattr(from_files, "spawn_from_usd_file"):  # IsaacLab 3: its URDF importer nests links under Geometry/
        usd = os.path.join(cfg.usd_dir, os.path.splitext(os.path.basename(cfg.asset_path))[0] + ".usd")
        _repair_imported_usd(usd)
        prim = from_files.spawn_from_usd_file(prim_path, usd, cfg, *args, **kwargs)
    else:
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
    for a, b in g1d_spec.filtered_pairs():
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


def get_robot_config(mobile=False):
    spec = g1d_spec.get_robot_spec(mobile)
    return ArticulationCfg(
        spawn=sim_utils.UrdfFileCfg(
            func=_spawn_g1d,
            asset_path=spec.urdf_path,
            usd_dir=f"{ROBOTS_PATH}/g1d/{'usd_mobile' if mobile else 'usd'}",  # reused while the URDF/config hash matches
            fix_base=spec.fix_base,
            activate_contact_sensors=True,  # FINGER_PADS
            merge_fixed_joints=False,  # keep d435_link / *_dex1_base_link for cameras and the EE frame
            joint_drive=sim_utils.UrdfConverterCfg.JointDriveCfg(
                gains=sim_utils.UrdfConverterCfg.JointDriveCfg.PDGainsCfg(stiffness=0.0, damping=0.0)
            ),
            rigid_props=sim_utils.RigidBodyPropertiesCfg(
                disable_gravity=spec.disable_gravity,
                max_depenetration_velocity=5.0,
            ),
            articulation_props=sim_utils.ArticulationRootPropertiesCfg(
                enabled_self_collisions=spec.self_collisions,
                solver_position_iteration_count=8,
                solver_velocity_iteration_count=0,
                fix_root_link=spec.fix_base,
            ),
        ),
        init_state=ArticulationCfg.InitialStateCfg(joint_pos=spec.init_joint_pos),
        actuators={name: ImplicitActuatorCfg(**group.as_kwargs()) for name, group in spec.actuators.items()},
    )
