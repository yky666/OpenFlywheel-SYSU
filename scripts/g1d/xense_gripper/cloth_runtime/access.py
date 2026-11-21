"""Measured particle-cloth access for the registered Aurora articulation."""

import os

import torch


def _quat_apply(q, v):
    w, xyz = q[..., :1], q[..., 1:]
    cross = 2 * torch.cross(xyz, v, dim=-1)
    return v + w * cross + torch.cross(xyz, cross, dim=-1)


def _quat_apply_inverse(q, v):
    return _quat_apply(torch.cat([q[..., :1], -q[..., 1:]], dim=-1), v)


class ClothAccess:
    def __init__(self, env):
        self.env, self.hands, self.views = env, [], {}
        manager = env.robot_manager
        for robot in manager.robot_list:
            if robot.type != "target":
                continue
            if robot.asset_name not in {"g1d", "g1d_aurora_lite_ws"}:
                raise ValueError("The cloth adapter requires the registered Aurora body")
            os.environ.setdefault("CLOTH_ROBOT_ASSET", robot.asset_name)
            key = manager.robot_key[manager.robot_list.index(robot)]
            side = robot.arm_name.split("_")[0]
            self.hands.append(
                dict(
                    key=key,
                    base=key.body_names.index(robot.ee_link_name),
                    tips=[
                        key.body_names.index(name)
                        for name in (
                            [f"{side}_dex1_finger_link_{index}_tip" for index in (1, 2)]
                            if robot.asset_name == "g1d"
                            else [f"{side}_aurora_{pad}_gel_link" for pad in ("positive", "negative")]
                        )
                    ],
                    fingers=list(robot.gripper_joint_indices),
                    scale=(*robot.gripper_scale, robot.gripper_move["sign"]),
                )
            )
        if len(self.hands) != 2:
            raise ValueError("Two registered Aurora arms are required")

    def reset(self):
        self.views.clear()

    def view(self, env_idx):
        from isaacsim.core.simulation_manager import SimulationManager

        manager = self.env.scene_manager.layout_manager
        garment = manager.get_scene_object(env_idx, manager.get_instance_name(env_idx, "towel"))
        path = garment.mesh_prim_path
        if path not in self.views:
            view = SimulationManager.get_physics_sim_view().create_particle_cloth_view(path)
            if view is None or getattr(view, "_backend", None) is None or view.count != 1:
                raise RuntimeError("The registered towel has no native particle-cloth tensor view")
            self.views[path] = view
        return self.views[path], garment

    def nodes(self, env_idx):
        return self.view(env_idx)[0].get_positions().reshape(-1, 3)

    def _openness(self, hand):
        position = hand["key"].data.joint_pos[:, hand["fingers"]].mean(dim=-1)
        low, high, sign = hand["scale"]
        return (position - low) / (high - low) if sign == 1 else (high - position) / (high - low)

    def update(self):
        # The native contact-qualified attachment controller installs this hook.
        pass

    def held_nodes(self, env_idx):
        return [[], []]
