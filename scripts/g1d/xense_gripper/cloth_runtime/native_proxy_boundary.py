"""Native cloth attachment to prescribed dynamic rigid fixtures; ideal no-slip, contact qualified."""

import json

import numpy as np
from pxr import Gf, PhysxSchema, UsdGeom, UsdPhysics, Vt


def prepare_fixtures(stage):
    """Create GPU rigid actors before physics initialization; no collision shapes."""
    from .model import asset_name

    for side in ["left", "right"]:
        names = (
            [f"{side}_dex1_finger_link_{number}_tip" for number in (1, 2)]
            if asset_name() == "g1d"
            else [f"{side}_aurora_{number}_gel_link" for number in ("positive", "negative")]
        )
        for name in names:
            path = f"/World/grasp_fixtures/{name}"
            if stage.GetPrimAtPath(path):
                continue
            x = UsdGeom.Xform.Define(stage, path)
            x.AddTranslateOp().Set(Gf.Vec3d(0, 0, 2))
            x.AddOrientOp().Set(Gf.Quatf(1))
            rigid = UsdPhysics.RigidBodyAPI.Apply(x.GetPrim())
            rigid.CreateKinematicEnabledAttr(False)
            mass = UsdPhysics.MassAPI.Apply(x.GetPrim())
            mass.CreateMassAttr(1.0)
            mass.CreateDiagonalInertiaAttr(Gf.Vec3f(0.01))
            PhysxSchema.PhysxRigidBodyAPI.Apply(x.GetPrim()).CreateDisableGravityAttr(True)


class NativeProxyBoundary:
    def __init__(self, access, dest):
        self.access = access
        self.dest = dest
        self.stage = access.view(0)[1].stage
        self.mesh = access.view(0)[1].mesh_prim_path
        self.fixtures = {}
        self.active = {}
        self.counter = 0
        self.events = []
        self.views = {}
        self.tick = 0
        self.commanded_velocities = {}
        for k, hand in enumerate(access.hands):
            for body in hand["tips"]:
                name = hand["key"].body_names[body]
                path = f"/World/grasp_fixtures/{name}"
                prim = self.stage.GetPrimAtPath(path)
                if not prim or not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                    raise RuntimeError("Native fixtures must be created before physics initialization")
                x = UsdGeom.Xform(prim)
                self.fixtures[k, body] = (path, x)
                self.move(k, body)

    def move(self, k, body):
        import torch

        path, x = self.fixtures[k, body]
        p = self.access.hands[k]["key"].data.body_link_pose_w[0, body]
        view = self.views.get((k, body))
        if view is None and self.tick > 5:
            from isaacsim.core.simulation_manager import SimulationManager

            candidate = SimulationManager.get_physics_sim_view().create_rigid_body_view(path)
            if candidate is not None and candidate.count == 1:
                self.views[k, body] = candidate
                view = candidate
        if view is not None:
            import torch

            target = p[[0, 1, 2, 4, 5, 6, 3]][None].contiguous().clone()
            index = torch.zeros(1, device=p.device, dtype=torch.int32)
            view.set_transforms(target, index)
            data = self.access.hands[k]["key"].data
            velocity = (
                torch.cat([data.body_lin_vel_w[0, body], data.body_ang_vel_w[0, body]])[None].contiguous().clone()
            )
            view.set_velocities(velocity, index)
            self.commanded_velocities[k, body] = velocity[0].clone()
        else:
            q = p.detach().cpu().numpy().astype(float)
            ops = x.GetOrderedXformOps()
            ops[0].Set(Gf.Vec3d(*q[:3]))
            ops[1].Set(Gf.Quatf(q[3], Gf.Vec3f(*q[4:])))

    def follow_all(self):
        self.tick += 1
        for k, body in self.fixtures:
            self.move(k, body)

    def capture(self, k, groups, rest):
        attachments = []
        for ids, offset, body in groups:
            self.move(k, body)
            path, x = self.fixtures[k, body]
            # Author a matching pose once when creating the native constraint. Frequent
            # USD edits force expensive rigid-actor resynchronization on this GPU backend.
            p = self.access.hands[k]["key"].data.body_link_pose_w[0, body].detach().cpu().numpy().astype(float)
            ops = x.GetOrderedXformOps()
            ops[0].Set(Gf.Vec3d(*p[:3]))
            ops[1].Set(Gf.Quatf(p[3], Gf.Vec3f(*p[4:])))
            self.counter += 1
            att = PhysxSchema.PhysxPhysicsAttachment.Define(
                self.stage, f"/World/grasp_fixtures/constraint_{self.counter}"
            )
            att.CreateAttachmentEnabledAttr(False)
            att.CreateActor0Rel().SetTargets([self.mesh])
            att.CreateActor1Rel().SetTargets([path])
            att.CreatePoints0Attr(Vt.Vec3fArray.FromNumpy(rest[ids.cpu().numpy()].astype(np.float32)))
            att.CreatePoints1Attr(Vt.Vec3fArray.FromNumpy(offset.detach().cpu().numpy().astype(np.float32)))
            att.GetAttachmentEnabledAttr().Set(True)
            attachments.append(att)
            self.events.append(
                dict(
                    proxy_physics_pose=self.views[k, body].get_transforms().cpu().numpy().tolist()
                    if (k, body) in self.views
                    else None,
                    event="attach",
                    hand=k,
                    fixture=path,
                    mesh=self.mesh,
                    ids=ids.cpu().tolist(),
                    mass_preserved=True,
                )
            )
        self.active[k] = attachments

    def update(self, k, groups):
        for ids, offset, body in groups:
            self.move(k, body)

    def release(self, k):
        for att in self.active.pop(k, []):
            att.GetAttachmentEnabledAttr().Set(False)
        self.events.append(dict(event="release", hand=k))

    def reaction_forces(self):
        result = {}
        for (hand, body), fixture in self.fixtures.items():
            name = self.access.hands[hand]["key"].body_names[body]
            channel = name.replace("_aurora_", "_").removesuffix("_gel_link")
            view = self.views.get((hand, body))
            command = self.commanded_velocities.get((hand, body))
            available = view is not None and command is not None
            force = (
                ((view.get_velocities()[0, :3] - command[:3]) / self.access.env.dt).detach().cpu().numpy().tolist()
                if available
                else [0.0, 0.0, 0.0]
            )
            result[channel] = dict(force_w_n=force, available=available, attachment_active=hand in self.active)
        return result

    def save(self):
        (self.dest / "native_proxy_events.json").write_text(json.dumps(self.events, indent=2))
