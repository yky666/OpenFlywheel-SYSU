"""CPU preview of the generated USD, including its photographed label textures."""

from pathlib import Path
import sys

import bpy
from mathutils import Vector

folder = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.usd_import(filepath=str(folder / "object.usdz"), import_guide=False)
assets = list(bpy.context.scene.objects)
for obj in assets:
    obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=str(folder / "object.glb"), use_selection=True)
for obj in assets:
    obj.select_set(False)
    if obj.type == "MESH":
        bevel = obj.modifiers.new("Plastic edges", "BEVEL")
        bevel.width = 0.00055
        bevel.segments = 2
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.138))
ground = bpy.context.object
mat = bpy.data.materials.new("Ground")
mat.diffuse_color = (0.82, 0.84, 0.88, 1)
ground.data.materials.append(mat)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 40
scene.render.threads_mode = "FIXED"
scene.render.threads = 4
scene.render.resolution_x = 1000
scene.render.resolution_y = 1000
scene.render.resolution_percentage = 100
scene.world = bpy.data.worlds.new("World")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.7, 0.75, 0.85, 1)
scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.5
for location, power, size in [((-0.4, -0.5, 0.7), 35, 0.5), ((0.4, 0.2, 0.6), 25, 0.4)]:
    bpy.ops.object.light_add(type="AREA", location=location)
    light = bpy.context.object
    light.data.energy = power
    light.data.shape = "DISK"
    light.data.size = size
    light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
bpy.ops.object.camera_add(location=(-0.43, -0.65, 0.38))
camera = bpy.context.object
camera.rotation_euler = (Vector((0, 0, -0.01)) - camera.location).to_track_quat("-Z", "Y").to_euler()
camera.data.type = "ORTHO"
camera.data.ortho_scale = 0.48
scene.camera = camera
scene.view_settings.view_transform = "AgX"
scene.render.filepath = str(folder / "preview.png")
bpy.ops.render.render(write_still=True)
