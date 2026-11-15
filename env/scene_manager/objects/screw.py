"""Native screw object reset, including the independent releasable cap body.

Object state writes occur only in environment reset/offscreen lifecycle. During
control, only measured thread end can disable the ordinary cap coupler.
"""

import os

import numpy as np
from pxr import PhysxSchema, UsdPhysics
from scipy.spatial.transform import Rotation
import torch

from env.scene_manager.objects.dynamic import DynamicObject
from scripts.g1d.unscrew_runtime.screw_profiles import profile


class ScrewObject(DynamicObject):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Layout-loaded source assets may arrive after the scene-wide contact
        # reporter was constructed. Author reporting on each target immediately
        # on load, before native views are created, including reused source USDs.
        for name in ("bottle", "cap"):
            PhysxSchema.PhysxContactReportAPI.Apply(
                self.stage.GetPrimAtPath(self.usd_prim_path + "/" + name)
            ).CreateThresholdAttr(0.0)
        if os.environ.get("RSR_TABLETOP_PHYSICS") == "cpu":
            # Author before the first physics parse/view creation. Adding an
            # articulation API after initialization invalidates tensor views.
            for prim in self.stage.Traverse():
                if not str(prim.GetPath()).startswith(self.usd_prim_path + "/"):
                    continue
                if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
                    PhysxSchema.PhysxArticulationAPI.Apply(prim).CreateSleepThresholdAttr(0.0)
                if prim.HasAPI(UsdPhysics.RigidBodyAPI):
                    PhysxSchema.PhysxRigidBodyAPI.Apply(prim).CreateSleepThresholdAttr(0.0)
        self.profile_name = self.physics_config.get(
            "mechanism_profile",
            self.stage.GetPrimAtPath(self.usd_prim_path).GetCustomDataByKey("benchmark_screw_profile")
            or "nongfu_original_pitch_v1",
        )
        self.geometry = profile(self.profile_name)
        self.body_view = None
        self.art_view = None
        self.release_events = []
        self.angle = 0.0
        self.previous_angle = None
        self.last_mechanism_step = None

    def initialize(self):
        super().initialize()
        import omni.physics.tensors as tensors

        self.sim_view = tensors.create_simulation_view("torch")
        self.sim_view.set_subspace_roots("/")
        self.body_view = self.sim_view.create_rigid_body_view(self.usd_prim_path + "/*")
        self.articulation_path = (
            self.usd_prim_path + "/bottle"
            if self.stage.GetPrimAtPath(self.usd_prim_path + "/bottle").HasAPI(UsdPhysics.ArticulationRootAPI)
            else self.usd_prim_path
        )
        self.art_view = self.sim_view.create_articulation_view(self.articulation_path)
        if self.body_view.count != 4 or self.art_view.count != 1:
            raise RuntimeError("Incomplete native screw views")
        self.names = [p.split("/")[-1] for p in self.body_view.prim_paths]
        if set(self.names) != {"bottle", "slider", "rotor", "cap"}:
            raise RuntimeError("Unexpected screw body names")
        # Co-located helper/cap origins make nearest-position inference ambiguous.
        # PhysX link zero is the articulation root; the cap must be independent.
        native_links = [name.split("/")[-1] for name in self.art_view.shared_metatype.link_names]
        if set(native_links) != {"bottle", "slider", "rotor"}:
            raise RuntimeError(f"Unexpected screw articulation topology: {native_links}")
        self.native_root_name = native_links[0]
        self.cap_view = self.sim_view.create_rigid_body_view(self.usd_prim_path + "/cap")
        self.coupler = UsdPhysics.FixedJoint.Get(self.stage, self.usd_prim_path + "/joints/cap_coupler")

    def reset_at(self, position, orientation):
        if self.body_view is None:
            raise RuntimeError("Native screw not initialized")
        rotation = Rotation.from_quat(np.asarray(orientation)[[1, 2, 3, 0]])
        position = np.asarray(position, float) + np.asarray(self.env_origin)
        heights = {name: self.geometry["body_z" if name == "bottle" else "cap_z"] for name in self.names}
        poses = np.array(
            [[*(position + rotation.apply([0, 0, heights[name]])), *rotation.as_quat()] for name in self.names],
            np.float32,
        )
        current = self.body_view.get_transforms()
        device = current.device
        self.coupler.GetJointEnabledAttr().Set(True)
        self.art_view.set_dof_positions(
            torch.zeros_like(self.art_view.get_dof_positions()), torch.zeros(1, device=device, dtype=torch.int32)
        )
        self.art_view.set_dof_velocities(
            torch.zeros_like(self.art_view.get_dof_velocities()), torch.zeros(1, device=device, dtype=torch.int32)
        )
        root_pose = poses[self.names.index(self.native_root_name)][None, :]
        self.art_view.set_root_transforms(
            torch.as_tensor(root_pose, device=device), torch.zeros(1, device=device, dtype=torch.int32)
        )
        self.art_view.set_root_velocities(
            torch.zeros((1, 6), device=device), torch.zeros(1, device=device, dtype=torch.int32)
        )
        self.cap_view.set_transforms(
            torch.as_tensor(poses[self.names.index("cap")][None, :], device=device),
            torch.zeros(1, device=device, dtype=torch.int32),
        )
        self.cap_view.set_velocities(
            torch.zeros((1, 6), device=device), torch.zeros(1, device=device, dtype=torch.int32)
        )
        self.release_events = []
        self.angle = 0.0
        self.previous_angle = None
        self.last_mechanism_step = None

    def get_all_joints_info(self):
        """Expose the registered articulation's actual native joint state."""
        names = list(self.art_view.shared_metatype.dof_names)
        positions = self.art_view.get_dof_positions().detach().cpu().numpy().reshape(-1)
        limits = self.art_view.get_dof_limits().detach().cpu().numpy().reshape(-1, 2)
        return {
            name: dict(index=i, position=float(positions[i]), lower=float(limits[i, 0]), upper=float(limits[i, 1]))
            for i, name in enumerate(names)
        }

    def _get_object_transform(self, device=None):
        """Registered articulation pose from the actual native bottle body."""
        if self.body_view is None:
            pos, quat = self.get_local_pose()
            device = device or "cpu"
            return (
                torch.as_tensor(pos, dtype=torch.float32, device=device),
                torch.as_tensor(quat, dtype=torch.float32, device=device),
                device,
            )
        raw = self.body_view.get_transforms()[self.names.index("bottle")]
        device = device or raw.device
        value = raw.detach().cpu().numpy()
        rot = Rotation.from_quat(value[3:])
        point = value[:3] - np.asarray(self.env_origin) - rot.apply([0, 0, self.geometry["body_z"]])
        return (
            torch.as_tensor(point, dtype=torch.float32, device=device),
            torch.as_tensor(value[[6, 3, 4, 5]], dtype=torch.float32, device=device),
            device,
        )

    def apply_saved_pose(self):
        self.reset_at(self.default_pos, self.default_ori)

    def relocate_offscreen(self):
        self.reset_at([10, 10, 10], self.default_ori)

    def update_mechanism(self, step):
        if step == self.last_mechanism_step:
            return
        self.last_mechanism_step = step
        p = self.body_view.get_transforms().detach().cpu().numpy()
        b = p[self.names.index("bottle")]
        r = p[self.names.index("rotor")]
        brot = Rotation.from_quat(b[3:])
        relative = brot.inv() * Rotation.from_quat(r[3:])
        q = relative.as_quat()
        angle = float(2 * np.arctan2(q[2], q[3]))
        if self.previous_angle is not None:
            self.angle += (angle - self.previous_angle + np.pi) % (2 * np.pi) - np.pi
        self.previous_angle = angle
        rise = float(brot.inv().apply(r[:3] - b[:3])[2] - (self.geometry["cap_z"] - self.geometry["body_z"]))
        if (
            not self.release_events
            and self.angle + 1e-5 >= 2 * np.pi * self.geometry["release_turns"]
            and rise + 1e-6 >= self.geometry["release_lift"]
            and abs(rise - self.geometry["pitch"] * self.angle / (2 * np.pi)) < 0.0005
        ):
            self.coupler.GetJointEnabledAttr().Set(False)
            self.release_events.append(dict(step=int(step), angle_rad=self.angle, rise_m=rise))
