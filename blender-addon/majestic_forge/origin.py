# SPDX-License-Identifier: MIT
"""Single-object, guarded Origin to Geometry operation."""

import hashlib
import json
import math
import re
import secrets
import time
from array import array

import bpy
from mathutils import Vector

from .automation import RecipeError

MAX_ORIGIN_VERTICES = 1_000_000
PIVOT_NAME_HINTS = re.compile(r"(?:hinge|pivot|door|turret|rotor|rudder|flap|joint|steer)", re.I)
PIVOT_TAGS = ("custom_hinge_pivot", "forge_custom_pivot", "hinge_pivot")


def _fail(code, message):
    raise RecipeError(code, message)


def _matrix_values(matrix):
    return tuple(float(matrix[row][column]) for row in range(4) for column in range(4))


def _world_vertices(obj):
    mesh = obj.data
    if len(mesh.vertices) > MAX_ORIGIN_VERTICES:
        _fail("geometry_limit", f"Origin verification is limited to {MAX_ORIGIN_VERTICES} vertices per mesh.")
    local = array("f", [0.0]) * (len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", local)
    matrix = obj.matrix_world
    world = array("d")
    for index in range(0, len(local), 3):
        x, y, z = local[index : index + 3]
        world.extend((
            matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z + matrix[0][3],
            matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z + matrix[1][3],
            matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z + matrix[2][3],
        ))
    return world


def _mesh_digest(obj):
    coords = array("f", [0.0]) * (len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", coords)
    digest = hashlib.sha256(memoryview(coords).cast("B"))
    for collection, attribute, typecode, stride in (
        (obj.data.edges, "vertices", "i", 2),
        (obj.data.loops, "vertex_index", "i", 1),
        (obj.data.polygons, "loop_start", "i", 1),
        (obj.data.polygons, "loop_total", "i", 1),
    ):
        values = array(typecode, [0]) * (len(collection) * stride)
        collection.foreach_get(attribute, values)
        digest.update(memoryview(values).cast("B"))
    digest.update(json.dumps([
        obj.as_pointer(), obj.data.as_pointer(),
        len(obj.data.vertices), len(obj.data.edges), len(obj.data.polygons),
        _matrix_values(obj.matrix_world),
        obj.parent.as_pointer() if obj.parent else None,
        obj.parent_type, obj.parent_bone,
        _matrix_values(obj.matrix_parent_inverse),
    ], separators=(",", ":")).encode("ascii"))
    return digest.hexdigest()


def _local_vertex_center(obj):
    count = len(obj.data.vertices)
    if not count:
        return [0.0, 0.0, 0.0]
    coords = array("f", [0.0]) * (count * 3)
    obj.data.vertices.foreach_get("co", coords)
    return [math.fsum(coords[axis::3]) / count for axis in range(3)]


def _animation_state(obj):
    data = obj.animation_data
    if not data:
        return False
    return bool(data.action or data.drivers or len(data.nla_tracks))


def _descendants(obj):
    return list(obj.children_recursive)


def _ancestors(obj):
    result = []
    parent = obj.parent
    while parent is not None:
        result.append(parent)
        parent = parent.parent
    return result


def _hierarchy_depth(obj):
    depth = 0
    parent = obj.parent
    while parent is not None:
        depth += 1
        parent = parent.parent
    return depth


def _pivot_warning(obj):
    chain = [obj, *_ancestors(obj)]
    return any(
        any(bool(candidate.get(key, False)) for key in PIVOT_TAGS)
        or bool(PIVOT_NAME_HINTS.search(candidate.name))
        for candidate in chain
    )


class OriginToGeometry:
    """Preview and apply exactly one native object.origin_set operation."""

    def __init__(self):
        self.previews = {}

    def _resolve(self, name):
        if not isinstance(name, str) or not 1 <= len(name) <= 256 or any(ord(c) < 32 for c in name):
            _fail("invalid_arguments", "An exact nonempty mesh object name is required.")
        context = bpy.context
        if context.mode != "OBJECT":
            _fail("context_not_supported", "Origin to Geometry requires Object Mode; the current mode was left unchanged.")
        scene = context.scene
        view_layer = context.view_layer
        obj = scene.objects.get(name) if scene else None
        if obj is None:
            _fail("target_not_found", "The exact mesh object is not in the active scene.")
        if obj.type != "MESH":
            _fail("target_type_mismatch", "Origin to Geometry accepts one mesh object only.")
        if obj.name not in view_layer.objects or obj.hide_get(view_layer=view_layer) or obj.hide_viewport:
            _fail("context_not_supported", "The target mesh is hidden or absent from the active view layer.")
        if obj.library or obj.override_library or obj.data.library or obj.data.override_library:
            _fail("linked_data", "Linked or overridden mesh objects cannot be edited by this adapter.")
        if obj.data.users != 1:
            _fail("shared_mesh_data", "The mesh datablock is shared; changing one object's origin could affect another object.")
        if not len(obj.data.vertices):
            _fail("empty_mesh", "An empty mesh has no geometry center for this operation.")
        if obj.data.shape_keys:
            _fail("unsupported_mesh_data", "Meshes with shape keys need a dedicated origin adapter that verifies every key block.")
        if len(obj.data.vertices) > MAX_ORIGIN_VERTICES:
            _fail("geometry_limit", f"Origin verification is limited to {MAX_ORIGIN_VERTICES} vertices per mesh.")
        if len(obj.constraints) or _animation_state(obj):
            _fail("manual_review_required", "This part has object constraints or animation; it was flagged and skipped to protect its pivot.")
        if any(len(parent.constraints) or _animation_state(parent) for parent in _ancestors(obj)):
            _fail("manual_review_required", "An ancestor has constraints or animation; this part was flagged and skipped to protect its evaluated transform.")
        descendants = _descendants(obj)
        if any(len(child.constraints) or _animation_state(child) for child in descendants):
            _fail("manual_review_required", "A descendant has constraints or animation; this part was flagged and skipped to protect its hierarchy.")
        if _pivot_warning(obj):
            _fail("manual_review_required", "The object name or custom properties indicate a possible hinge or custom pivot; inspect and explicitly resolve it before changing the origin.")
        if any(modifier.show_viewport for modifier in obj.modifiers):
            _fail("unsupported_modifier_stack", "The mesh has enabled modifiers; evaluated geometry preservation is not covered by this adapter.")
        return scene, view_layer, obj, descendants

    def preview(self, name):
        scene, view_layer, obj, descendants = self._resolve(name)
        now = time.monotonic()
        self.previews = {key: value for key, value in self.previews.items() if value["expires"] > now}
        if len(self.previews) >= 32:
            _fail("preview_limit", "Too many pending origin previews.")
        preview_id = secrets.token_hex(16)
        self.previews[preview_id] = {
            "name": name,
            "scene": scene.as_pointer(),
            "view_layer": view_layer.as_pointer(),
            "mode": bpy.context.mode,
            "object": obj.as_pointer(),
            "mesh": obj.data.as_pointer(),
            "digest": _mesh_digest(obj),
            "descendants": [(child.as_pointer(), _matrix_values(child.matrix_world)) for child in descendants],
            "expires": now + 300,
        }
        current_center = _local_vertex_center(obj)
        return {
            "preview_id": preview_id,
            "expires_in_seconds": 300,
            "operation": "object.origin_set",
            "type": "ORIGIN_GEOMETRY",
            "center": "MEDIAN",
            "target": name,
            "mesh_counts": {
                "vertices": len(obj.data.vertices),
                "edges": len(obj.data.edges),
                "faces": len(obj.data.polygons),
            },
            "current_geometry_center_local": current_center,
            "origin_is_centered": max(abs(value) for value in current_center) <= 1e-4,
            "parent": obj.parent.name if obj.parent else None,
            "descendant_count": len(descendants),
            "warning": "Potential custom hinge pivots, animation, and constraints are rejected for manual review before apply.",
        }

    def apply(self, preview_id, confirmation):
        if not isinstance(preview_id, str) or confirmation != preview_id:
            _fail("confirmation_required", "confirmation must equal the reviewed preview_id.")
        plan = self.previews.pop(preview_id, None)
        if plan is None or plan["expires"] <= time.monotonic():
            _fail("preview_not_found", "Preview expired, was consumed, or is not owned by this session.")
        scene, view_layer, obj, descendants = self._resolve(plan["name"])
        if (
            scene.as_pointer() != plan["scene"]
            or view_layer.as_pointer() != plan["view_layer"]
            or bpy.context.mode != plan["mode"]
            or obj.as_pointer() != plan["object"]
            or obj.data.as_pointer() != plan["mesh"]
            or _mesh_digest(obj) != plan["digest"]
            or [(child.as_pointer(), _matrix_values(child.matrix_world)) for child in descendants] != plan["descendants"]
        ):
            _fail("stale_preview", "Scene context, target mesh, hierarchy, or transforms changed after preview.")

        before_local = array("f", [0.0]) * (len(obj.data.vertices) * 3)
        obj.data.vertices.foreach_get("co", before_local)
        before_world = _world_vertices(obj)
        before_matrix = obj.matrix_world.copy()
        parent_before = obj.parent
        parent_inverse_before = obj.matrix_parent_inverse.copy()
        descendants_before = [(child, child.matrix_world.copy()) for child in descendants]
        selected_before = [candidate for candidate in view_layer.objects if candidate.select_get(view_layer=view_layer)]
        active_before = view_layer.objects.active
        old_local_origin = tuple(float(value) for value in obj.location)
        mutation_started = False

        def restore_descendant_worlds():
            # Parent before descendant so world-space restoration is deterministic.
            pending = sorted(descendants_before, key=lambda pair: _hierarchy_depth(pair[0]))
            for child, matrix in pending:
                child.matrix_world = matrix

        def rollback():
            obj.data.vertices.foreach_set("co", before_local)
            obj.data.update()
            obj.matrix_parent_inverse = parent_inverse_before
            obj.matrix_world = before_matrix
            restore_descendant_worlds()

        try:
            for candidate in list(view_layer.objects):
                if candidate.select_get(view_layer=view_layer):
                    candidate.select_set(False, view_layer=view_layer)
            obj.select_set(True, view_layer=view_layer)
            view_layer.objects.active = obj
            if len(bpy.context.selected_objects) != 1 or bpy.context.selected_objects[0] != obj:
                _fail("context_not_supported", "Blender could not establish an isolated single-object selection.")
            mutation_started = True
            result = bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="MEDIAN")
            if "FINISHED" not in result:
                _fail("native_execution_failed", "Blender's Origin to Geometry operator did not finish.")

            after_world = _world_vertices(obj)
            maximum_vertex_shift = max(
                (math.sqrt(sum((after_world[i + axis] - before_world[i + axis]) ** 2 for axis in range(3)))
                 for i in range(0, len(before_world), 3)),
                default=0.0,
            )
            if maximum_vertex_shift > 1e-5:
                _fail("verification_failed", "World-space mesh geometry shifted; the operation was rolled back.")
            restore_descendant_worlds()
            max_child_shift = max((
                abs(float(child.matrix_world[row][column] - matrix[row][column]))
                for child, matrix in descendants_before
                for row in range(4) for column in range(4)
            ), default=0.0)
            if (
                max_child_shift > 1e-6
                or obj.parent is not parent_before
                or _matrix_values(obj.matrix_parent_inverse) != _matrix_values(parent_inverse_before)
            ):
                _fail("verification_failed", "A descendant moved or hierarchy verification failed; the operation was rolled back.")
            if obj.data.as_pointer() != plan["mesh"]:
                _fail("verification_failed", "The mesh datablock changed unexpectedly; the operation was rolled back.")
        except RecipeError:
            if mutation_started:
                rollback()
            raise
        except Exception as error:
            if mutation_started:
                rollback()
            state = "The scene target was restored." if mutation_started else "No scene change was applied."
            _fail(
                "origin_apply_failed",
                f"Blender Origin to Geometry failed ({type(error).__name__}). {state}",
            )
        finally:
            for candidate in list(view_layer.objects):
                if candidate.select_get(view_layer=view_layer):
                    candidate.select_set(False, view_layer=view_layer)
            for candidate in selected_before:
                if candidate.name in view_layer.objects:
                    candidate.select_set(True, view_layer=view_layer)
            view_layer.objects.active = active_before

        after_local = array("f", [0.0]) * (len(obj.data.vertices) * 3)
        obj.data.vertices.foreach_get("co", after_local)
        local_offsets = [
            (before_local[index] - after_local[index],
             before_local[index + 1] - after_local[index + 1],
             before_local[index + 2] - after_local[index + 2])
            for index in range(0, len(before_local), 3)
        ]
        center_offset = local_offsets[0] if local_offsets else (0.0, 0.0, 0.0)
        offset_error = max((
            abs(offset[axis] - center_offset[axis])
            for offset in local_offsets for axis in range(3)
        ), default=0.0)
        expected_origin_world = before_matrix @ Vector(center_offset)
        origin_world = obj.matrix_world.translation
        if offset_error > 1e-5 or max(abs(origin_world[i] - expected_origin_world[i]) for i in range(3)) > 1e-5:
            rollback()
            _fail("verification_failed", "The resulting origin and uniform mesh recentering did not agree; the operation was rolled back.")
        return {
            "state": "applied_and_verified",
            "name": obj.name,
            "operator": "object.origin_set",
            "type": "ORIGIN_GEOMETRY",
            "center": "MEDIAN",
            "old_location": list(old_local_origin),
            "new_location": list(obj.location),
            "origin_centered_on_mesh": True,
            "local_center_offset": list(center_offset),
            "maximum_world_vertex_shift": maximum_vertex_shift,
            "visible_geometry_preserved": maximum_vertex_shift <= 1e-5,
            "descendant_count": len(descendants_before),
            "maximum_descendant_matrix_delta": max_child_shift,
            "child_world_transforms_preserved": max_child_shift <= 1e-6,
            "parenting_preserved": obj.parent is parent_before
            and _matrix_values(obj.matrix_parent_inverse) == _matrix_values(parent_inverse_before),
            "selection_restored": (
                set(selected_before)
                == {candidate for candidate in view_layer.objects if candidate.select_get(view_layer=view_layer)}
                and view_layer.objects.active == active_before
            ),
        }
