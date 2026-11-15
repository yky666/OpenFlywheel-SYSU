"""Private runtime adapter for the registered Nongfu bottle; shared source is read-only.

Keeps source meshes, textures, body/cap masses and original 2.7 mm pitch. Splits
its 0.1 g virtual nut across two virtual links so total mass stays unchanged.
An excluded native fixed joint frees the cap only at the measured thread end.
"""

import argparse
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(source, output):
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    before = sha(source / "object.usdz")
    original = Usd.Stage.Open(str(source / "object.usdz"))
    stage = Usd.Stage.Open(original.Flatten())
    template = Usd.Stage.Open(str(Path(__file__).with_name("thread_template.usda")))
    nut_mass = UsdPhysics.MassAPI(stage.GetPrimAtPath("/root/nut")).GetMassAttr().Get()
    source_twist = original.GetPrimAtPath("/root/joints/cap_twist")
    stage.RemovePrim("/root/joints")
    stage.RemovePrim("/root/nut")
    edit = Sdf.BatchNamespaceEdit()
    edit.Add("/root/body", "/root/bottle")
    if not stage.GetRootLayer().Apply(edit):
        raise RuntimeError("Cannot relocate original bottle")
    for name in ("slider", "rotor", "joints"):
        if not Sdf.CopySpec(template.GetRootLayer(), "/root/" + name, stage.GetRootLayer(), "/root/" + name):
            raise RuntimeError("Cannot create native thread topology")

    def translate(path, z):
        xf = UsdGeom.Xformable(stage.GetPrimAtPath(path))
        xf.ClearXformOpOrder()
        xf.AddTranslateOp().Set(Gf.Vec3d(0, 0, z))

    translate("/root/bottle", 0.11425)
    for name in ("cap", "slider", "rotor"):
        translate("/root/" + name, 0.22030)
    for name in ("visual", "collision"):
        translate("/root/cap/" + name, -0.10605)
    for name in ("slider", "rotor"):
        UsdPhysics.MassAPI(stage.GetPrimAtPath("/root/" + name)).GetMassAttr().Set(nut_mass / 2)
    lift = stage.GetPrimAtPath("/root/joints/thread_lift")
    lift.GetAttribute("physxMimicJoint:rotZ:gearing").Set(-0.0027 / 360)
    lift.GetAttribute("physics:upperLimit").Set(0.0054)
    twist = stage.GetPrimAtPath("/root/joints/thread_twist")
    twist.GetAttribute("physics:lowerLimit").Set(0.0)
    twist.GetAttribute("physics:upperLimit").Set(720.0)
    # User approved original benchmark thread friction on 2026-10-29.
    # Keep the registered source pitch, travel, geometry, masses and drive damping.
    for prop in list(twist.GetProperties()):
        if prop.GetName().startswith("physxJointAxis:") or prop.GetName() == "physxJoint:jointFriction":
            twist.RemoveProperty(prop.GetName())
    # Read the composed source values directly: layer-spec copying from a
    # temporary flattened layer can silently omit the authored drive properties.
    for attr in source_twist.GetAttributes():
        if attr.GetName().startswith(("drive:", "physxJoint:")) and attr.HasAuthoredValueOpinion():
            twist.CreateAttribute(attr.GetName(), attr.GetTypeName()).Set(attr.Get())
    assert (
        twist.GetAttribute("drive:angular:physics:damping").Get()
        == source_twist.GetAttribute("drive:angular:physics:damping").Get()
    )
    for name, value in {
        "staticFrictionEffort": 0.0002,
        "dynamicFrictionEffort": 0.00015,
        "viscousFrictionCoefficient": 0.000005,
    }.items():
        twist.CreateAttribute("physxJointAxis:angular:" + name, Sdf.ValueTypeNames.Float).Set(value)
    schemas = ["PhysicsDriveAPI:angular", "PhysxJointAPI", "PhysxJointAxisAPI:angular"]
    twist.SetMetadata("apiSchemas", Sdf.TokenListOp.CreateExplicit(schemas))
    UsdPhysics.FilteredPairsAPI.Apply(stage.GetPrimAtPath("/root/cap")).GetFilteredPairsRel().SetTargets(
        ["/root/bottle"]
    )
    stage.GetDefaultPrim().SetCustomDataByKey("benchmark_screw_profile", "nongfu_original_pitch_v1")
    stage.Export(str(output / "object.usd"))
    # Keep original MDL/texture asset references; Isaac resolves the source package read-only.
    meta = json.loads((source / "metadata.json").read_text())
    meta["physics"].update(backend="rsr_native_screw", mechanism_profile="nongfu_original_pitch_v1")
    meta["geometry"]["center"] = [0, 0, 0.11425]
    corners = [[x, y, z] for x in (-0.03235, 0.03235) for y in (-0.03235, 0.03235) for z in (0, 0.2285)]
    for key in ("aligned_bbox", "oriented_bbox"):
        meta["geometry"][key] = dict(vertices=corners, extents=[0.0647, 0.0647, 0.2285])
    meta["runtime_adapter"] = dict(
        source_id="Articulation/plastic_bottle/00000",
        source_sha256=before,
        source_pitch_m=0.0027,
        release_lift_m=0.0054,
        release_turns=2,
        origin="bottom_rebased",
        cap_geometry="unscaled original",
        total_mass_unchanged=True,
        thread_friction_profile="user_approved_original_benchmark_v1",
        thread_friction=dict(
            staticFrictionEffort=0.0002, dynamicFrictionEffort=0.00015, viscousFrictionCoefficient=0.000005
        ),
        adaptation="original joint travel with measured-end native cap release; robot validation pending",
    )
    (output / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    (output / "description.json").write_bytes((source / "description.json").read_bytes())
    assert sha(source / "object.usdz") == before
    return meta["runtime_adapter"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source.resolve(), args.output.resolve()), indent=2))


if __name__ == "__main__":
    main()
