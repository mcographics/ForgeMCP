# SPDX-License-Identifier: MIT
"""Optional native CAD Sketcher adapter. No arbitrary operators or code execution."""
import hashlib
import importlib
import json
import secrets
import sys
import threading
import time
import tomllib
from pathlib import Path

import bpy
from mathutils import Euler

from .automation import RecipeError


def fail(code, message):
    raise RecipeError(code, message)


def api():
    if threading.current_thread() is not threading.main_thread():
        fail("wrong_thread", "CAD Sketcher must run on Blender's main thread")
    candidates = [n for n in bpy.context.preferences.addons.keys()
                  if n.split(".")[-1].casefold() == "cad_sketcher"]
    for name in candidates:
        module = sys.modules.get(name)
        if module is None:
            continue
        manifest = Path(module.__file__).parent / "blender_manifest.toml"
        with manifest.open("rb") as stream:
            version = tomllib.load(stream).get("version")
        if version != "0.32.1":
            fail("unsupported_addon_version", "This adapter is verified only for CAD Sketcher 0.32.1")
        try:
            importlib.import_module("slvs")
            sketch = importlib.import_module(name + ".model.sketch_ref")
            geometry = importlib.import_module(name + ".model.curve_ref")
            if not hasattr(bpy.types.Curves, "sketch_constraints"):
                fail("addon_registration_incomplete", "Native sketch constraint properties are unavailable")
            return name, sketch, geometry
        except ImportError as error:
            fail("solver_unavailable", f"CAD Sketcher dependency unavailable: {type(error).__name__}")
    fail("addon_not_enabled", "CAD Sketcher must already be enabled in the selected Blender process")


def _sketch(name):
    _, sk, _ = api()
    obj = bpy.context.scene.objects.get(name)
    if not sk.is_sketch_object(obj) or obj.library or obj.data.library:
        fail("sketch_not_found", "An exact local native CAD Sketcher sketch is required")
    if len(obj.data.curves) > 512:
        fail("geometry_limit", "Sketch exceeds the adapter's 512-curve inspection limit")
    return sk.Sketch(obj)


def inspect(name):
    package, _, _ = api()
    sketch = _sketch(name)
    cd = importlib.import_module(package + ".utilities.curve_data")
    data = sketch.data
    labels = json.loads(sketch.target_object.get("forge_cad_entities", "{}"))
    reverse = {v: k for k, v in labels.items()}
    geometry = []
    for i, curve in enumerate(data.curves):
        uid = cd.get_uuid(data, "curve_id", i)
        geometry.append({"name": reverse.get(uid, uid), "id": uid,
                         "kind": int(data.attributes["sketch_type"].data[i].value),
                         "fixed": bool(data.attributes["fixed"].data[i].value),
                         "references": {field: cd.get_uuid(data, field, i) for field in
                                        ("start_point_id", "end_point_id", "center_point_id")},
                         "positions": [list(p.position) for p in curve.points]})
    constraints = []
    for c in sketch.constraints.all:
        row = {"name": c.name, "kind": c.type, "uid": c.constraint_uid,
               "first": reverse.get(c.curve_id_1, c.curve_id_1),
               "second": reverse.get(getattr(c, "curve_id_2", ""), ""),
               "failed": bool(c.failed), "reference": bool(c.is_reference)}
        if hasattr(c, "value"):
            row["value"] = float(c.value)
        if hasattr(c, "align"):
            row["alignment"] = c.align
        constraints.append(row)
    return {"sketch_name": name, "addon_version": "0.32.1", "solver_state": sketch.solver_state,
            "degrees_of_freedom": int(sketch.dof), "geometry_solved": bool(sketch.geometry_solved),
            "plane_matrix": [list(row) for row in sketch.plane_matrix],
            "geometry": geometry, "constraints": constraints}


def _revision():
    package, sk, _ = api()
    sketches = list(sk.get_sketches(bpy.context.scene))
    if len(sketches) > 64:
        fail("geometry_limit", "Scene exceeds 64 sketches")
    payload = {"scene": bpy.context.scene.name, "file": bpy.data.filepath,
               "objects": sorted(o.name for o in bpy.context.scene.objects),
               "sketches": [inspect(s.name) for s in sketches]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class CADSketcherAutomation:
    def __init__(self):
        self.previews = {}

    def validate(self, request):
        # External schemas are not imported into Blender. The same contract is
        # enforced here using a bundled plain JSON schema generated at build time.
        from .cad_validation import validate_request
        request = validate_request(request)
        api()
        if bpy.context.mode != "OBJECT":
            fail("context_not_supported", "Use Object mode in the selected scratch scene")
        if request["action"] == "create":
            _, sketch_api, _ = api()
            if len(list(sketch_api.get_sketches(bpy.context.scene))) >= 64:
                fail("geometry_limit", "At most 64 native sketches per scene")
            if bpy.data.objects.get(request["sketch_name"]):
                fail("name_conflict", "Sketch name already exists; no overwrites are supported")
            collection = bpy.data.collections.get(request["collection_name"])
            if collection and (collection.library or collection.name not in bpy.context.scene.collection.children):
                fail("collection_conflict", "Target collection must be local and linked at the scene root")
        else:
            sketch = _sketch(request["sketch_name"])
            if request["action"] == "set_dimension":
                matches = [c for c in sketch.constraints.all if c.name == request["dimension_name"]]
                if len(matches) != 1 or matches[0].type not in {"DISTANCE", "DIAMETER"}:
                    fail("dimension_not_found", "An exact supported dimensional constraint name is required")
                if matches[0].is_reference:
                    fail("reference_dimension", "A reference dimension cannot drive geometry")
        return request

    def preview(self, request):
        request = self.validate(request)
        now = time.monotonic()
        self.previews = {k: v for k, v in self.previews.items() if v["expires"] > now}
        if len(self.previews) >= 16:
            fail("preview_limit", "At most 16 pending CAD Sketcher previews")
        identifier = secrets.token_hex(16)
        self.previews[identifier] = {"request": request, "expires": now + 300,
                                     "scene": bpy.context.scene.as_pointer(), "revision": _revision()}
        return {"preview_id": identifier, "expires_in_seconds": 300, "request": request,
                "addon_version": "0.32.1", "scene": bpy.context.scene.name,
                "effects": "Creates native constrained sketch data or solves/updates the named sketch; does not save the blend",
                "failure_behavior": "New objects are rolled back on create failure; dimension edits restore the old value on solve failure"}

    def preview_loft(self, request):
        from . import cad_loft
        if bpy.context.mode != "OBJECT":
            fail("context_not_supported", "Loft derivation requires Object mode")
        request, vertices, faces = cad_loft.geometry(request)
        if bpy.data.objects.get(request["mesh_name"]):
            fail("name_conflict", "Derived mesh name already exists")
        now = time.monotonic()
        self.previews = {k: v for k, v in self.previews.items() if v["expires"] > now}
        if len(self.previews) >= 16:
            fail("preview_limit", "At most 16 CAD previews")
        identifier = secrets.token_hex(16)
        self.previews[identifier] = {"request": request, "expires": now + 300, "loft": True,
                                     "scene": bpy.context.scene.as_pointer(), "revision": _revision()}
        return {"preview_id": identifier, "request": request, "vertices": len(vertices),
                "faces": len(faces), "effects": "Creates one separately editable source-linked mesh from fully constrained sections"}

    def apply(self, preview_id, confirmation):
        if not isinstance(preview_id, str) or len(preview_id) != 32:
            fail("invalid_arguments", "Use the exact 32-character preview ID")
        if confirmation != preview_id:
            fail("confirmation_required", "confirmation must equal the reviewed preview_id")
        plan = self.previews.pop(preview_id, None)
        if not plan or plan["expires"] <= time.monotonic():
            fail("preview_not_found", "Preview expired, consumed or belongs to another session")
        if plan["scene"] != bpy.context.scene.as_pointer() or plan["revision"] != _revision():
            fail("stale_preview", "Scene or CAD Sketcher data changed since preview")
        if plan.get("loft"):
            if bpy.context.mode != "OBJECT":
                fail("context_not_supported", "Loft derivation requires Object mode")
            from .cad_loft import create
            return {"state": "completed", "result": create(plan["request"]), "blend_saved": False}
        request = self.validate(plan["request"])
        before = set(bpy.data.objects)
        before_collections = set(bpy.data.collections)
        before_keys = set(bpy.context.scene.keys())
        old_value = None
        try:
            if request["action"] == "create":
                sketch = self._create(request)
            else:
                sketch = _sketch(request["sketch_name"])
                if request["action"] == "set_dimension":
                    dimension = next(c for c in sketch.constraints.all if c.name == request["dimension_name"])
                    old_value = dimension.value
                    dimension.value = request["value"]
            okay = sketch.solve(bpy.context)
            result = inspect(sketch.name)
            if not okay or result["solver_state"] != "OKAY" or any(c["failed"] for c in result["constraints"]):
                fail("solve_failed", "CAD Sketcher could not satisfy the requested constraints")
            from .cad_loft import refresh
            refreshed = refresh()
            return {"state": "completed", "blend_saved": False, "result": result, "refreshed_meshes": refreshed}
        except Exception:
            if request["action"] == "create":
                for obj in set(bpy.data.objects) - before:
                    data = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if data and data.users == 0 and isinstance(data, bpy.types.Curves):
                        bpy.data.hair_curves.remove(data)
                for key in set(bpy.context.scene.keys()) - before_keys:
                    del bpy.context.scene[key]
                for collection in set(bpy.data.collections) - before_collections:
                    if not collection.objects and not collection.children:
                        bpy.data.collections.remove(collection)
            elif old_value is not None:
                dimension.value = old_value
                sketch.solve(bpy.context)
            raise

    @staticmethod
    def _create(request):
        _, sk, geometry = api()
        collection = bpy.data.collections.get(request["collection_name"])
        if collection is None:
            collection = bpy.data.collections.new(request["collection_name"])
            bpy.context.scene.collection.children.link(collection)
        plane = bpy.data.objects.new(request["sketch_name"] + "_Plane", None)
        collection.objects.link(plane)
        plane.location = request["origin"]
        plane.rotation_euler = Euler({"XY": (0, 0, 0), "XZ": (1.5707963267948966, 0, 0),
                                      "YZ": (1.5707963267948966, 0, 1.5707963267948966)}[request["plane"]])
        plane.hide_render = True
        plane.hide_set(True)
        data = bpy.data.hair_curves.new(request["sketch_name"] + "_Data")
        obj = bpy.data.objects.new(request["sketch_name"], data)
        collection.objects.link(obj)
        obj.parent = plane
        obj.slvs_workplane = plane
        sk.stamp_sketch_props(obj)
        obj.hide_render = True
        sketch = sk.Sketch(obj)
        points = {p["name"]: geometry.PointRef.create(sketch, p["co"], fixed=p["fixed"])
                  for p in request["points"]}
        entities = dict(points)
        for line in request["lines"]:
            entities[line["name"]] = geometry.LineRef.create(sketch, points[line["start"]], points[line["end"]])
        for circle in request["circles"]:
            entities[circle["name"]] = geometry.CircleRef.create(sketch, points[circle["center"]], circle["radius"])
        obj["forge_cad_entities"] = json.dumps({k: v.curve_id for k, v in entities.items()})
        obj["forge_cad_request"] = json.dumps(request)
        for item in request["constraints"]:
            kwargs = {"curve_id_1": entities[item["first"]].curve_id}
            if item["second"]:
                kwargs["curve_id_2"] = entities[item["second"]].curve_id
            constraint = getattr(sketch.constraints, "add_" + item["kind"])(**kwargs)
            constraint.name = item["name"]
            if item["kind"] == "distance":
                constraint.align = item["alignment"]
            if item["value"] is not None:
                constraint.value = item["value"]
        bpy.context.view_layer.update()
        return sketch
