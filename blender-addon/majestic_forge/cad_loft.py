# SPDX-License-Identifier: MIT
"""Narrow solved-sketch loft derivation; refreshed explicitly on bridge solves."""
import hashlib
import json
import math

import bmesh
import bpy
from mathutils import Vector

from .cad_schema import LOFT_SCHEMA
from .cad_sketcher import _sketch, api, fail
from .cad_validation import validate_schema


def geometry(request):
    request = validate_schema(request, LOFT_SCHEMA)
    _, _, refs = api()
    vertices = []
    counts = set()
    for section in request["sections"]:
        sketch = _sketch(section["sketch_name"])
        if sketch.solver_state != "OKAY" or sketch.dof != 0:
            fail("sketch_not_fully_constrained", "Loft sections require solved zero-DOF native sketches")
        ids = json.loads(sketch.target_object.get("forge_cad_entities", "{}"))
        points, circle = section["points"], section["circle"]
        profile = [section[k] for k in ("profile_width_point", "profile_side_sketch", "profile_bottom_point", "profile_top_point")]
        if sum([bool(points), bool(circle), all(profile)]) != 1 or (any(profile) and not all(profile)) or len(set(points)) != len(points):
            fail("invalid_arguments", "Use unique points or one circle per loft section")
        if all(profile):
            side = _sketch(section["profile_side_sketch"])
            if side.solver_state != "OKAY" or side.dof != 0:
                fail("sketch_not_fully_constrained", "Side profile must be fully constrained")
            side_ids = json.loads(side.target_object.get("forge_cad_entities", "{}"))
            def point(source, mapping, name):
                if name not in mapping:
                    fail("entity_not_found", "Profile point not found")
                ref = refs.PointRef(source, mapping[name])
                if ref._get_attr_value("sketch_type") != 0:
                    fail("invalid_entity", "Profile coordinates must refer to native points")
                return source.plane_matrix @ Vector((*ref.co, 0))
            width = point(sketch, ids, section["profile_width_point"])
            bottom = point(side, side_ids, section["profile_bottom_point"])
            top = point(side, side_ids, section["profile_top_point"])
            if abs(width.y-bottom.y)>1e-4 or abs(width.y-top.y)>1e-4 or top.z <= bottom.z or width.x <= 0:
                fail("invalid_profile", "Ellipse needs positive half-width and aligned Y stations with top above bottom")
            center_z = (bottom.z+top.z)/2
            halfheight = (top.z-bottom.z)/2
            ring = [(width.x*math.cos(math.tau*i/request["circle_segments"]), width.y,
                     center_z+halfheight*math.sin(math.tau*i/request["circle_segments"]))
                    for i in range(request["circle_segments"])]
            counts.add(len(ring))
            vertices.extend([(-x if request["mirror_x"] else x,y,z) for x,y,z in ring])
            continue
        elif circle:
            if circle not in ids:
                fail("entity_not_found", "Loft circle not found")
            ref = refs.CircleRef(sketch, ids[circle])
            if not ref.valid or ref._get_attr_value("sketch_type") != 3:
                fail("invalid_entity", "Section circle must name a native circle")
            center, radius = ref.ct.co, ref.radius
            coords = [(center.x + radius * math.cos(math.tau*i/request["circle_segments"]),
                       center.y + radius * math.sin(math.tau*i/request["circle_segments"]))
                      for i in range(request["circle_segments"])]
        else:
            if len(points) < 3 or any(p not in ids for p in points):
                fail("entity_not_found", "A polygon section requires at least three known points")
            coords = []
            for name in points:
                ref = refs.PointRef(sketch, ids[name])
                # Check the actual native type, not only the wrapper class.
                idx = ref._resolve()
                if not idx or not ref.valid:
                    fail("invalid_entity", "Loft point reference could not be resolved")
                from importlib import import_module
                package, _, _ = api()
                constants = import_module(package + ".model.constants")
                if ref._get_attr_value("sketch_type") != constants.SketchCurveType.POINT:
                    fail("invalid_entity", "Loft point must name native point geometry")
                coords.append(tuple(ref.co))
        counts.add(len(coords))
        for co in coords:
            p = sketch.plane_matrix @ Vector((co[0], co[1], 0))
            vertices.append((-p.x if request["mirror_x"] else p.x, p.y, p.z))
    if len(counts) != 1:
        fail("invalid_arguments", "Loft rings must have equal vertex counts")
    n = counts.pop()
    faces = [(j*n+i, j*n+(i+1)%n, (j+1)*n+(i+1)%n, (j+1)*n+i)
             for j in range(len(request["sections"])-1) for i in range(n)]
    if request["cap_ends"]:
        faces.extend([tuple(reversed(range(n))), tuple((len(request["sections"])-1)*n+i for i in range(n))])
    return request, vertices, faces


def mesh_digest(obj):
    return hashlib.sha256(json.dumps({"v": [list(v.co) for v in obj.data.vertices],
                                     "f": [list(p.vertices) for p in obj.data.polygons],
                                     "matrix": [list(r) for r in obj.matrix_world]}, sort_keys=True).encode()).hexdigest()


def create(request):
    request, vertices, faces = geometry(request)
    if bpy.data.objects.get(request["mesh_name"]):
        fail("name_conflict", "Derived mesh already exists; no overwrites")
    collection = bpy.data.collections.get(request["collection_name"])
    if collection and (collection.library or collection.name not in bpy.context.scene.collection.children):
        fail("collection_conflict", "Use a local root collection")
    if collection is None:
        collection = bpy.data.collections.new(request["collection_name"])
        bpy.context.scene.collection.children.link(collection)
    data = bpy.data.meshes.new(request["mesh_name"] + "_Mesh")
    data.from_pydata(vertices, [], faces)
    bm = bmesh.new()
    bm.from_mesh(data)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(data)
    bm.free()
    data.update()
    obj = bpy.data.objects.new(request["mesh_name"], data)
    collection.objects.link(obj)
    obj["forge_cad_loft"] = json.dumps(request)
    obj["forge_cad_mesh_digest"] = mesh_digest(obj)
    return {"mesh_name": obj.name, "vertices": len(vertices), "faces": len(faces),
            "source_sketches": [s["sketch_name"] for s in request["sections"]], "blend_saved": False}


def refresh():
    # Preflight all targets before writing any. Hand edits require a new explicit
    # derivation workflow; never silently overwrite the user's mesh edits.
    updates = []
    for obj in bpy.context.scene.objects:
        recipe = obj.get("forge_cad_loft")
        if not recipe:
            continue
        if obj.type != "MESH" or obj.library or obj.data.library or obj.data.users != 1:
            fail("invalid_derived_mesh", "Derived targets must remain independent local meshes")
        if obj.get("forge_cad_mesh_digest") != mesh_digest(obj):
            fail("derived_mesh_edited", "A derived mesh was edited; preserving it rather than regenerating")
        _, vertices, faces = geometry(json.loads(recipe))
        if len(vertices) != len(obj.data.vertices) or len(faces) != len(obj.data.polygons):
            fail("topology_changed", "Derived topology changed; explicit reconstruction is required")
        updates.append((obj, vertices))
    for obj, vertices in updates:
        for vertex, co in zip(obj.data.vertices, vertices):
            vertex.co = co
        obj.data.update()
        obj["forge_cad_mesh_digest"] = mesh_digest(obj)
    return [obj.name for obj, _ in updates]
