from isaaclab.sim import SimulationContext
from isaacsim.core.simulation_manager import SimulationManager
from isaacsim.core.utils.prims import delete_prim, is_prim_path_valid
from isaacsim.core.utils.stage import get_current_stage
import numpy as np
from omegaconf import DictConfig, OmegaConf
from omni.physx import get_physx_simulation_interface
import omni.usd
from pxr import Gf, Sdf, Vt
from scipy.spatial.transform import Rotation
import torch

from scripts.objects import cup_profile

T = Sdf.ValueTypeNames
BODY_SCHEMAS = ["PhysicsRigidBodyAPI", "PhysicsMassAPI", "PhysxRigidBodyAPI"]
HULL_SCHEMAS = ["PhysicsCollisionAPI", "PhysicsMeshCollisionAPI", "PhysxCollisionAPI", "MaterialBindingAPI"]
# PhysX's cooked hull lies ~0.35 mm inside the bean's points; a positive rest offset puts the surface back where
# the points are (rigid_bean_probe.py)
REST_OFFSET = 0.00035
# Solver position iterations; PhysX solves a contact island with the most of its bodies'. With 4, a gripper closing
# on a cup filled with ~3000 grains converged so poorly that the cup was pushed 2 cm out of the grasp and tilted 20 deg,
# and the heap held until 120 deg before sliding out at once; 32 grips and pours as the real cup (86-93 deg onset).
ITERATIONS = 32
XFORM_ORDER = Vt.TokenArray(["xformOp:translate", "xformOp:orient", "xformOp:scale"])


class GranularObject:
    """Granular media (beans, grains) as one convex rigid body per grain, in place of FluidObject's PBD spheres.

    The grains come from a pack (scripts/g1d/rigid_bean_probe.py --pack): their settled poses in a container's frame,
    per-grain scale and mass, and the grain's hull. The layout entry (Fluid section, physics.type "granular") places
    that frame: default_pos / default_ori (w, x, y, z), env-local. physics: pack, count (the lowest `count` grains of
    the pack, so a smaller count is a lower fill), friction, friction_combine (PhysX combine mode with what the grains
    touch: "min" holds a grain on a cup wall by its own friction, not the average with the cup's), restitution,
    contact_offset, rest_offset, iterations;
    visual: color (linear RGB), roughness. With physics.cavity (a cup profile, scripts/objects/cup_profile.py, at
    cavity_scale) the frame is that cup's instead, and the grains the pack's that fit in its cavity, the pack turned
    `yaw` rad about its axis (its inner floor at `floor`, cup_profile.PACK_FLOOR): cup_profile.pack_fill.

    Like FluidObject, get_particle_positions()[0] are the grain centres, mapped to env-local by init_ori / init_pos
    (here the identity), so the bean counters and fill checks read either kind. `grain` (mean volume, packing) gives a
    cup's capacity in grains (round_cup_shape.capacity).
    """

    def __init__(
        self,
        prim_path: str,
        usd_path: str,
        inst_config: DictConfig,
        env_origin: torch.Tensor,
        default_pos: tuple,
        default_ori: tuple,
        scale: tuple = (1.0, 1.0, 1.0),
    ):
        self.prim_path = self.usd_prim_path = prim_path
        self.instance_name = prim_path.split("/")[-1]
        self.instance_config = inst_config
        cfg = inst_config if isinstance(inst_config, dict) else OmegaConf.to_container(inst_config, resolve=True)
        physics, visual = cfg.get("physics", {}), cfg.get("visual", {})
        self.env_origin = np.asarray(torch.as_tensor(env_origin).detach().cpu(), dtype=float)[:3]
        self.init_pos, self.init_ori = np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0])
        self.stage = get_current_stage()

        pack = np.load(physics["pack"])
        if physics.get("cavity"):
            order, pose = self._in_cavity(pack, physics)
        else:
            order = np.argsort(pack["pose"][:, 2], kind="stable")[: physics.get("count", len(pack["pose"]))]
            pose = pack["pose"][order]
        self.grain_scale, mass = pack["scale"][order], pack["mass"][order]
        frame = Rotation.from_quat(np.roll(np.asarray(default_ori, dtype=float), -1))
        self.local_pos = frame.apply(pose[:, :3]) + np.asarray(default_pos, dtype=float)
        self.local_quat = (frame * Rotation.from_quat(pose[:, 3:])).as_quat()  # x, y, z, w
        volume = float(pack["volume"]) * np.prod(self.grain_scale, axis=1)
        self.grain = dict(volume=float(volume.mean()), packing=float(pack["packing"]))
        self.count = len(order)
        self._author(pack["hull"], pack["faces"], mass, physics, visual)
        self.view = None

    @staticmethod
    def _in_cavity(pack, physics):
        """(pack indices, poses in the cup frame) of the pack's grains that fit in a cup's cavity
        (cup_profile.pack_fill), the pack turned `yaw` rad about its axis."""
        yaw = float(physics.get("yaw", 0.0))
        order, centres = cup_profile.pack_fill(
            physics["cavity"],
            float(physics.get("cavity_scale", 1.0)),
            pack["pose"][:, :3],
            cup_profile.grain_half(pack),
            float(physics.get("floor", cup_profile.PACK_FLOOR)),
            yaw,
            physics.get("count"),
        )
        turn = Rotation.from_euler("z", yaw) * Rotation.from_quat(pack["pose"][order, 3:])
        return order, np.c_[centres, turn.as_quat()]

    def _author(self, hull, faces, mass, physics, visual):
        """All grains in one Sdf change block: an Xform rigid body per grain with its convex hull mesh as collider and
        visual; one physics material and one preview surface shared by all."""
        layer = self.stage.GetEditTarget().GetLayer()
        root = Sdf.Path(self.prim_path)
        semi = np.abs(hull).max(axis=0)
        normals = hull / semi**2
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        points = Vt.Vec3fArray.FromNumpy(hull.astype(np.float32))
        normals = Vt.Vec3fArray.FromNumpy(normals.astype(np.float32))
        counts = Vt.IntArray([3] * len(faces))
        indices = Vt.IntArray(np.asarray(faces).reshape(-1).tolist())
        friction = float(physics.get("friction", 0.3))
        offset = float(physics.get("contact_offset", 0.001))
        rest = float(physics.get("rest_offset", REST_OFFSET))
        iters = int(physics.get("iterations", ITERATIONS))

        def prim(path, type_name, schemas=()):
            spec = Sdf.CreatePrimInLayer(layer, path)
            spec.specifier, spec.typeName = Sdf.SpecifierDef, type_name
            if schemas:
                spec.SetInfo("apiSchemas", Sdf.TokenListOp.CreateExplicit(list(schemas)))
            return spec

        def attr(spec, name, type_name, value, uniform=False):
            a = Sdf.AttributeSpec(spec, name, type_name, Sdf.VariabilityUniform if uniform else Sdf.VariabilityVarying)
            a.default = value
            return a

        def bind(spec, name, target):
            Sdf.RelationshipSpec(spec, name, custom=False).targetPathList.Prepend(target)

        self.stage.DefinePrim(self.prim_path, "Xform")  # and its ancestors: PhysX skips prims under an undefined one
        with Sdf.ChangeBlock():
            phys = prim(root.AppendChild("physics_material"), "Material", ["PhysicsMaterialAPI", "PhysxMaterialAPI"])
            attr(phys, "physics:staticFriction", T.Float, friction)
            attr(phys, "physics:dynamicFriction", T.Float, friction)
            if physics.get("friction_combine"):
                attr(phys, "physxMaterial:frictionCombineMode", T.Token, physics["friction_combine"], uniform=True)
            attr(phys, "physics:restitution", T.Float, float(physics.get("restitution", 0.1)))
            look = prim(root.AppendChild("look"), "Material")
            shader = prim(look.path.AppendChild("shader"), "Shader")
            attr(shader, "info:id", T.Token, "UsdPreviewSurface", uniform=True)
            color = Gf.Vec3f(*map(float, visual.get("color", (0.08, 0.01, 0.01))))
            attr(shader, "inputs:diffuseColor", T.Color3f, color)
            attr(shader, "inputs:roughness", T.Float, float(visual.get("roughness", 0.3)))
            surface = attr(shader, "outputs:surface", T.Token, "")
            attr(look, "outputs:surface", T.Token, "").connectionPathList.Prepend(surface.path)
            for i in range(self.count):
                body = prim(root.AppendChild(f"bean_{i}"), "Xform", BODY_SCHEMAS)
                x, y, z, w = map(float, self.local_quat[i])
                attr(body, "xformOp:translate", T.Double3, Gf.Vec3d(*map(float, self.local_pos[i])))
                attr(body, "xformOp:orient", T.Quatf, Gf.Quatf(w, x, y, z))
                attr(body, "xformOp:scale", T.Float3, Gf.Vec3f(*map(float, self.grain_scale[i])))
                attr(body, "xformOpOrder", T.TokenArray, XFORM_ORDER, uniform=True)
                attr(body, "physics:mass", T.Float, float(mass[i]))
                attr(body, "physxRigidBody:solverPositionIterationCount", T.Int, iters)
                attr(body, "physxRigidBody:solverVelocityIterationCount", T.Int, 1)
                attr(body, "physxRigidBody:maxDepenetrationVelocity", T.Float, 0.5)
                mesh = prim(body.path.AppendChild("hull"), "Mesh", HULL_SCHEMAS)
                attr(mesh, "points", T.Point3fArray, points)
                attr(mesh, "normals", T.Normal3fArray, normals).SetInfo("interpolation", "vertex")
                attr(mesh, "faceVertexCounts", T.IntArray, counts)
                attr(mesh, "faceVertexIndices", T.IntArray, indices)
                attr(mesh, "subdivisionScheme", T.Token, "none", uniform=True)
                attr(mesh, "physics:approximation", T.Token, "convexHull", uniform=True)
                attr(mesh, "physxCollision:contactOffset", T.Float, offset)
                attr(mesh, "physxCollision:restOffset", T.Float, rest)
                bind(mesh, "material:binding", look.path)
                bind(mesh, "material:binding:physics", phys.path)

    def initialize(self):
        get_physx_simulation_interface().flush_changes()
        sim = SimulationContext.instance()
        if sim is not None and sim.is_fabric_enabled():
            # PhysX writes poses to Fabric only for the bodies it found when it attached to the stage; grains spawned
            # later would render where they were spawned
            from omni.physxfabric import get_physx_fabric_interface

            fabric = get_physx_fabric_interface()
            fabric.detach_stage()
            fabric.attach_stage(omni.usd.get_context().get_stage_id())
        self._view()

    def _view(self):
        """The grains' rigid body view, made once PhysX has them (grains spawned while the simulation runs are only
        parsed at its next step)."""
        if self.view is None:
            view = SimulationManager.get_physics_sim_view().create_rigid_body_view(f"{self.prim_path}/bean_*")
            if view is None or view._backend is None or view.count != self.count:
                return None
            self.view = view
            world = np.c_[self.local_pos + self.env_origin, self.local_quat]
            self.init_transforms = torch.tensor(world, dtype=torch.float32, device=view.get_transforms().device)
            self._indices = torch.arange(self.count, dtype=torch.int32, device=self.init_transforms.device)
        return self.view

    def get_particle_positions(self):
        """Grain centres, env-local (init_pos / init_ori are the identity)."""
        if self._view() is None:
            return self.local_pos.copy(), None, None
        return self.view.get_transforms()[:, :3].cpu().numpy().astype(float) - self.env_origin, None, None

    def apply_saved_pose(self):
        """All grains back to the pack's settled poses, at rest."""
        if self._view() is None:
            return
        self.view.set_transforms(self.init_transforms, self._indices)
        zero = torch.zeros((self.count, 6), dtype=torch.float32, device=self.init_transforms.device)
        self.view.set_velocities(zero, self._indices)

    def destroy(self):
        self.view = None
        if is_prim_path_valid(self.prim_path):
            delete_prim(self.prim_path)
