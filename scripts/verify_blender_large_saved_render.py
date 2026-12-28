# SPDX-License-Identifier: MIT
"""Run with Blender in background mode on a disposable synthetic scene.

blender --background --threads 1 --factory-startup --python-exit-code 1 \
  --python scripts/verify_blender_large_saved_render.py
"""

import importlib
import sys
import tempfile
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender-addon"))
creative = importlib.import_module("majestic_forge.creative")
root = Path(tempfile.mkdtemp(prefix="forge-large-test-"))
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 1
scene.cycles.use_denoising = False
scene.render.resolution_x = 32
scene.render.resolution_y = 32
scene.render.resolution_percentage = 100
scene.render.threads_mode = "FIXED"
scene.render.threads = 1
data = bpy.data.meshes.new("Large source mesh")
data.vertices.add(2938770)
obj = bpy.data.objects.new("Large source mesh", data)
scene.collection.objects.link(obj)
obj.hide_render = True
original = root / "test.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(original))
request = {"action": "render", "frame_start": 2, "frame_end": 2, "use_saved_file": True}
adapter = creative.CreativeAutomation(root / "jobs")


def expect_error(call, needle):
    try:
        call()
    except creative.RecipeError as exc:
        assert needle in str(exc), (needle, str(exc))
        print("Verified rejection:", needle, flush=True)
    else:
        raise AssertionError(needle)


expect_error(
    lambda: adapter.preview({"action": "create_object", "type": "EMPTY", "name": "Other"}),
    "Snapshot geometry exceeds",
)
p = adapter.preview(request)["preview_id"]
expect_error(lambda: adapter.apply(p, "wrong"), "confirmation")
scene.render.resolution_y = 33
expect_error(lambda: adapter.apply(p, p), "changed after preview")
bpy.ops.wm.open_mainfile(filepath=str(original))
p = adapter.preview(request)["preview_id"]
with original.open("ab") as f:
    f.write(b"x")
expect_error(lambda: adapter.apply(p, p), "changed after preview")
with original.open("r+b") as f:
    f.seek(-1, 2)
    f.truncate()
p = adapter.preview(request)["preview_id"]
receipt = adapter.apply(p, p)
assert bpy.data.filepath == str(original)
print("Verified background render submitted:", receipt["job_id"], flush=True)
for _ in range(240):
    job = adapter.jobs[receipt["job_id"]]
    if job["process"].poll() is not None:
        break
    time.sleep(0.25)
assert job["process"].returncode == 0, (Path(receipt["directory"]) / "render.log").read_text()
assert (Path(receipt["directory"]) / "frame_0002.png").is_file()
print("Verified frame 2 PNG; active scene file unchanged", flush=True)
