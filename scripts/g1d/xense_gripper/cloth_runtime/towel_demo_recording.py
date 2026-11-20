"""Record executed expert actions with the platform's native XPolicyLab contract."""

import json
from pathlib import Path

import numpy as np

from scripts.datagen.collect import state_keys, write_trajectory
from XPolicyLab.utils.process_data import encode_image_bit


class DemoRecorder:
    def __init__(self, env, dest, obs):
        self.env = env
        self.dest = Path(dest)
        self.obs = obs
        self.keys = state_keys(env)
        self.states = {k: [] for k in self.keys}
        self.actions = {k: [] for k in self.keys}
        self.images = {c: [] for c in obs["vision"]}
        self.instruction = str(obs["instruction"])
        self.aux = {}
        self.full_states = []
        self.full_joint_names = []

    def before(self, action):
        for k in self.keys:
            self.states[k].append(np.asarray(self.obs["state"][k], dtype=np.float32).reshape(-1).copy())
            self.actions[k].append(np.asarray(action[k], dtype=np.float32).reshape(-1).copy())
        for camera in self.images:
            self.images[camera].append(
                encode_image_bit(np.asarray(self.obs["vision"][camera]["color"], dtype=np.uint8))
            )
        for k in ["waist_joint_state", "lift_joint_state"]:
            if k in action:
                self.aux.setdefault(k, []).append(np.asarray(action[k], dtype=np.float32).copy())
        if hasattr(self.env, "grasp"):
            key = self.env.grasp.hands[0]["key"]
            self.full_joint_names = list(key.joint_names)
            self.full_states.append(key.data.joint_pos[0].detach().cpu().numpy().copy())

    def after(self, obs):
        self.obs = obs

    def finish(self, summary):
        count = int(summary.get("frames", len(self.states[self.keys[0]])))
        if not count:
            return
        for groups in [self.states, self.actions, self.images, self.aux]:
            for k in groups:
                assert len(groups[k]) >= count
                groups[k] = groups[k][:count]
        self.full_states = self.full_states[:count]
        assert all(
            len(rows) == count for rows in [*self.states.values(), *self.actions.values(), *self.images.values()]
        )
        assert all(np.isfinite(np.asarray(rows)).all() for rows in [*self.states.values(), *self.actions.values()])
        profile = json.loads((self.dest / "scene_profile.json").read_text())
        assert all(len(rows) == count for rows in self.aux.values())
        env_cfg = str(self.env.eval_cfg["config_name"])
        info = {
            "frequency": 30,
            "env_cfg": env_cfg,
            "physics_dt": float(self.env.dt),
            "scene": profile["scene"],
            "grasp_model": summary["grasp_model"],
            "auxiliary_action_keys": list(self.aux),
            "full_joint_names": self.full_joint_names,
        }
        if hasattr(self.env, "cloth_action_dtype"):
            info["executed_action_dtype"] = self.env.cloth_action_dtype
        for name in ["source_manifest.json", "complete_source_manifest.json"]:
            if (self.dest / name).is_file():
                info["source_manifest"] = name
                break
        privileged = {"aux_action_" + k: np.asarray(v) for k, v in self.aux.items()}
        if self.full_states:
            privileged["full_joint_states"] = np.asarray(self.full_states)
        write_trajectory(
            self.dest / "episode_000000.hdf5",
            self.instruction,
            info,
            self.states,
            self.actions,
            self.images,
            privileged,
        )
        quality = {
            "task": "g1d_fold_towel_twice",
            "env_cfg": env_cfg,
            "layout_seed": int(getattr(self.env, "eval_seed", profile.get("layout_seed", 100))),
            "layout_id": int(getattr(self.env, "current_env_seed_map", {0: 0})[0]),
            "physics_dt": float(self.env.dt),
            "fps": 30,
            "frames": count,
            "cameras": list(self.images),
            "state_keys": self.keys,
            "task_success": summary["task_success"],
            "accepted": False,
            "status": "pending_contact_and_replay_audit",
            "scene": profile["scene"],
            "grasp_model": summary["grasp_model"],
            "expert_candidate": summary.get("controller_version", "unversioned-candidate"),
            "expert": None,
            "formal_expert_version": None,
        }
        (self.dest / "episode_000000.json").write_text(json.dumps(quality, indent=2))
