"""Disposable CAD Sketcher integration fixture; never loads user scene data."""
import os
import sys
import time
from pathlib import Path

import addon_utils
import bpy

module = "bl_ext.blender_org.CAD_Sketcher"
# Process-only preference entry; no save_userpref call, no installed files changed.
if module not in bpy.context.preferences.addons:
    bpy.context.preferences.addons.new().module = module
addon_utils.enable(module, default_set=False, persistent=False)
assert hasattr(bpy.types.Curves, "sketch_constraints"), "CAD Sketcher registration failed"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender-addon"))
import majestic_forge  # noqa: E402

majestic_forge.register()
majestic_forge.start_bridge()
root = Path(os.environ["FORGE_CAD_TEST_ROOT"])
(root / "bridge-ready").write_text(bpy.app.version_string, encoding="utf-8")
deadline = time.monotonic() + 240
while time.monotonic() < deadline and not (root / "stop").exists():
    majestic_forge._bridge.tick()
    time.sleep(.01)
bpy.ops.wm.save_as_mainfile(filepath=str(root / "cad_rectangle.blend"))
majestic_forge.unregister()
