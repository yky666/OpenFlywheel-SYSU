"""Build the photographed 252x257x275 mm three-slot rack without launching Kit."""

import argparse
import itertools
import json
from pathlib import Path
import uuid

import numpy as np
from PIL import Image
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade, Vt
from shapely.geometry import Polygon, box
import trimesh

try:
    from .file_rack_geometry import (
        DEPTH,
        FLOOR,
        FRONT_HEIGHT,
        HEIGHT,
        PANEL_CENTRES,
        WALL,
        WIDTH,
        side_height,
        slot_bounds,
    )
    from .make_pitcher import add_material
except ImportError:
    from file_rack_geometry import (
        DEPTH,
        FLOOR,
        FRONT_HEIGHT,
        HEIGHT,
        PANEL_CENTRES,
        WALL,
        WIDTH,
        side_height,
        slot_bounds,
    )
    from make_pitcher import add_material


def prism(polygon, thickness):
    mesh = trimesh.creation.extrude_polygon(polygon, thickness, engine="earcut")
    assert mesh.is_watertight and mesh.volume > 0
    return mesh


def cuboid(size, centre):
    return trimesh.creation.box(extents=size, transform=trimesh.transformations.translation_matrix(centre))


def build():
    visuals, collisions = [], []
    ys = np.linspace(-DEPTH / 2, DEPTH / 2 - 0.008, 36)
    heights = side_height(ys)
    outline = Polygon(
        [
            (-DEPTH / 2, FLOOR),
            (DEPTH / 2, FLOOR),
            (DEPTH / 2, HEIGHT),
            (DEPTH / 2 - 0.008, HEIGHT),
            *zip(ys[::-1], heights[::-1]),
        ]
    )
    holes = []
    for y in np.arange(-0.112, 0.121, 0.023):
        for z in np.arange(0.018, 0.261, 0.023):
            cut = box(y, z, y + 0.011, z + 0.014)
            if outline.contains(cut.buffer(0.004)):
                holes.append(cut)
    perforated = Polygon(outline.exterior.coords, [hole.exterior.coords for hole in holes])
    for x in PANEL_CENTRES:
        mesh = prism(perforated, WALL)
        # Extrusion axes (y,z,x) -> world (x,y,z), an orientation-preserving permutation.
        mesh.vertices = mesh.vertices[:, [2, 0, 1]] + [x - WALL / 2, 0, 0]
        visuals.append(mesh)
        # Narrow vertical prisms retain the curved shoulder and the three empty slots.
        for y0, y1 in zip(ys[:-1], ys[1:]):
            top = min(float(side_height(y0)), float(side_height(y1)))
            collisions.append(cuboid([WALL, y1 - y0, top - FLOOR], [x, (y0 + y1) / 2, (top + FLOOR) / 2]))
        collisions.append(cuboid([WALL, 0.008, HEIGHT - FLOOR], [x, DEPTH / 2 - 0.004, (HEIGHT + FLOOR) / 2]))
    base = cuboid([WIDTH, DEPTH, FLOOR], [0, 0, FLOOR / 2])
    back = cuboid([WIDTH, WALL, HEIGHT - FLOOR], [0, DEPTH / 2 - WALL / 2, (HEIGHT + FLOOR) / 2])
    front_poly = box(-WIDTH / 2, FLOOR, WIDTH / 2, FRONT_HEIGHT)
    for slot in range(3):
        lower, upper = slot_bounds(slot)
        centre = (lower[0] + upper[0]) / 2
        for offset in np.arange(-0.026, 0.028, 0.008):
            slit = Polygon(
                [
                    (centre + offset, 0.012),
                    (centre + offset + 0.003, 0.012),
                    (centre + offset + 0.012, 0.027),
                    (centre + offset + 0.009, 0.027),
                ]
            )
            front_poly = front_poly.difference(slit)
    front = prism(front_poly, WALL)
    front.apply_transform([[1, 0, 0, 0], [0, 0, -1, -DEPTH / 2 + WALL], [0, 1, 0, 0], [0, 0, 0, 1]])
    visuals.extend([base, back, front])
    collisions.extend(
        [
            base.copy(),
            back.copy(),
            cuboid([WIDTH, WALL, FRONT_HEIGHT - FLOOR], [0, -DEPTH / 2 + WALL / 2, (FRONT_HEIGHT + FLOOR) / 2]),
        ]
    )
    model = trimesh.util.concatenate(visuals)
    model.apply_translation([0, 0, -HEIGHT / 2])
    for mesh in collisions:
        mesh.apply_translation([0, 0, -HEIGHT / 2])
    assert np.allclose(model.extents, [WIDTH, DEPTH, HEIGHT], atol=1e-8)
    return model, collisions


def material(stage, name, colour, texture=None):
    mat = add_material(
        stage,
        "/root/_materials/" + name,
        "OmniPBR",
        {"diffuse_color_constant": tuple(colour), "reflection_roughness_constant": 0.32},
        Gf.Vec3f(*colour),
        1.0,
        0.32,
    )
    shader = UsdShade.Shader.Get(stage, mat.GetPath().AppendChild("Preview"))
    if texture:
        mdl = UsdShade.Shader.Get(stage, mat.GetPath().AppendChild("Shader"))
        mdl.CreateInput("diffuse_texture", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(texture))
        reader = UsdShade.Shader.Define(stage, mat.GetPath().AppendChild("uv"))
        reader.CreateIdAttr("UsdPrimvarReader_float2")
        reader.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
        tex = UsdShade.Shader.Define(stage, mat.GetPath().AppendChild("texture"))
        tex.CreateIdAttr("UsdUVTexture")
        tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(texture))
        tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
        tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(reader.ConnectableAPI(), "result")
        shader.GetInput("diffuseColor").ConnectToSource(tex.ConnectableAPI(), "rgb")
    return mat


def mesh_prim(stage, path, mesh):
    prim = UsdGeom.Mesh.Define(stage, path)
    prim.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(np.asarray(mesh.vertices, dtype=np.float32)))
    prim.CreateFaceVertexCountsAttr([3] * len(mesh.faces))
    prim.CreateFaceVertexIndicesAttr(mesh.faces.flatten().tolist())
    prim.CreateSubdivisionSchemeAttr("none")
    return prim


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--photo", type=Path, required=True)
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    (out / "textures").mkdir(exist_ok=True)
    model, collisions = build()
    stage = Usd.Stage.CreateNew(str(out / "object.usda"))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    root = UsdGeom.Xform.Define(stage, "/root").GetPrim()
    stage.SetDefaultPrim(root)
    UsdPhysics.RigidBodyAPI.Apply(root)
    UsdPhysics.MassAPI.Apply(root).CreateMassAttr(0.4)  # Estimated, awaiting weighing.
    blue = material(stage, "blue_plastic", [0.004, 0.035, 0.19])
    mesh = mesh_prim(stage, "/root/visual/model", model)
    UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(blue)
    physics = UsdShade.Material.Define(stage, "/root/_materials/contact")
    pm = UsdPhysics.MaterialAPI.Apply(physics.GetPrim())
    pm.CreateStaticFrictionAttr(0.5)
    pm.CreateDynamicFrictionAttr(0.4)
    pm.CreateRestitutionAttr(0.05)
    for i, hull in enumerate(collisions):
        prim = mesh_prim(stage, f"/root/collision/hull_{i:03d}", hull)
        prim.CreatePurposeAttr("guide")
        UsdPhysics.CollisionAPI.Apply(prim.GetPrim())
        UsdPhysics.MeshCollisionAPI.Apply(prim.GetPrim()).CreateApproximationAttr("convexHull")
        UsdShade.MaterialBindingAPI.Apply(prim.GetPrim()).Bind(physics, materialPurpose="physics")
    photo = Image.open(args.photo)
    quads = [
        (460, 900, 462, 1049, 635, 1028, 632, 881),
        (693, 878, 692, 1026, 854, 1004, 853, 862),
        (908, 861, 909, 1003, 1063, 980, 1060, 841),
    ]
    for i, quad in enumerate(quads):
        photo.transform((768, 560), Image.Transform.QUAD, quad, Image.Resampling.BICUBIC).save(
            out / f"textures/label_{i}.png"
        )
        lower, upper = slot_bounds(i)
        x = (lower[0] + upper[0]) / 2
        y = -DEPTH / 2 - 0.00015
        z = -HEIGHT / 2
        vertices = [
            [x - 0.030, y, z + 0.032],
            [x + 0.030, y, z + 0.032],
            [x + 0.030, y, z + 0.073],
            [x - 0.030, y, z + 0.073],
        ]
        label = mesh_prim(
            stage, f"/root/visual/label_{i}", trimesh.Trimesh(vertices, [[0, 1, 2], [0, 2, 3]], process=False)
        )
        label.CreateDoubleSidedAttr(True)
        uv = UsdGeom.PrimvarsAPI(label).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, "vertex")
        uv.Set([(0, 0), (1, 0), (1, 1), (0, 1)])
        UsdShade.MaterialBindingAPI.Apply(label.GetPrim()).Bind(
            material(stage, f"label_{i}", [1, 1, 1], f"textures/label_{i}.png")
        )
    stage.GetRootLayer().Save()
    # Native MDL shaders are supplied by Isaac Sim. Bundle local assets with USD's
    # aligned ZIP writer, as make_pitcher does, instead of resolving the MDL library.
    writer_type = getattr(Sdf, "ZipFileWriter", None) or Usd.ZipFileWriter
    archive = writer_type.CreateNew(str(out / "object.pending.usdz"))
    archive.AddFile(str(out / "object.usda"), "object.usda")
    for texture_path in sorted((out / "textures").glob("*.png")):
        archive.AddFile(str(texture_path), "textures/" + texture_path.name)
    archive.Save()
    (out / "object.pending.usdz").replace(out / "object.usdz")
    identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, "robodojo/rigid/file_rack/0"))
    metadata = {
        "uuid": identifier,
        "id": "Rigid/file_rack/00000",
        "physics": {
            "mass": 0.4,
            "size": [WIDTH, DEPTH, HEIGHT],
            "static_friction": 0.5,
            "dynamic_friction": 0.4,
            "restitution": 0.05,
        },
        "geometry": {
            "faces": len(model.faces),
            "vertices": len(model.vertices),
            "aligned_bbox": {
                "vertices": list(itertools.product(*zip(*model.bounds.tolist()))),
                "extents": [WIDTH, DEPTH, HEIGHT],
            },
            "center": [0, 0, 0],
            "bbox": [WIDTH, DEPTH, HEIGHT],
        },
        "active": {
            "place": {
                "up": {
                    "orientation": [1, 0, 0, 0],
                    "projection_circle": {"center": [0, 0, -HEIGHT / 2, 1, 0, 0, 0], "radius": WIDTH / 2},
                    "contact_circle": {"center": [0, 0, -HEIGHT / 2, 1, 0, 0, 0], "radius": WIDTH / 2},
                }
            },
            "functional": {},
        },
        "passive": {"functional": {}, "support": {}},
        "measurements_mm": {"宽度": 252, "深度": 257, "高度": 275},
        "estimated_parameters": {
            "wall_thickness_mm": 2.5,
            "floor_height_mm": 4,
            "front_height_mm": 80,
            "mass_g": 400,
            "static_friction": 0.5,
            "dynamic_friction": 0.4,
            "restitution": 0.05,
        },
        "collision": {"type": "compound_convex", "count": len(collisions), "perforations": "solid panel approximation"},
        "slots": [slot_bounds(i).tolist() for i in range(3)],
        "reference": "user product photo 2026-11-16",
        "missing_views": ["rear", "underside"],
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    description = {
        "uuid": identifier,
        "caption": {
            "color": ["blue", "classic blue", "blue plastic"],
            "material": ["plastic", "molded plastic", "rigid plastic"],
            "size": ["252 mm wide", "257 mm deep", "275 mm tall"],
            "name": ["file organizer", "three-slot organizer", "desktop file rack"],
            "shape": ["three open slots", "curved perforated dividers", "high back and low front"],
            "function": ["hold folders", "organize documents", "store files upright"],
        },
        "description": (
            "A blue desktop organizer has three open slots. Four perforated panels divide the slots. "
            "The back is high and the front is low. Three photographed labels cover the front panel. "
            "Folders are stored upright inside the slots."
        ),
        "names": {
            "category": {"en": "file organizer", "zh": "资料架"},
            "en": ["blue file organizer", "three-slot file rack", "blue desktop file rack"],
            "zh": ["蓝色资料架", "三联文件框", "蓝色三槽资料架"],
        },
    }
    (out / "description.json").write_text(json.dumps(description, ensure_ascii=False, indent=2) + "\n")
    check = {
        "outer_dimensions_passed": True,
        "outer_dimensions_mm": (model.extents * 1000).tolist(),
        "slot_clear_width_mm": float((slot_bounds()[1, 0] - slot_bounds()[0, 0]) * 1000),
        "collision_hulls": len(collisions),
        "native_physics_tested": False,
        "note": "Measured outer dimensions; estimated internals and dynamics. Native task rollout pending.",
    }
    (out / "geometry_check.json").write_text(json.dumps(check, indent=2) + "\n")
    print(json.dumps(check))


if __name__ == "__main__":
    main()
