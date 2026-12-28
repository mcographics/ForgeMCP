# ruff: noqa: E402
"""Disposable Blender bridge host for the per-object origin acceptance test."""

import os
import sys
import time
from pathlib import Path

import bpy

root = Path(os.environ["FORGE_ORIGIN_TEST_ROOT"])
blend_path = os.environ.get("FORGE_ORIGIN_OPEN_FILE", "")
if blend_path:
    bpy.ops.wm.open_mainfile(filepath=blend_path)
elif os.environ.get("FORGE_ORIGIN_FIXTURE") == "1":
    for obj in list(bpy.context.scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene

    def make_mesh(name, x_offset, y_offset, radius):
        vertices = [
            (x_offset - radius, y_offset - radius, -radius),
            (x_offset + radius, y_offset - radius, -radius),
            (x_offset + radius, y_offset + radius, -radius),
            (x_offset - radius, y_offset + radius, -radius),
            (x_offset - radius, y_offset - radius, radius),
            (x_offset + radius, y_offset - radius, radius),
            (x_offset + radius, y_offset + radius, radius),
            (x_offset - radius, y_offset + radius, radius),
        ]
        faces = [
            (0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
            (1, 5, 6, 2), (2, 6, 7, 3), (4, 0, 3, 7),
        ]
        mesh = bpy.data.meshes.new(name + "Mesh")
        mesh.from_pydata(vertices, [], faces)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    first = make_mesh("OriginTarget_A", 4.0, 1.0, 1.0)
    second = make_mesh("OriginUntouched_B", -3.0, 6.0, 0.75)
    animated = make_mesh("OriginAnimated_C", 7.0, -2.0, 0.5)
    animated.keyframe_insert(data_path="location", frame=1)
    make_mesh("Turret_Hinge_A", -8.0, 2.0, 0.5)
    child = bpy.data.objects.new("OriginChild_A", None)
    scene.collection.objects.link(child)
    child.location = (4.0, 1.0, 3.0)
    child.parent = first
    child.matrix_parent_inverse = first.matrix_world.inverted()
    # Select both objects before the call to verify that the adapter restores UI
    # state while changing only the one explicit target.
    first.select_set(True)
    second.select_set(True)
    bpy.context.view_layer.objects.active = second

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender-addon"))
import majestic_forge

majestic_forge.register()
if os.environ.get("FORGE_ORIGIN_FIXTURE") == "1":
    from majestic_forge.automation import RecipeError

    first.select_set(False)
    second.select_set(False)
    first.select_set(True)
    bpy.context.view_layer.objects.active = first
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        majestic_forge._bridge.origin.preview("OriginTarget_A")
    except RecipeError as error:
        assert error.code == "context_not_supported", (error.code, str(error))
        mode_test = "Object Mode requirement rejected with context_not_supported"
    else:
        raise AssertionError("Edit Mode origin request was not rejected")
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    first.select_set(True)
    second.select_set(True)
    bpy.context.view_layer.objects.active = second
    (root / "context-test.txt").write_text(mode_test, encoding="utf-8")
(root / "bridge-ready").write_text("ready", encoding="ascii")
deadline = time.monotonic() + 900
while time.monotonic() < deadline and not (root / "stop").exists():
    majestic_forge._bridge.tick()
    time.sleep(0.01)
majestic_forge.unregister()
