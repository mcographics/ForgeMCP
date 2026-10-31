# ruff: noqa: E402
"""Headless native contracts for the visual/modeling upgrade, in a disposable factory scene."""

import json
import math
import os
import sys
import tempfile
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
if not bpy.app.background or bpy.data.filepath or os.environ.get("FORGE_VISUAL_NATIVE_DISPOSABLE") != "1":
    raise RuntimeError("Requires a new explicitly disposable headless factory process")
WORK = Path(tempfile.mkdtemp(prefix="BlenderVisualNative-", dir=ROOT / "Saved"))
os.environ["FORGE_BLENDER_SESSION_DIR"] = str(WORK / "sessions")
sys.path.insert(0, str(ROOT / "blender-addon"))
import majestic_forge
from majestic_forge.automation import RecipeError, SceneAutomation
from majestic_forge.creative import CreativeAutomation, inspect_command
from majestic_forge.topology import mesh_topology_info
from majestic_forge.visual import _matrices

checks = []


def check(name, value):
    assert value, name
    checks.append(name)


def apply(service, operations):
    preview = service.preview({"operations": operations})
    return service.apply(preview["preview_id"], preview["preview_id"])


def reject(name, function, code):
    try:
        function()
    except RecipeError as error:
        check(name, error.code == code)
    else:
        raise AssertionError(name)


bridge = majestic_forge.Bridge()
try:
    def request(command, args, token=None):
        return bridge.reply(json.dumps({"protocol_version": 1, "request_id": "native-fixture",
            "token": bridge.token if token is None else token, "command": command, "args": args}).encode())
    check("unauthenticated images rejected before GPU access",
          request("viewport_capture", {}, "not-authorized")["error"]["code"] == "unauthorized")
    check("headless viewport reports explicit error",
          request("viewport_capture", {})["error"]["code"] == "headless_blender")
    check("malformed capture arguments rejected", request("viewport_capture", {"width": True})["error"]["code"] == "invalid_arguments")
    check("image path fields rejected", request("render_image", {"job_id": "a"*32, "path": "../private"})["error"]["code"] == "invalid_arguments")
    check("unknown image handles cannot read files", request("image_chunk", {"capture_id": "a"*32, "offset": 0, "length": 1})["error"]["code"] == "image_expired")
    check("new commands advertised", {"viewport_capture", "render_image", "mesh_topology_info"} <= set(request("health", {})["data"]["capabilities"]))
finally:
    bridge.close()
check("session registration cleaned up", not bridge.registration.exists())

a = SceneAutomation()
verts = []
for ring in range(32):
    z = -.99+1.98*ring/31
    for i in range(32):
        theta = i*2*math.pi/32
        verts.append([math.sqrt(1-z*z)*math.cos(theta), math.sqrt(1-z*z)*math.sin(theta), z])
faces = [[r*32+i, r*32+(i+1)%32, (r+1)*32+(i+1)%32, (r+1)*32+i]
         for r in range(31) for i in range(32)]
faces.extend([list(reversed(range(32))), list(range(992, 1024))])
apply(a, [{"op": "create_mesh", "name": "ConnectedNativeSurface", "vertices": verts, "faces": faces},
          {"op": "create_material", "name": "NativeBase", "color": [.03, .03, .03, 1.0]},
          {"op": "assign_material", "name": "ConnectedNativeSurface", "material": "NativeBase"},
          {"op": "create_material", "name": "NativeGold", "color": [.65, .33, .08, 1.0]}])
obj = bpy.data.objects["ConnectedNativeSurface"]
info = mesh_topology_info(obj.name)
check("dense custom geometry uses 1024 native vertices", len(obj.data.vertices) == 1024)
check("native connected closed quad surface", info["components"] == 1 and info["non_manifold_edges"] == 0 and info["quad_faces"] == 992)
check("native symmetry quantified", info["symmetry_x_unmatched_vertices"] == 0)
apply(a, [{"op": "smart_uv_project", "name": obj.name, "uv_layer": "UVMap"},
          {"op": "add_modifier", "name": obj.name, "modifier_type": "SUBSURF", "modifier_name": "SurfaceRefinement", "modifier_settings": {"levels": 1, "render_levels": 1}}])
previous = obj.data
apply(a, [{"op": "patch_vertices", "name": obj.name, "vertex_patches": [{"index": 500, "co": [.2, -.3, .4]}]}])
check("scoped patch native readback", all(abs(x-y)<1e-6 for x, y in zip(obj.data.vertices[500].co, [.2, -.3, .4], strict=True)))
check("patch preserves original datablock", obj.data != previous and tuple(previous.vertices[500].co) != tuple(obj.data.vertices[500].co))
check("patch preserves UVs and modifier", len(obj.data.uv_layers) == 1 and len(obj.modifiers) == 1)
check("patch preserves topology", len(obj.data.vertices) == 1024 and len(obj.data.polygons) == 994)
apply(a, [{"op": "assign_face_material", "name": obj.name, "material": "NativeGold", "face_indices": list(range(16))}])
check("face material native readback", all(obj.data.materials[obj.data.polygons[i].material_index].name == "NativeGold" for i in range(16)))
check("untargeted face materials preserved", all(p.material_index == 0 for p in list(obj.data.polygons)[16:]))
patch = {"op": "patch_vertices", "name": obj.name, "vertex_patches": [{"index": 501, "co": [.1, .2, .3]}]}
preview = a.preview({"operations": [patch]})
obj.data.vertices[800].co.x += .01
reject("stale source mesh preview rejected", lambda: a.apply(preview["preview_id"], preview["preview_id"]), "stale_preview")
preview = a.preview({"operations": [patch]})
reject("geometry confirmation required", lambda: a.apply(preview["preview_id"], "wrong"), "confirmation_required")
a.apply(preview["preview_id"], preview["preview_id"])
reject("geometry preview single use", lambda: a.apply(preview["preview_id"], preview["preview_id"]), "preview_not_found")
reject("out of range vertex patch rejected", lambda: a.preview({"operations": [{"op": "patch_vertices", "name": obj.name, "vertex_patches": [{"index": 100000, "co": [0, 0, 0]}]}]}), "invalid_arguments")
reject("dense geometry bound enforced", lambda: a.preview({"operations": [{"op": "create_mesh", "name": "Oversized", "vertices": [[0, 0, 0]]*4097}]}), "invalid_arguments")
original = obj.data
result = a.execute([patch, {"op": "set_transform", "name": "MissingAfterPatch", "location": [0, 0, 0]}])
check("failed batch rolls back scoped vertex copies", result["state"] == "rolled_back" and obj.data == original)

apply(a, [{"op": "create_mesh", "name": "MirrorHalf", "vertices": [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]], "faces": [[0, 1, 2, 3]]}])
c = CreativeAutomation(WORK / "renders")
p = c.preview({"action": "create_modifier", "name": "Symmetry", "type": "MIRROR",
               "target": {"kind": "object", "name": "MirrorHalf"},
               "parameters": {"use_clip": True, "use_mirror_merge": True, "merge_threshold": .001}})
c.apply(p["preview_id"], p["preview_id"])
check("existing RNA mirror modifier works natively", bpy.data.objects["MirrorHalf"].modifiers[0].type == "MIRROR")
check("open topology reports boundaries", mesh_topology_info("MirrorHalf")["boundary_edges"] == 4)
from mathutils import Vector

for view in ("front", "rear", "left", "right", "three_quarter"):
    matrix, projection = _matrices(view, {"center": [0, 0, 1], "vertical_span": 2.0}, 600, 800, None, None)
    center = projection @ matrix @ Vector((0, 0, 1, 1))
    check(view+" framing projects common center", abs(center.x/center.w)<1e-6 and abs(center.y/center.w)<1e-6)
    check(view+" orthographic/perspective contract", projection[3][2] == (-1 if view == "three_quarter" else 0))
capabilities = {}
for operator in ("mesh.bevel", "mesh.extrude_region", "mesh.vertices_smooth", "mesh.faces_shade_smooth",
                 "mesh.flip_normals", "mesh.normals_make_consistent", "mesh.tris_convert_to_quads", "mesh.symmetrize"):
    try:
        capabilities[operator] = inspect_command(operator)["execution"]
    except RecipeError:
        capabilities[operator] = "unavailable_in_this_version"
check("native modeling operator schemas audited", all(capabilities[name] == "mesh_operator"
      for name in capabilities if name != "mesh.normals_make_consistent"))
apply(a, [{"op": "create_mesh", "name": "WindingProbe", "vertices": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [2, 0, 0], [2, 1, 0]],
           "faces": [[0, 1, 2, 3], [1, 2, 5, 4]]}])
check("source winding discrepancy reported", mesh_topology_info("WindingProbe")["inconsistent_winding_edges"] == 1)
report = {"status": "passed", "blender_version": bpy.app.version_string, "checks": checks,
          "modeling_operator_audit": capabilities,
          "artifact_directory": str(WORK), "production_scene_touched": False}
(WORK / "acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report))
