# ruff: noqa: E402
"""Disposable GUI fixture. Run only in a new --factory-startup Blender process."""

import json
import math
import os
import sys
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ["FORGE_VISUAL_FIXTURE_ROOT"])
sys.path.insert(0, os.environ.get("FORGE_VISUAL_ADDON_ROOT", str(ROOT / "blender-addon")))
import majestic_forge

if os.environ.get("FORGE_VISUAL_DISPOSABLE") != "1" or bpy.data.filepath:
    raise RuntimeError("This fixture requires an explicitly disposable unsaved factory scene")
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
vertices, faces, corrections = [], [], []
profiles = [(0, .12, .10), (.05, .14, .11), (.35, .21, .13), (.65, .145, .095),
            (.9, .17, .11), (1.15, .30, .14), (1.30, .27, .13), (1.4, .12, .10),
            (1.5, .10, .09), (1.6, .04, .04)]
for ring, (z, rx, ry) in enumerate(profiles):
    for index in range(16):
        theta = index*2*math.pi/16
        co = [rx*math.cos(theta), ry*math.sin(theta), z]
        if co[0] < -.01 and ring in {5, 6}:
            corrections.append({"index": len(vertices), "co": co.copy()})
            co[0] *= .45
        vertices.append(co)
for ring in range(len(profiles)-1):
    for index in range(16):
        faces.append([ring*16+index, ring*16+(index+1)%16,
                      (ring+1)*16+(index+1)%16, (ring+1)*16+index])
faces.extend([list(reversed(range(16))), list(range(len(vertices)-16, len(vertices)))])
mesh = bpy.data.meshes.new("VisualProbeMesh")
mesh.from_pydata(vertices, [], faces)
mesh.update()
body = bpy.data.objects.new("VisualProbe", mesh)
bpy.context.scene.collection.objects.link(body)
for polygon in mesh.polygons:
    polygon.use_smooth = True
modifier = body.modifiers.new("Surface", "SUBSURF")
modifier.levels = modifier.render_levels = 2
material = bpy.data.materials.new("ProbeGraphite")
material.diffuse_color = (.075, .11, .16, 1)
material.use_nodes = True
surface = material.node_tree.nodes.get("Principled BSDF")
surface.inputs["Base Color"].default_value = (.075, .11, .16, 1)
surface.inputs["Metallic"].default_value = .35
surface.inputs["Roughness"].default_value = .28
mesh.materials.append(material)
bpy.ops.object.camera_add(location=(0, -5, .8), rotation=(math.pi/2, 0, 0))
camera = bpy.context.object
camera.name = "FixtureCamera"
camera.data.type = "ORTHO"
camera.data.ortho_scale = 2.1
scene = bpy.context.scene
scene.camera = camera
bpy.ops.object.light_add(type="AREA", location=(1, -3, 3))
light = bpy.context.object
light.rotation_euler = (math.radians(30), 0, math.radians(15))
light.data.energy, light.data.size = 800, 3
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.render.resolution_x, scene.render.resolution_y = 384, 512
scene.render.resolution_percentage = 100
for window in bpy.context.window_manager.windows:
    for area in window.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.shading.type = "SOLID"
            area.spaces.active.shading.color_type = "MATERIAL"
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
bpy.context.view_layer.objects.active = body


def state():
    return {"camera": scene.camera.name, "selected": sorted(o.name for o in bpy.context.selected_objects),
        "active": bpy.context.active_object.name, "file": bpy.data.filepath,
        "frame": scene.frame_current, "image_handles": len(majestic_forge._bridge.images.entries),
        "windows": [{"screen": w.screen.name, "areas": [{"type": a.type,
            "view": {"matrix": [list(row) for row in a.spaces.active.region_3d.view_matrix],
                     "perspective": a.spaces.active.region_3d.view_perspective,
                     "shading": a.spaces.active.shading.type,
                     "overlays": a.spaces.active.overlay.show_overlays,
                     "gizmos": a.spaces.active.show_gizmo,
                     "rotation": list(a.spaces.active.region_3d.view_rotation),
                     "location": list(a.spaces.active.region_3d.view_location),
                     "distance": a.spaces.active.region_3d.view_distance} if a.type == "VIEW_3D" else None}
            for a in w.screen.areas]} for w in bpy.context.window_manager.windows]}


majestic_forge.register()
def ready():
    # Let Blender complete its initial viewport/layout redraw before recording state.
    (WORK / "fixture.json").write_text(json.dumps({"session_id": majestic_forge._bridge.session_id,
        "corrections": corrections, "state": state()}), encoding="utf-8")
    return None


bpy.app.timers.register(ready, first_interval=1.5)
deadline = time.monotonic()+600


def finish():
    if (WORK / "stop").exists() or time.monotonic() > deadline:
        (WORK / "final-state.json").write_text(json.dumps(state()), encoding="utf-8")
        majestic_forge.unregister()
        bpy.ops.wm.quit_blender()
        return None
    return .1


bpy.app.timers.register(finish, first_interval=.1)
