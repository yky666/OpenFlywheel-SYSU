"""Physical checks of a particle-cloth Garment asset through GarmentObject, the loader tasks use (GPU, one case a run).

Cases (each in a fresh process; recorded nodes go to <output>/nodes.npz for rendering and replay comparison):
  drop   the cloth falls 5 cm onto a table, settles 2 s; then GarmentObject.reset() and the same drop again
  pinch  two kinematic friction pads (mu 1.0, 60 x 60 mm) close on the middle of one edge, no node pinning: the
         lower jaw supports it, the upper one closes in 0.25 s; they hold to 1 s, lift 0.15 m in 1.5 s, hold 1.5 s
Writes <output>/report.json. Exit 0 also when a check fails: read "passed" and the per-check values.

    OMNI_KIT_ACCEPT_EULA=YES PYTHONPATH=. python scripts/objects/check_cloth.py ASSET_DIR --case drop --output OUT
Run on physical GPU 0 without CUDA_VISIBLE_DEVICES: on 5090-2 the particle-cloth tensor view fails on other devices
(illegal memory access, or no view) in Isaac Sim 5.1.
"""

import argparse
import json
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

PHYSICS_HZ, FRAME_HZ = 240, 60
PAD = (0.06, 0.06, 0.012)  # friction pad box (m)
PAD_MU = 1.0
TABLE_MU = 0.5


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("asset", type=Path)
    p.add_argument("--case", choices=["drop", "pinch"], required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    from isaacsim import SimulationApp

    app = SimulationApp({"headless": True})
    report = {"case": a.case, "asset": str(a.asset.resolve()), "passed": False, "material_calibrated": False}
    try:
        run(a, report)
    except Exception:
        report["error"] = traceback.format_exc()
        traceback.print_exc()
    finally:
        (a.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print("REPORT", json.dumps({k: v for k, v in report.items() if not isinstance(v, list | dict)}), flush=True)
        app.close()


def run(a, report):
    from isaacsim.core.api import World
    from isaacsim.core.api.materials import PhysicsMaterial
    from isaacsim.core.api.objects import DynamicCuboid, FixedCuboid
    import numpy as np
    from omegaconf import OmegaConf
    from pxr import UsdPhysics
    import torch

    from env.scene_manager.objects.garment import GarmentObject

    meta = json.loads((a.asset / "metadata.json").read_text())
    runtime = json.loads((a.asset / "runtime_config.json").read_text())
    mesh = np.load(a.asset / "mesh.npz")
    faces = mesh["faces"]
    edges = np.unique(np.sort(np.r_[faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=1), axis=0)
    rest = np.linalg.norm(mesh["points"][edges[:, 0]] - mesh["points"][edges[:, 1]], axis=1)
    length, width = meta["physics"]["size"][:2]

    world = World(physics_dt=1 / PHYSICS_HZ, rendering_dt=1 / FRAME_HZ, backend="torch", device="cuda:0")
    context = world.get_physics_context()
    context.enable_gpu_dynamics(True)
    context.set_broadphase_type("GPU")
    table_mat = PhysicsMaterial("/World/Materials/table", static_friction=TABLE_MU, dynamic_friction=TABLE_MU)
    FixedCuboid(
        "/World/Table", position=np.array([0, 0, -0.025]), scale=np.array([1.3, 1.0, 0.05]), physics_material=table_mat
    )
    z0 = 0.05 if a.case == "drop" else length + 0.10  # pinch: the hanging cloth clears the table
    cloth = GarmentObject(
        "/World/env_0/Object/Garment/cloth_00000",
        str((a.asset / "object.usd").resolve()),
        OmegaConf.create(runtime),
        torch.zeros(3, device="cuda:0"),
        [0.0, 0.0, z0],
        [1.0, 0.0, 0.0, 0.0],
        [1.0, 1.0, 1.0],
    )
    cloth.particle_system.set_simulation_owner(context.prim_path)
    pads = []
    if a.case == "pinch":
        pad_mat = PhysicsMaterial("/World/Materials/pad", static_friction=PAD_MU, dynamic_friction=PAD_MU)
        for name in ("PadLower", "PadUpper"):
            pad = DynamicCuboid(
                f"/World/{name}",
                name=name,
                position=np.array([0, 0, 1.0]),
                scale=np.array(PAD),
                mass=0.2,
                physics_material=pad_mat,
            )
            UsdPhysics.RigidBodyAPI(pad.prim).CreateKinematicEnabledAttr(True)
            pads.append(world.scene.add(pad))  # in the scene: reset() gives it a physics view, else poses stay USD-only
    world.reset()
    cloth.initialize()

    def nodes():
        return cloth._cloth_prim_view.get_world_positions().detach().cpu().numpy().reshape(-1, 3)

    initial = nodes().copy()
    masses = cloth._cloth_prim_view.get_particle_masses().detach().cpu().numpy()
    report.update(
        nodes=len(initial),
        mass_expected_kg=meta["physics"]["mass"],
        mass_readback_kg=float(masses.sum()),
        # float32 per-particle masses: ~1e-5 relative after summing a few thousand of them
        mass_matches=bool(abs(masses.sum() / meta["physics"]["mass"] - 1) < 1e-4),
        physics_hz=PHYSICS_HZ,
        frame_hz=FRAME_HZ,
        runtime_config=runtime,
        mesh_sha256=meta["deformable"]["mesh_sha256"],
    )
    sub = PHYSICS_HZ // FRAME_HZ
    trajectory, pad_track = [], []
    finite, max_strain = True, 0.0

    def frame(pad_z=None):
        nonlocal finite, max_strain
        for _ in range(sub):
            if pad_z is not None:
                for pad, z in zip(pads, pad_z):
                    pad.set_world_pose(position=np.array([pad_x, 0.0, z]))
            world.step(render=False)
        x = nodes()
        finite = finite and bool(np.isfinite(x).all())
        max_strain = max(
            max_strain, float(np.max(np.abs(np.linalg.norm(x[edges[:, 0]] - x[edges[:, 1]], axis=1) / rest - 1)))
        )
        trajectory.append(x.astype(np.float32))
        pad_track.append(list(pad_z) if pad_z is not None else [])
        return x

    start = time.perf_counter()
    if a.case == "drop":
        for _ in range(2 * FRAME_HZ):
            x = frame()
        settled = x.copy()
        first = np.asarray(trajectory)
        cloth.reset()
        world.step(render=False)  # let the restored positions reach the readback buffers
        reset_error = float(np.linalg.norm(nodes() - initial, axis=1).max())
        trajectory.clear()
        for _ in range(2 * FRAME_HZ):
            frame()
        second = np.asarray(trajectory)
        rerun = np.linalg.norm(second - first, axis=-1)
        extent = np.ptp(settled[:, :2], axis=0)
        report.update(
            min_z_m=float(min(first[..., 2].min(), second[..., 2].min())),
            settled_mean_z_m=float(settled[:, 2].mean()),
            settled_z_span_m=float(np.ptp(settled[:, 2])),
            settled_extent_ratio=[float(extent[0] / length), float(extent[1] / width)],
            reset_node_max_error_m=reset_error,
            redrop_max_node_error_m=float(rerun.max()),
            redrop_final_max_node_error_m=float(rerun[-1].max()),
        )
        trajectory[:] = list(first) + list(second)
        checks = {
            "mass": report["mass_matches"],
            "finite": finite,
            "no_table_penetration": report["min_z_m"] > -0.001,
            "lies_flat": report["settled_z_span_m"] < 0.005 and min(report["settled_extent_ratio"]) > 0.97,
            "edge_strain_below_10pct": max_strain < 0.10,
            "reset_restores_nodes": reset_error < 0.001,  # the platform's 1 mm replay threshold
        }
    else:
        # pads pinch a 60 x 60 mm patch at the middle of the -X edge, like a gripper; the rest hangs below.
        # The lower jaw supports the cloth 0.3 mm (its rest offset) below it; the upper jaw comes down from 12 mm
        # in 0.25 s to a 0.3 mm face gap, below the cloth's 2 x 0.3 mm rest offsets: a small normal load.
        pad_x = -length / 2 + PAD[0] / 2 - 0.005
        lower_top = z0 - 0.0003
        lower = lower_top - PAD[2] / 2
        upper_open, upper = lower_top + 0.012 + PAD[2] / 2, lower_top + 0.0003 + PAD[2] / 2
        held = np.flatnonzero(
            (np.abs(initial[:, 0] - pad_x) < PAD[0] / 2 - 0.002) & (np.abs(initial[:, 1]) < PAD[1] / 2 - 0.002)
        )
        close_frames = FRAME_HZ // 4
        for i in range(FRAME_HZ):
            frame((lower, upper_open + (upper - upper_open) * min(1.0, (i + 1) / close_frames)))
            if len(trajectory) in (1, 5, 15, 30, 60):
                report.setdefault("closing_track", []).append(
                    {"frame": len(trajectory), "held_mean_z_m": float(trajectory[-1][held, 2].mean())}
                )
        before = trajectory[-1][held].mean(0)
        lift_frames = int(1.5 * FRAME_HZ)
        for i in range(lift_frames):
            dz = 0.15 * (i + 1) / lift_frames
            frame((lower + dz, upper + dz))
        for _ in range(int(1.5 * FRAME_HZ)):
            x = frame((lower + 0.15, upper + 0.15))
        after = x[held].mean(0)
        traj = np.asarray(trajectory)
        inside = []
        for k, track in enumerate(pad_track):
            for z in track:
                d = np.array(PAD) / 2 - np.abs(traj[k] - np.array([pad_x, 0.0, z]))
                hit = (d > 0).all(axis=1)
                inside.append(float(d[hit].min(axis=1).max()) if hit.any() else 0.0)
        hanging = x[:, 2].min()
        report.update(
            held_nodes=len(held),
            held_rise_m=float(after[2] - before[2]),
            pad_rise_m=0.15,
            slip_m=float(0.15 - (after[2] - before[2])),
            max_pad_penetration_m=max(inside),
            final_lowest_node_above_table_m=float(hanging),
            hanging_drop_m=float(after[2] - hanging),
            min_z_m=float(traj[..., 2].min()),
        )
        checks = {
            "mass": report["mass_matches"],
            "finite": finite,
            "held_by_friction": report["slip_m"] < 0.01,
            "pad_penetration_below_1mm": report["max_pad_penetration_m"] < 0.001,
            "edge_strain_below_30pct": max_strain < 0.30,
            "no_table_penetration": report["min_z_m"] > -0.001,
        }
    report.update(
        max_edge_strain=max_strain,
        finite=finite,
        checks=checks,
        passed=all(checks.values()),
        wall_s=time.perf_counter() - start,
        frames=len(trajectory),
    )
    np.savez_compressed(
        a.output / "nodes.npz",
        trajectory=np.asarray(trajectory),
        faces=faces,
        pads=np.asarray(pad_track, dtype=np.float32),
        pad_x=np.float32(pad_x if a.case == "pinch" else 0.0),
        pad_size=np.asarray(PAD, dtype=np.float32),
    )


if __name__ == "__main__":
    main()
