"""Native contact readers reused from the benchmark."""

import numpy as np

from scripts.g1d import scripted_demo as demo


def callback_measurements(batches, active, robot_paths, target_paths, finger_links):
    """Reduce actual CPU PhysX callbacks with the original impulse thresholds."""
    robots, targets = set(robot_paths), set(target_paths)
    pairs, seen, forbidden, culprit, target_max = {}, False, 0.0, None, 0.0
    for batch in batches:
        for row in batch["contacts"]:
            if row["event"] == "lost":
                continue
            values = np.asarray(row["impulses"], float).reshape(-1, 3)
            if not np.isfinite(values).all():
                raise ValueError("Nonfinite native screw contact impulse")
            impulse = float(np.linalg.norm(values, axis=1).sum())
            actors = [row["actor0"], row["actor1"]]
            if targets.intersection(actors):
                seen |= impulse > 1e-7
                target_max = max(target_max, impulse)
            for robot, other in [actors, actors[::-1]]:
                intended = robot.rsplit("/", 1)[-1] in finger_links and other in targets
                if robot in robots and "Wheel" not in robot and not intended and impulse > forbidden:
                    forbidden, culprit = impulse, robot
    for row in active.values():
        values = np.asarray(row["impulses"], float).reshape(-1, 3)
        if not np.isfinite(values).all():
            raise ValueError("Nonfinite active screw contact impulse")
        impulse = float(np.linalg.norm(values, axis=1).sum())
        actors = [row["actor0"], row["actor1"]]
        for robot, other in [actors, actors[::-1]]:
            if robot in robots and other in targets and robot.rsplit("/", 1)[-1] in finger_links and impulse > 1e-6:
                pairs[(robot, other)] = pairs.get((robot, other), 0.0) + impulse
    return pairs, seen, forbidden, culprit, target_max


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
        self.phone_path = obj.prim_path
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
            self.seen = self.seen or bool(np.linalg.norm(phone) > 1e-7)
            if not (np.isfinite(net).all() and np.isfinite(pair).all() and np.isfinite(phone).all()):
                raise ValueError("Nonfinite contact sensor output")
            self.target_net_impulse = phone.reshape(-1, 3).sum(0).tolist()
            self.robot_target_impulse = pair.sum(0).tolist()
            self.pairs = {}
            for i, path in enumerate(self.view.sensor_paths):
                impulse = float(np.linalg.norm(pair[i]))
                intentional = "dex1" in path or "finger" in path
                if intentional and impulse > 1e-6:
                    self.pairs[(path, self.phone_path)] = impulse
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
                if np.linalg.norm(force) > 1e-5
            ]
            if self.forbidden_link is not None:
                index = list(self.self_view.sensor_paths).index(self.forbidden_link)
                matrix = demo.as_np(self.self_view.get_contact_force_matrix(dt=1.0)).reshape(
                    len(self.robot_paths), len(self.robot_paths), 3
                )
                self.forbidden_pairs = [
                    {"body": name, "impulse": float(np.linalg.norm(force))}
                    for name, force in zip(self.robot_paths, matrix[index])
                    if np.linalg.norm(force) > 1e-5
                ]
        except Exception as exc:
            self.error = repr(exc)

    def phone_contacts(self):
        return list(self.pairs)


class KeyContacts(ContactReports):
    def enable_native(self, env):
        from scripts.datagen.original_phone_contacts import NativeContacts

        previous = getattr(self, "native_contacts", None)
        if previous is not None:
            previous.close()
        self.native_contacts = NativeContacts(env, *self.target_paths, "/no_cradle")
        self.native_callbacks = None

    def close_native(self):
        previous = getattr(self, "native_contacts", None)
        if previous is not None:
            previous.close()
            self.native_contacts = None

    def configure(self, env, obj):
        self.configure_paths([obj.usd_prim_path + "/" + name for name in obj._articulation_view.body_names])

    def configure_paths(self, paths, *, finger_links=None):
        import omni.physics.tensors as tensors

        self.pairs = {}
        self.seen = False
        self.error = None
        self.max_forbidden_impulse = 0.0
        self.target_max_impulse = 0.0
        self.forbidden_link = None
        self.intentional_finger_links = None if finger_links is None else set(finger_links)
        self.target_paths = list(paths)
        self.sim_view = tensors.create_simulation_view("torch")
        self.sim_view.set_subspace_roots("/")
        self.view = self.sim_view.create_rigid_contact_view(
            self.robot_paths, [self.target_paths for _ in self.robot_paths], max_contact_data_count=4096
        )
        self.target_view = self.sim_view.create_rigid_contact_view(self.target_paths, max_contact_data_count=1024)
        if self.view.sensor_count != len(self.robot_paths) or self.target_view.sensor_count != len(paths):
            raise RuntimeError("Incomplete target contact coverage")
        print("[RoboRSR] key contacts", self.view.sensor_count, "target", self.target_view.sensor_count, flush=True)
        self.sample()

    def sample(self):
        if self.view is None:
            return
        try:
            net = demo.as_np(self.view.get_net_contact_forces(dt=1.0)).reshape(-1, 3)
            pair = demo.as_np(self.view.get_contact_force_matrix(dt=1.0)).reshape(
                len(self.robot_paths), len(self.target_paths), 3
            )
            target = demo.as_np(self.target_view.get_net_contact_forces(dt=1.0)).reshape(len(self.target_paths), 3)
            self.seen = self.seen or bool(np.linalg.norm(target) > 1e-7)
            if not all(np.isfinite(v).all() for v in (net, pair, target)):
                raise ValueError("Nonfinite contact tensor")
            self.pairs = {}
            for i, path in enumerate(self.view.sensor_paths):
                intended = (
                    path.rsplit("/", 1)[-1] in self.intentional_finger_links
                    if self.intentional_finger_links is not None
                    else "dex1" in path or "finger" in path
                )
                if intended:
                    for j, target_path in enumerate(self.target_view.sensor_paths):
                        impulse = float(np.linalg.norm(pair[i, j]))
                        if impulse > 1e-6:
                            self.pairs[(path, target_path)] = impulse
                if "Wheel" not in path:
                    impulse = float(np.linalg.norm(net[i] - pair[i].sum(0) if intended else net[i]))
                    if impulse > self.max_forbidden_impulse:
                        self.max_forbidden_impulse = impulse
                        self.forbidden_link = path
            self.target_max_impulse = max(self.target_max_impulse, float(np.linalg.norm(target, axis=1).max()))
            native = getattr(self, "native_contacts", None)
            if native is not None:
                self.native_callbacks = native.sample()
                if self.native_callbacks["sensor_error"]:
                    raise RuntimeError(self.native_callbacks["sensor_error"])
                pairs, seen, forbidden, culprit, target_max = callback_measurements(
                    self.native_callbacks["batches"],
                    native.active,
                    self.robot_paths,
                    self.target_paths,
                    self.intentional_finger_links,
                )
                for pair, impulse in pairs.items():
                    self.pairs[pair] = max(self.pairs.get(pair, 0.0), impulse)
                self.seen |= seen
                if forbidden > self.max_forbidden_impulse:
                    self.max_forbidden_impulse, self.forbidden_link = forbidden, culprit
                self.target_max_impulse = max(self.target_max_impulse, target_max)
        except Exception as exc:
            self.error = repr(exc)
