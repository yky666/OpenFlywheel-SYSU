"""Recover an isolated static Room from our flattened platform preview GLB.

Preview geometry is retained exactly; lighting comes from the original scene.
Collision hulls are rebuilt conservatively and require new native validation.
Never installs into the shared asset library or certifies a real-world twin.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct

import numpy as np


def read_glb(path):
    raw = Path(path).read_bytes()
    magic, version, length = struct.unpack_from("<III", raw)
    if magic != 0x46546C67 or version != 2 or length != len(raw):
        raise ValueError("Invalid GLB header")
    chunks, offset = {}, 12
    while offset < len(raw):
        size, kind = struct.unpack_from("<II", raw, offset)
        chunks[kind] = raw[offset + 8 : offset + 8 + size]
        offset += 8 + size
    document = json.loads(chunks[0x4E4F534A])
    if document["asset"].get("generator") != "RoboDojo scripts/scenes/export_glb.py":
        raise ValueError("Unrecognized coordinate/export contract")
    if document.get("images"):
        raise ValueError("Textured previews need explicit texture recovery")
    return document, chunks[0x004E4942]


def attribute(document, blob, index, width):
    acc = document["accessors"][index]
    view = document["bufferViews"][acc["bufferView"]]
    if acc["componentType"] != 5126 or view.get("byteStride") or view.get("buffer", 0) != 0:
        raise ValueError("Only the known tightly packed float32 export is supported")
    offset = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    return np.frombuffer(blob, dtype="<f4", count=acc["count"] * width, offset=offset).reshape(-1, width).copy()


def z_up(points):
    return np.c_[points[:, 0], -points[:, 2], points[:, 1]]


def build(source, output, lights, parameters):
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade, Vt

    output = Path(output)
    if output.exists():
        raise FileExistsError("Use a new isolated output directory")
    document, blob = read_glb(source)
    output.mkdir(parents=True)
    stage = Usd.Stage.CreateNew(str(output / "real_scene4_preview_recovered.usd"))
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/Scene").GetPrim())
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdPhysics.SetStageKilogramsPerUnit(stage, 1.0)
    materials = []
    for i, item in enumerate(document["materials"]):
        material = UsdShade.Material.Define(stage, f"/Scene/Looks/m{i}")
        shader = UsdShade.Shader.Define(stage, f"/Scene/Looks/m{i}/Shader")
        shader.CreateIdAttr("UsdPreviewSurface")
        pbr = item.get("pbrMetallicRoughness", {})
        color = pbr.get("baseColorFactor", [1, 1, 1, 1])
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color[:3]))
        for key, value in [
            ("roughness", pbr.get("roughnessFactor", 1.0)),
            ("metallic", pbr.get("metallicFactor", 0.0)),
            ("opacity", color[3]),
        ]:
            shader.CreateInput(key, Sdf.ValueTypeNames.Float).Set(float(value))
        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        materials.append(material)
    records = []
    table_bounds = None
    for node in document["nodes"]:
        if any(key in node for key in ["matrix", "translation", "rotation", "scale"]):
            raise ValueError("Expected flattened preview nodes")
        name = node["name"]
        if not name.startswith("/World/") or ".." in name:
            raise ValueError("Unexpected preview mesh path")
        primitive = document["meshes"][node["mesh"]]["primitives"]
        if len(primitive) != 1 or primitive[0].get("mode", 4) != 4 or "indices" in primitive[0]:
            raise ValueError("Expected unindexed triangles")
        primitive = primitive[0]
        points = z_up(attribute(document, blob, primitive["attributes"]["POSITION"], 3))
        if len(points) % 3 or not np.isfinite(points).all():
            raise ValueError("Invalid preview triangles")
        path = name.replace("/World/", "/Scene/", 1)
        mesh = UsdGeom.Mesh.Define(stage, path)
        mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points))
        mesh.CreateFaceVertexCountsAttr([3] * (len(points) // 3))
        mesh.CreateFaceVertexIndicesAttr(np.arange(len(points)).tolist())
        mesh.CreateSubdivisionSchemeAttr("none")
        material_index = primitive.get("material")
        if material_index is not None:
            UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(materials[material_index])
            mesh.CreateDoubleSidedAttr(document["materials"][material_index].get("doubleSided", False))
        if "NORMAL" in primitive["attributes"]:
            normals = z_up(attribute(document, blob, primitive["attributes"]["NORMAL"], 3))
            mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(normals))
            mesh.SetNormalsInterpolation("vertex")
        lo, hi = points.min(0), points.max(0)
        if name == "/World/Table/Top":
            table_bounds = [lo.tolist(), hi.tolist()]
        # Thin cloth/decor and detailed tubular meshes get a conservative static
        # box proxy; boxes from the preview retain their exact convex geometry.
        unique = np.unique(points, axis=0)
        if len(unique) <= 64:
            collider = mesh
            approximation = "convexHull"
        else:
            centre, size = (lo + hi) / 2, np.maximum(hi - lo, 0.0005)
            collider = UsdGeom.Cube.Define(stage, path + "_Collision")
            collider.CreateSizeAttr(1.0)
            xf = UsdGeom.Xformable(collider)
            xf.AddTranslateOp().Set(Gf.Vec3d(*centre.tolist()))
            xf.AddScaleOp().Set(Gf.Vec3d(*size.tolist()))
            collider.CreatePurposeAttr("guide")
            approximation = "boundingBox"
        UsdPhysics.CollisionAPI.Apply(collider.GetPrim()).CreateCollisionEnabledAttr(True)
        if approximation == "convexHull":
            UsdPhysics.MeshCollisionAPI.Apply(collider.GetPrim()).CreateApproximationAttr("convexHull")
        records.append(
            dict(
                path=name,
                vertices=len(points),
                unique_vertices=len(unique),
                collision=approximation,
                visual_sha256=hashlib.sha256(points.tobytes()).hexdigest(),
            )
        )
    params = json.loads(Path(parameters).read_text())
    if table_bounds is None or abs(table_bounds[1][2] - params["table"]["top_z"]) > 0.001:
        raise ValueError("Recovered table height disagrees with registered metre scale")
    if not all(any(f"/Screen/Panel{i}/Cloth" in x["path"] for x in records) for i in range(4)):
        raise ValueError("Missing registered four-panel screen")
    shutil.copy2(lights, output / "lights.usda")
    stage.DefinePrim("/Scene/Lights").GetReferences().AddReference("./lights.usda")
    stage.GetRootLayer().Save()
    report = dict(
        schema="roborsr.preview_room_recovery.v1",
        source_glb_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),
        lighting_sha256=hashlib.sha256(Path(lights).read_bytes()).hexdigest(),
        table_bounds_m=table_bounds,
        meshes=records,
        source_up="Y",
        simulation_up="Z",
        native_validated=False,
        measurement_status="platform geometry restored; real-world tape/overlay qualification unchanged",
        collision_status="conservative rebuilt static hulls/boxes; new native collision audit required",
    )
    (output / "recovery.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ["source", "output", "lights", "parameters"]:
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    result = build(args.source, args.output, args.lights, args.parameters)
    print(json.dumps({k: v for k, v in result.items() if k != "meshes"}, ensure_ascii=False))
