"""Raw native PhysX callbacks and replayable active-contact ledger. No state writes."""

import copy


def forbidden_impulse(batches, identity, baseline_active):
    """Measure new robot contacts except fingers-phone and pre-existing self/floor support."""
    import numpy as np

    robots = set(identity["robot_paths"])
    allowed = set()
    for pair, row in baseline_active.items():
        a, b = row["actor0"], row["actor1"]
        floor = any(word in (row["collider0"] + row["collider1"]).lower() for word in ("floor", "ground"))
        if (a in robots and b in robots) or (bool({a, b}.intersection(robots)) and floor):
            allowed.add(pair)
    maximum, offending = 0.0, None
    for batch in batches:
        for row in batch["contacts"]:
            if row["event"] == "lost":
                continue
            a, b = row["actor0"], row["actor1"]
            pair = tuple(sorted((row["collider0"], row["collider1"])))
            if not {a, b}.intersection(robots) or pair in allowed:
                continue
            intended = False
            for robot, other in ((a, b), (b, a)):
                finger = robot.split("/")[-1].startswith(("right_dex1_finger_link_1", "right_dex1_finger_link_2"))
                if "finger_prefixes" in identity:
                    finger = robot.split("/")[-1] in identity["finger_prefixes"]
                if "finger_groups" in identity:
                    finger = identity["finger_groups"].get(robot) in {"thumb", "index"}
                intended |= robot in robots and finger and other == identity["phone_path"]
            if intended:
                continue
            impulse = float(np.linalg.norm(np.asarray(row["impulses"], dtype=float).reshape(-1, 3), axis=1).sum())
            if impulse > maximum:
                maximum, offending = impulse, [a, b, row["collider0"], row["collider1"]]
    return maximum, offending


def replay_events(active, batches, previous_id=0):
    """Reconstruct contacts from raw found/persist/lost callbacks, including zero-impulse contacts."""
    import numpy as np

    active = copy.deepcopy(active)
    callback_id = previous_id
    for batch in batches:
        callback_id += 1
        if int(batch["callback_id"]) != callback_id:
            raise ValueError("Native callback sequence is missing or duplicated")
        for row in batch["contacts"]:
            if row["event"] not in ("found", "persists", "lost"):
                raise ValueError("Unknown native contact event")
            for field in ("actor0", "actor1", "collider0", "collider1"):
                if not isinstance(row[field], str) or not row[field].startswith("/"):
                    raise ValueError("Malformed native contact identity")
            values = np.asarray(row["impulses"], dtype=float).reshape(-1, 3)
            if not np.isfinite(values).all():
                raise ValueError("Nonfinite native contact impulse")
            for field in ("positions_world_m", "normals_world"):
                if field in row:
                    coordinates = np.asarray(row[field], dtype=float).reshape(-1, 3)
                    if len(coordinates) != len(values) or not np.isfinite(coordinates).all():
                        raise ValueError("Malformed native contact geometry")
            key = tuple(sorted((row["collider0"], row["collider1"])))
            if row["event"] == "lost":
                active.pop(key, None)
            else:
                active[key] = copy.deepcopy(row)
    return active, callback_id


def contact_metrics(active, phone_path, box_path, robot_paths, cradle_path, finger_groups=None, finger_prefixes=None):
    phone_box = False
    phone_robot = False
    box_robot = False
    phone_cradle = False
    right_fingers = set()
    for row in active.values():
        a, b = row["actor0"], row["actor1"]
        pair = {a, b}
        phone_box |= phone_path in pair and box_path in pair
        phone_robot |= phone_path in pair and bool(pair.intersection(robot_paths))
        box_robot |= box_path in pair and bool(pair.intersection(robot_paths))
        phone_cradle |= phone_path in pair and any(p.startswith(cradle_path) for p in pair)
        if phone_path in pair:
            for path in pair.intersection(robot_paths):
                for index in (1, 2):
                    leaf = path.split("/")[-1]
                    matched = (
                        leaf == finger_prefixes[index - 1]
                        if finger_prefixes
                        else leaf.startswith("right_dex1_finger_link_" + str(index))
                    )
                    if matched:
                        right_fingers.add(index)
    if finger_groups is not None:
        digits = {
            finger_groups.get(path)
            for row in active.values()
            if phone_path in (row["actor0"], row["actor1"])
            for path in (row["actor0"], row["actor1"])
            if path in robot_paths
        }
        held = {"thumb", "index"} <= digits
    else:
        held = right_fingers == {1, 2}
    return dict(
        phone_box_contact=bool(phone_box),
        phone_robot_contact=bool(phone_robot),
        box_robot_contact=bool(box_robot),
        phone_cradle_contact=bool(phone_cradle),
        held=held,
    )


class NativeContacts:
    def __init__(self, env, phone_path, box_path, cradle_path, allow_particle_actors=False):
        import carb
        from omni.physx import get_physx_simulation_interface
        from pxr import PhysxSchema, Usd, UsdPhysics

        if carb.settings.get_settings().get_as_bool("/physics/disableContactProcessing"):
            raise RuntimeError("Native contact processing disabled; strict release/contact audit unavailable")
        self.env = env
        self.phone_path, self.box_path, self.cradle_path = phone_path, box_path, cradle_path
        from isaacsim.core.utils.stage import get_current_stage

        self.stage = get_current_stage()
        self.robot_paths = []
        for prim in self.stage.Traverse():
            path = str(prim.GetPath())
            if prim.HasAPI(UsdPhysics.RigidBodyAPI) and ("/Robot" in path or "/robot" in path):
                if any(p.HasAPI(UsdPhysics.CollisionAPI) for p in Usd.PrimRange(prim, Usd.TraverseInstanceProxies())):
                    self.robot_paths.append(path)
        if not self.robot_paths:
            raise RuntimeError("No robot collision-body coverage for native contacts")
        for path in [phone_path, box_path, *self.robot_paths]:
            prim = self.stage.GetPrimAtPath(path)
            if not prim:
                raise RuntimeError("Contact actor is missing: " + path)
            if prim.HasAPI(UsdPhysics.RigidBodyAPI):
                PhysxSchema.PhysxContactReportAPI.Apply(prim).CreateThresholdAttr().Set(0)
            elif not allow_particle_actors or not any("ParticleCloth" in schema for schema in prim.GetAppliedSchemas()):
                raise RuntimeError("Contact actor is neither rigid nor the declared native particle cloth: " + path)
        self.pending, self.active = [], {}
        self.counter = self.applied_counter = 0
        self.error = None
        self.subscription = get_physx_simulation_interface().subscribe_contact_report_events(self._callback)

    def _callback(self, headers, data):
        try:
            from omni.physx.bindings._physx import ContactEventType
            from pxr import PhysicsSchemaTools

            rows = []
            watched = set(self.robot_paths) | {self.phone_path, self.box_path}
            events = {
                ContactEventType.CONTACT_FOUND: "found",
                ContactEventType.CONTACT_PERSIST: "persists",
                ContactEventType.CONTACT_LOST: "lost",
            }
            for h in headers:
                a, b = (str(PhysicsSchemaTools.intToSdfPath(x)) for x in (h.actor0, h.actor1))
                if a not in watched and b not in watched:
                    continue
                rows.append(
                    dict(
                        actor0=a,
                        actor1=b,
                        collider0=str(PhysicsSchemaTools.intToSdfPath(h.collider0)),
                        collider1=str(PhysicsSchemaTools.intToSdfPath(h.collider1)),
                        event=events[h.type],
                        impulses=[
                            list(map(float, data[i].impulse))
                            for i in range(h.contact_data_offset, h.contact_data_offset + h.num_contact_data)
                        ],
                        positions_world_m=[
                            list(map(float, data[i].position))
                            for i in range(h.contact_data_offset, h.contact_data_offset + h.num_contact_data)
                        ],
                        normals_world=[
                            list(map(float, data[i].normal))
                            for i in range(h.contact_data_offset, h.contact_data_offset + h.num_contact_data)
                        ],
                    )
                )
            self.counter += 1
            self.pending.append(
                dict(callback_id=self.counter, control_step=int(self.env.take_action_cnt[0]), contacts=rows)
            )
        except Exception as exc:
            self.error = repr(exc)

    def sample(self):
        batches, self.pending = self.pending, []
        self.active, self.applied_counter = replay_events(self.active, batches, self.applied_counter)
        return dict(batches=batches, callback_end_id=self.applied_counter, sensor_error=self.error)

    def close(self):
        self.subscription = None
