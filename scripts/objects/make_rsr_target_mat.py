"""Reproduce the benchmark's static target region, not a measured real-object twin.

Usage: python scripts/objects/make_rsr_target_mat.py [GEOMETRY_TYPE_DIR]
Default writes Assets/Object/Real2Sim/Geometry/rsr_target_mat/00000.
22x16x0.2cm and friction0.6/0.5 are inherited benchmark DESIGN parameters.
Coordinates: metre, Z-up, origin at box centre. No rigid body is generated.
The object is a static placement region. Never infer real measurements from it.
Shared-library installation requires separate explicit approval.
"""

import argparse
import hashlib
import json
from pathlib import Path

ASSET_ID = "Geometry/rsr_target_mat/00000"
USD = (
    '#usda 1.0\n(\n defaultPrim = "root"\n metersPerUnit = 1\n upAxis = "Z"\n)\ndef Xform "'
    'root"\n{\n def Xform "visual" {\n  def Mesh "model" {\n   point3f[] points = [(-0.11'
    ", -0.08, -0.001), (-0.11, -0.08, 0.001), (-0.11, 0.08, -0.001), (-0.11, 0.08, 0."
    "001), (0.11, -0.08, -0.001), (0.11, -0.08, 0.001), (0.11, 0.08, -0.001), (0.11, "
    "0.08, 0.001)]\n   int[] faceVertexCounts = [3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3]\n "
    "  int[] faceVertexIndices = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, "
    "1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]\n   uniform token subdiv"
    'isionScheme = "none"\n   color3f[] primvars:displayColor = [(0.2, 0.5, 0.2)]\n  }\n'
    ' }\n def Xform "collision" {\n  def Cube "part_0" (prepend apiSchemas = ["PhysicsC'
    'ollisionAPI"]) {\n   double size = 1\n   double3 xformOp:translate = (0, 0, 0)\n   '
    'double3 xformOp:scale = (0.22, 0.16, 0.002)\n   uniform token[] xformOpOrder = ["'
    'xformOp:translate", "xformOp:scale"]\n   uniform token purpose = "guide"\n   bool '
    "physics:collisionEnabled = true\n  }\n }\n}\n"
)
METADATA = {
    "uuid": "dd44d9c5-1def-5f09-8a9a-b879f3ed927d",
    "physics": {"mass": 0.1, "size": [0.22, 0.16, 0.002], "static_friction": 0.6, "dynamic_friction": 0.5},
    "geometry": {
        "aligned_bbox": {
            "vertices": [
                [-0.11, -0.08, -0.001],
                [-0.11, -0.08, 0.001],
                [-0.11, 0.08, -0.001],
                [-0.11, 0.08, 0.001],
                [0.11, -0.08, -0.001],
                [0.11, -0.08, 0.001],
                [0.11, 0.08, -0.001],
                [0.11, 0.08, 0.001],
            ],
            "extents": [0.22, 0.16, 0.002],
        },
        "oriented_bbox": {
            "vertices": [
                [-0.11, -0.08, -0.001],
                [-0.11, -0.08, 0.001],
                [-0.11, 0.08, -0.001],
                [-0.11, 0.08, 0.001],
                [0.11, -0.08, -0.001],
                [0.11, -0.08, 0.001],
                [0.11, 0.08, -0.001],
                [0.11, 0.08, 0.001],
            ],
            "extents": [0.22, 0.16, 0.002],
        },
        "bbox": [0.22, 0.16, 0.002],
        "center": [0, 0, 0],
    },
    "active": {
        "place": {
            "up": {
                "orientation": [1, 0, 0, 0],
                "contact_circle": {"center": [0, 0, -0.001, 1, 0, 0, 0], "radius": 0.08},
            }
        }
    },
    "passive": {},
    "dimensions_source": "benchmark design estimate; not measured",
    "real_material_calibrated": False,
    "scope": "procedural rigid geometry candidate",
    "sha256": "6665d986aa8ff3555d0d29a78969a3e33268d381e2c40053a0340f6d02f89cfb",
}
DESCRIPTION = {
    "uuid": "dd44d9c5-1def-5f09-8a9a-b879f3ed927d",
    "caption": {"name": ["瓶盖放置区", "cap placement area"]},
    "description": [
        "A static virtual cap placement area; dimensions are benchmark design values, not real measurements."
    ],
    "names": {
        "en": ["area", "target area", "designated target area", "cap placement area", "designated cap placement area"],
        "zh": ["区域", "目标区", "指定区域", "瓶盖放置区", "指定瓶盖放置区"],
    },
}


def generate(type_dir):
    out = Path(type_dir) / "rsr_target_mat/00000"
    if out.is_symlink():
        raise ValueError("Refusing symlink asset output")
    out.mkdir(parents=True, exist_ok=True)
    # Frozen benchmark mesh/collider topology is intentionally reproduced exactly.
    (out / "object.usd").write_text(USD)
    metadata = dict(METADATA)
    metadata["sha256"] = hashlib.sha256(USD.encode()).hexdigest()
    metadata["scope"] = "static virtual benchmark target region; not a measured twin"
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    names = json.loads(Path(__file__).with_name("object_names.json").read_text())[ASSET_ID]
    description = dict(DESCRIPTION, names=names)
    (out / "description.json").write_text(json.dumps(description, indent=2, ensure_ascii=False) + "\n")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("type_dir", nargs="?", default="Assets/Object/Real2Sim/Geometry")
    print(generate(parser.parse_args().type_dir))
