"""Load the original upstream cups scene and exercise native physics only."""


def main():
    from pathlib import Path
    from isaacsim import SimulationApp

    app = SimulationApp(
        {
            "headless": True,
            "width": 640,
            "height": 480,
            "disable_viewport_updates": True,
        }
    )
    import omni.usd
    import json
    import numpy as np
    from pxr import UsdGeom, UsdPhysics
    import os

    R = Path(os.environ["R2W_EXAMPLE_ROOT"]).expanduser().resolve()
    omni.usd.get_context().open_stage(str(R / "assets/nesting-cups.usdz"))
    for _ in range(10):
        app.update()
    stage = omni.usd.get_context().get_stage()
    bodies = [p for p in stage.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)]
    colliders = [p for p in stage.Traverse() if p.HasAPI(UsdPhysics.CollisionAPI)]
    print("BODIES", [str(p.GetPath()) for p in bodies], flush=True)
    from isaacsim.core.api import SimulationContext

    sim = SimulationContext(
        physics_dt=1 / 120,
        rendering_dt=1 / 30,
        stage_units_in_meters=UsdGeom.GetStageMetersPerUnit(stage),
    )
    sim.initialize_physics()
    sim.play()
    initial = {
        str(p.GetPath()): list(
            UsdGeom.Xformable(p).ComputeLocalToWorldTransform(0).ExtractTranslation()
        )
        for p in bodies
    }
    for i in range(120):
        sim.step(render=False)
    final = {
        str(p.GetPath()): list(
            UsdGeom.Xformable(p).ComputeLocalToWorldTransform(0).ExtractTranslation()
        )
        for p in bodies
    }
    result = dict(
        source_asset="examples/assets/nesting-cups.usdz",
        physics_steps=120,
        physics_dt=1 / 120,
        rigid_bodies=len(bodies),
        collision_prims=len(colliders),
        initial=initial,
        final=final,
        finite=all(np.isfinite(v).all() for v in final.values()),
        task_completed=False,
        scope="native scene load and physics-step smoke only; no controller or nesting-task success claimed",
    )
    (R / "native_smoke.json").write_text(json.dumps(result, indent=2))
    print("NATIVE_RESULT", json.dumps(result), flush=True)
    sim.stop()
    app.close()


if __name__ == "__main__":
    main()
