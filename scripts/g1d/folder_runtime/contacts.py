import numpy as np

from scripts.g1d import scripted_demo as demo

RIGHT_HAND_CONTACT_DIGITS = frozenset({"thumb", "index", "middle", "ring", "little"})


class ContactReports:
    def __init__(self, stage):
        from pxr import PhysxSchema, UsdPhysics

        self.pairs = {}
        self.seen = False
        self.error = None
        self.max_forbidden_impulse = 0.0
        self.phone_max_impulse = 0.0
        self.robot_paths = []
        for prim in stage.Traverse():
            if prim.HasAPI(UsdPhysics.RigidBodyAPI):
                PhysxSchema.PhysxContactReportAPI.Apply(prim).CreateThresholdAttr(0.0)
                if "/robot0/" in str(prim.GetPath()):
                    self.robot_paths.append(str(prim.GetPath()))
        self.view = None
        self.forbidden_link = None

    def configure(self, env, label="phone"):
        self.pairs = {}
        self.seen = False
        self.error = None
        self.max_forbidden_impulse = 0.0
        self.phone_max_impulse = 0.0
        self.forbidden_link = None
        import omni.physics.tensors as tensors

        lm = env.scene_manager.layout_manager
        obj = lm.get_scene_object(0, lm.get_instance_name(0, label))
        self.phone_path = obj.usd_prim_path
        self.hand_groups = None
        robots = [r for r in env.robot_manager.robot_list if r.type == "target"]
        if robots and robots[0].asset_name == "g1d_wuji_hand2_2":
            from scripts.g1d.native_hand import NativeHand

            self.hand_groups = {}
            for side in ["left", "right"]:
                robot = next(r for r in robots if r.arm_name.startswith(side))
                hand = NativeHand(env, robot, side)
                for path in self.robot_paths:
                    digit = hand.links.get(path.rsplit("/", 1)[-1])
                    if digit is not None:
                        self.hand_groups[path] = digit if side == "right" else "left_" + digit

        import omni.usd
        from pxr import PhysxSchema

        # Task props are spawned on reset after _setup_scene. Author the
        # report API on this freshly created actor before opening tensor views.
        stage = omni.usd.get_context().get_stage()
        PhysxSchema.PhysxContactReportAPI.Apply(stage.GetPrimAtPath(self.phone_path)).CreateThresholdAttr(0.0)
        self.sim_view = tensors.create_simulation_view("torch")
        self.sim_view.set_subspace_roots("/")
        self.view = self.sim_view.create_rigid_contact_view(
            self.robot_paths, [[self.phone_path] for _ in self.robot_paths], max_contact_data_count=4096
        )
        self.phone_view = self.sim_view.create_rigid_contact_view(self.phone_path, max_contact_data_count=64)
        torso = next(x for x in self.robot_paths if x.endswith("/torso_link"))
        self.torso_view = self.sim_view.create_rigid_contact_view(torso, self.robot_paths, max_contact_data_count=1024)
        self.torso_pairs = []
        self.forbidden_pairs = []
        self.self_view = self.sim_view.create_rigid_contact_view(
            self.robot_paths, [self.robot_paths for _ in self.robot_paths], max_contact_data_count=4096
        )
        if self.view.sensor_count != len(self.robot_paths) or self.phone_view.sensor_count != 1:
            raise RuntimeError("Incomplete contact sensor coverage")
        print("[RoboRSR] contact sensors", self.view.sensor_count, "phone path", self.phone_path, flush=True)
        self.sample()

    def sample(self):
        if self.view is None:
            return
        try:
            net = demo.as_np(self.view.get_net_contact_forces(dt=1.0)).reshape(-1, 3)
            pair = demo.as_np(self.view.get_contact_force_matrix(dt=1.0)).reshape(-1, 1, 3)[:, 0, :]
            phone = demo.as_np(self.phone_view.get_net_contact_forces(dt=1.0))
            self.seen = self.seen or bool(np.linalg.norm(phone) > 1e-07)
            if not (np.isfinite(net).all() and np.isfinite(pair).all() and np.isfinite(phone).all()):
                raise ValueError("Nonfinite contact sensor output")
            self.target_net_impulse = phone.reshape(-1, 3).sum(0).tolist()
            self.robot_target_impulse = pair.sum(0).tolist()
            self.pairs = {}
            for i, path in enumerate(self.view.sensor_paths):
                impulse = float(np.linalg.norm(pair[i]))
                intentional = "dex1" in path or "finger" in path
                hand_contact = intentional
                if self.hand_groups is not None:
                    intentional = self.hand_groups.get(path) in RIGHT_HAND_CONTACT_DIGITS
                    hand_contact = path in self.hand_groups
                if hand_contact and impulse > 1e-06:
                    self.pairs[path, self.phone_path] = impulse
                if "Wheel" not in path:
                    forbidden = net[i] - pair[i] if intentional else net[i]
                    value = float(np.linalg.norm(forbidden))
                    if value > self.max_forbidden_impulse:
                        self.max_forbidden_impulse = value
                        self.forbidden_link = path
            self.phone_max_impulse = max(self.phone_max_impulse, float(np.linalg.norm(phone)))
            tf = demo.as_np(self.torso_view.get_contact_force_matrix(dt=1.0)).reshape(-1, 3)
            self.torso_pairs = [
                {"body": name, "impulse": float(np.linalg.norm(force))}
                for name, force in zip(self.robot_paths, tf)
                if np.linalg.norm(force) > 1e-05
            ]
            if self.forbidden_link is not None:
                index = list(self.self_view.sensor_paths).index(self.forbidden_link)
                matrix = demo.as_np(self.self_view.get_contact_force_matrix(dt=1.0)).reshape(
                    len(self.robot_paths), len(self.robot_paths), 3
                )
                self.forbidden_pairs = [
                    {"body": name, "impulse": float(np.linalg.norm(force))}
                    for name, force in zip(self.robot_paths, matrix[index])
                    if np.linalg.norm(force) > 1e-05
                ]
        except Exception as exc:
            self.error = repr(exc)

    def phone_contacts(self):
        return list(self.pairs)
