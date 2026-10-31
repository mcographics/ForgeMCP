# SPDX-License-Identifier: MIT
"""Opt-in Auto-Rig Pro operation adapter with one-use preview/apply plans."""

import hashlib
import json
import re
import secrets
import sys
import time
import tomllib
from array import array
from contextlib import contextmanager
from pathlib import Path

import bpy

from .automation import RecipeError


OPERATORS = {
    "add_limb": ("arp.add_limb", {"limbs_presets"}),
    "guess_fingers": ("arp.guess_fingers", set()),
    "match_to_rig": ("arp.match_to_rig", {"state_proxy_picker", "state_xmirror", "scale_actions"}),
    "bind_to_rig": ("arp.bind_to_rig", {"binding_error", "binding_time"}),
}
EMPTY_PRESET = "free"
EMPTY_OPERATOR = ("arp.append_arp", {"tooltip", "rig_preset", "preset_description"})
MAX_BIND_VERTICES = 1_000_000
MAX_BIND_FACES = 2_000_000
MAX_BIND_EDGES = 3_000_000
MAX_BIND_WEIGHT_ASSIGNMENTS = 8_000_000
LIMB_ID = re.compile(r"(?=.{1,64}\Z)[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*\Z")


def fail(code, message):
    raise RecipeError(code, message)


def _version_string(value):
    if (isinstance(value, (tuple, list)) and 2 <= len(value) <= 4
            and all(type(part) is int and 0 <= part <= 999 for part in value)):
        return ".".join(str(part) for part in value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){1,3}", value):
        return value
    return None


def _extension_directories(module):
    directories = set()
    filename = getattr(module, "__file__", None)
    paths = []
    if isinstance(filename, str) and filename:
        paths.append(Path(filename))
    module_path = getattr(module, "__path__", ())
    try:
        paths.extend(Path(item) for item in module_path if isinstance(item, str))
    except TypeError:
        pass
    for path in paths:
        if path.name == "__init__.py" or path.suffix == ".pyc":
            directory = path.parent
            if directory.name == "__pycache__":
                directory = directory.parent
            if directory.name.casefold() == "auto_rig_pro":
                directories.add(directory)
        elif path.is_dir() and path.name.casefold() == "auto_rig_pro":
            directories.add(path)
    return directories


def _module_metadata(module):
    metadata = getattr(module, "bl_info", None)
    if isinstance(metadata, dict):
        version = _version_string(metadata.get("version"))
        if version:
            return {
                "name": str(metadata.get("name", "Auto-Rig Pro"))[:128],
                "version": version,
            }
    for directory in _extension_directories(module):
        manifest = directory / "blender_manifest.toml"
        try:
            if manifest.stat().st_size > 65536:
                continue
            with manifest.open("rb") as stream:
                manifest_data = tomllib.load(stream)
        except (OSError, tomllib.TOMLDecodeError):
            continue
        version = _version_string(manifest_data.get("version"))
        if version:
            return {
                "name": str(manifest_data.get("name", "Auto-Rig Pro"))[:128],
                "version": version,
            }
    return None


def _addon_info():
    """Read metadata only from an already enabled and loaded Auto-Rig Pro module."""
    enabled = set(bpy.context.preferences.addons.keys())
    for addon in bpy.context.preferences.addons:
        module_name = getattr(addon, "module", "")
        if isinstance(module_name, str) and module_name:
            enabled.add(module_name)
    candidates = {
        name for name in enabled
        if name.casefold() == "auto_rig_pro" or name.casefold().endswith(".auto_rig_pro")
    }
    candidates.update(
        name for name, module in sys.modules.items()
        if module is not None
        and (
            name.casefold() == "auto_rig_pro"
            or name.casefold().endswith(".auto_rig_pro")
            or _extension_directories(module)
        )
    )
    if not candidates:
        fail("addon_not_installed", "Auto-Rig Pro is not enabled in this Blender instance.")
    for name in sorted(candidates, key=lambda item: (item not in enabled, len(item), item)):
        module = sys.modules.get(name)
        metadata = _module_metadata(module) if module else None
        if metadata:
            return {"module": name, **metadata}
    fail("addon_version_unavailable", "Auto-Rig Pro is enabled but its loaded version metadata is unavailable.")


def _operator(request):
    action = request["action"]
    if action not in OPERATORS:
        fail("unsupported_operation", "Auto-Rig Pro action is outside the ForgeMCP allowlist.")
    create_empty = action == "add_limb" and request.get("limb_preset") == EMPTY_PRESET
    identifier, allowed = EMPTY_OPERATOR if create_empty else OPERATORS[action]
    try:
        namespace, name = identifier.split(".")
        op = getattr(getattr(bpy.ops, namespace), name)
        rna = op.get_rna_type()
    except (AttributeError, RuntimeError, KeyError):
        fail("operator_unavailable", "The required Auto-Rig Pro operator is not registered in this Blender session.")
    params = {}
    if create_empty:
        params = {
            "tooltip": "Create the Auto-Rig Pro Empty starter armature.",
            "rig_preset": EMPTY_PRESET,
            "preset_description": "Empty armature to add only the necessary limbs",
        }
    elif action == "add_limb":
        preset = request.get("limb_preset")
        if not isinstance(preset, str) or not LIMB_ID.fullmatch(preset):
            fail("invalid_arguments", "Use an exact bounded Auto-Rig Pro limb preset identifier.")
        prop = rna.properties.get("limbs_presets")
        if prop is None or prop.type != "ENUM":
            fail("operator_schema_changed", "This Auto-Rig Pro version does not expose the expected limb preset enum.")
        available = {item.identifier for item in prop.enum_items}
        if available and preset not in available:
            fail("invalid_enum", "Limb preset is not available in the current Auto-Rig Pro schema.")
        params["limbs_presets"] = preset
    elif action == "match_to_rig":
        params = {key: request.get(key, False) for key in allowed}
        if any(type(value) is not bool for value in params.values()):
            fail("invalid_arguments", "Match-to-rig options require JSON booleans.")
    elif action == "bind_to_rig":
        for key in allowed:
            if rna.properties.get(key) is None:
                fail("operator_schema_changed", "This Auto-Rig Pro version has an unsupported bind operator schema.")
    actual = {p.identifier for p in rna.properties if p.identifier != "rna_type"}
    if actual != allowed:
        fail("operator_schema_changed", "The current Auto-Rig Pro operator schema does not match this request.")
    expected_types = {key: ("STRING" if create_empty else "ENUM") for key in params}
    if action == "match_to_rig":
        expected_types.update({key: "BOOLEAN" for key in allowed})
    if action == "bind_to_rig":
        expected_types = {"binding_error": "BOOLEAN", "binding_time": "FLOAT"}
    for key, expected_type in expected_types.items():
        prop = rna.properties[key]
        if prop.type != expected_type or prop.is_readonly:
            fail("operator_schema_changed", "The Auto-Rig Pro operator parameter type is unsupported.")
    return op, params


def _targets(request):
    scene = bpy.context.scene
    arm_name = request.get("armature_name", "")
    armature = scene.objects.get(arm_name)
    if armature is None or armature.type != "ARMATURE" or armature.data.library or armature.library:
        fail("armature_not_found", "An exact local armature in the active scene is required.")
    meshes = []
    names = request.get("mesh_names", [])
    if not isinstance(names, list) or len(names) > 8 or len({str(n).casefold() for n in names}) != len(names):
        fail("invalid_arguments", "Use up to eight unique exact mesh names.")
    for name in names:
        obj = scene.objects.get(name) if isinstance(name, str) else None
        if obj is None or obj.type != "MESH" or obj.library or obj.data.library:
            fail("mesh_not_found", "Every bind target must be an exact local mesh in the active scene.")
        meshes.append(obj)
    total_vertices = sum(len(mesh.data.vertices) for mesh in meshes)
    total_faces = sum(len(mesh.data.polygons) for mesh in meshes)
    total_edges = sum(len(mesh.data.edges) for mesh in meshes)
    if (total_vertices > MAX_BIND_VERTICES or total_faces > MAX_BIND_FACES
            or total_edges > MAX_BIND_EDGES):
        fail(
            "geometry_limit",
            "Auto-Rig Pro targets are limited to 1,000,000 vertices, 2,000,000 faces, "
            "and 3,000,000 edges total.",
        )
    if request["action"] == "bind_to_rig" and not meshes:
        fail("mesh_not_found", "Binding requires at least one explicit mesh target.")
    if request["action"] != "bind_to_rig" and meshes:
        fail("invalid_arguments", "mesh_names are accepted only for bind_to_rig.")
    if request["action"] == "bind_to_rig" and (
        armature.data.get("has_match_to_rig") is not True
        or armature.data.bones.get("c_pos") is None
    ):
        fail(
            "rig_not_matched",
            "Auto-Rig Pro binding requires a valid ARP rig that completed Match to Rig. Run Match to Rig first.",
        )
    return armature, meshes


def _validate_context():
    if bpy.app.background or bpy.context.window is None:
        fail("headless_unsupported", "Auto-Rig Pro operations require an interactive Blender window.")
    if bpy.context.mode != "OBJECT":
        fail("context_not_supported", "Auto-Rig Pro requests require Object Mode; current mode is preserved.")


@contextmanager
def _operator_context(armature, meshes, *, pin_active=True):
    window = bpy.context.window
    area = next((item for item in window.screen.areas if item.type == "VIEW_3D"), None) if window else None
    region = next((item for item in area.regions if item.type == "WINDOW"), None) if area else None
    if window is None or area is None or region is None:
        fail("viewport_unavailable", "Auto-Rig Pro requires a Blender window with a 3D Viewport area.")
    overrides = {"window": window, "area": area, "region": region}
    # Polling needs a read-only target override. Execution prepares real selection;
    # ARP must be able to change active objects internally when appending/binding.
    if pin_active:
        overrides.update(active_object=armature, object=armature)
    with bpy.context.temp_override(**overrides):
        yield


def _summary(armature, meshes, before_objects):
    new_objects = [obj for obj in bpy.context.scene.objects if obj.name not in before_objects]
    return {
        "armature": armature.name,
        "bone_count": len(armature.data.bones),
        "new_scene_objects": sorted(obj.name for obj in new_objects),
        "new_armatures": [
            {
                "name": obj.name,
                "bone_count": len(obj.data.bones),
                "has_arp_root_control": obj.data.bones.get("c_pos") is not None,
            }
            for obj in new_objects if obj.type == "ARMATURE"
        ],
        "meshes": [{"name": mesh.name, "vertex_groups": len(mesh.vertex_groups),
                    "armature_modifiers": [mod.name for mod in mesh.modifiers if mod.type == "ARMATURE"]}
                   for mesh in meshes],
    }


def _binding_postcondition(mesh, armature):
    armature_modifiers = [mod for mod in mesh.modifiers if mod.type == "ARMATURE"]
    targeted_modifiers = [mod for mod in armature_modifiers if mod.object == armature]
    weighted_vertices = 0
    weight_assignments = 0
    if targeted_modifiers and len(mesh.vertex_groups):
        for vertex in mesh.data.vertices:
            assignment_count = len(vertex.groups)
            weight_assignments += assignment_count
            if assignment_count:
                weighted_vertices += 1
    return {
        "name": mesh.name,
        "vertex_groups": len(mesh.vertex_groups),
        "armature_modifier_count": len(armature_modifiers),
        "targeted_armature_modifier_count": len(targeted_modifiers),
        "weighted_vertices": weighted_vertices,
        "weight_assignments": weight_assignments,
    }


def _update_collection(digest, collection, attribute, count, typecode, stride=1):
    if count <= 0:
        return
    values = array(typecode, [0]) * (count * stride)
    collection.foreach_get(attribute, values)
    digest.update(memoryview(values).cast("B"))


def _target_revision(armature, meshes):
    digest = hashlib.sha256()

    def add(value):
        digest.update(json.dumps(value, sort_keys=True, allow_nan=False,
                                 separators=(",", ":")).encode("utf-8"))
        digest.update(b"\n")

    add(["armature", armature.name,
         [list(row) for row in armature.matrix_world]])
    for bone in armature.data.bones:
        add([bone.name, list(bone.head_local), list(bone.tail_local),
             [list(row) for row in bone.matrix_local],
             bone.parent.name if bone.parent else None, bone.use_deform, bone.use_connect])
    total_vertices = 0
    total_faces = 0
    total_edges = 0
    for mesh in meshes:
        vertex_count = len(mesh.data.vertices)
        face_count = len(mesh.data.polygons)
        edge_count = len(mesh.data.edges)
        total_vertices += vertex_count
        total_faces += face_count
        total_edges += edge_count
        if (total_vertices > MAX_BIND_VERTICES or total_faces > MAX_BIND_FACES
                or total_edges > MAX_BIND_EDGES):
            fail(
                "geometry_limit",
                "Auto-Rig Pro target snapshots are limited to 1,000,000 vertices, "
                "2,000,000 faces, and 3,000,000 edges total.",
            )
        add([mesh.name, [group.name for group in mesh.vertex_groups],
             [[modifier.name, modifier.type,
               modifier.object.name if modifier.type == "ARMATURE" and modifier.object else None]
              for modifier in mesh.modifiers],
             [list(row) for row in mesh.matrix_world],
             vertex_count, edge_count, face_count, len(mesh.data.loops)])
        _update_collection(digest, mesh.data.vertices, "co", vertex_count, "f", 3)
        _update_collection(digest, mesh.data.edges, "vertices", edge_count, "i", 2)
        _update_collection(digest, mesh.data.loops, "vertex_index", len(mesh.data.loops), "i")
        _update_collection(digest, mesh.data.polygons, "loop_start", face_count, "i")
        _update_collection(digest, mesh.data.polygons, "loop_total", face_count, "i")

        if mesh.vertex_groups:
            assignment_counts = array("I")
            assignment_groups = array("I")
            assignment_weights = array("f")
            assignment_total = 0
            for vertex in mesh.data.vertices:
                assignments = vertex.groups
                assignment_total += len(assignments)
                if assignment_total > MAX_BIND_WEIGHT_ASSIGNMENTS:
                    fail("geometry_limit", "Auto-Rig Pro target snapshots exceed 8,000,000 weight assignments.")
                assignment_counts.append(len(assignments))
                for assignment in assignments:
                    assignment_groups.append(assignment.group)
                    assignment_weights.append(assignment.weight)
            digest.update(memoryview(assignment_counts).cast("B"))
            digest.update(memoryview(assignment_groups).cast("B"))
            digest.update(memoryview(assignment_weights).cast("B"))
    return digest.hexdigest()


class AutoRigProAutomation:
    def __init__(self):
        self.previews = {}

    @staticmethod
    def _guard_stage(stage, operation):
        try:
            return operation()
        except RecipeError:
            raise
        except Exception as error:
            fail(
                "autorigpro_compatibility_error",
                f"Auto-Rig Pro preview failed during {stage} ({type(error).__name__}).",
            )

    def validate(self, request):
        if not isinstance(request, dict) or set(request) - {
            "action", "armature_name", "mesh_names", "limb_preset",
            "state_proxy_picker", "state_xmirror", "scale_actions",
        }:
            fail("invalid_arguments", "Unknown Auto-Rig Pro request fields.")
        if request.get("action") not in OPERATORS or not isinstance(request.get("armature_name"), str):
            fail("invalid_arguments", "Specify one allowlisted action and exact armature name.")
        self._guard_stage("context_validation", _validate_context)
        addon = self._guard_stage("add_on_metadata", _addon_info)
        op, params = self._guard_stage("operator_schema", lambda: _operator(request))
        armature, meshes = self._guard_stage("target_lookup", lambda: _targets(request))

        def poll():
            with _operator_context(armature, meshes):
                return op.poll()

        if not self._guard_stage("operator_context_poll", poll):
            fail("context_not_supported", "Auto-Rig Pro reports that this operator cannot run for the named targets.")
        return addon, op, params, armature, meshes

    def preview(self, request):
        request = self._guard_stage(
            "request_normalization",
            lambda: json.loads(json.dumps(request, allow_nan=False)),
        )
        addon, op, params, armature, meshes = self.validate(request)
        now = time.monotonic()
        self.previews = {key: value for key, value in self.previews.items() if value["expires"] > now}
        if len(self.previews) >= 16:
            fail("preview_limit", "Too many pending Auto-Rig Pro previews.")
        preview_id = secrets.token_hex(16)
        parameter_validation = "native_rna_schema"
        create_empty = request["action"] == "add_limb" and request.get("limb_preset") == EMPTY_PRESET
        if request["action"] == "add_limb" and not create_empty:
            def enum_validation():
                enum_property = op.get_rna_type().properties.get("limbs_presets")
                if enum_property is not None and not list(enum_property.enum_items):
                    return "bounded_identifier_only_dynamic_enum_values_not_exposed_by_rna"
                return "native_rna_schema"

            parameter_validation = self._guard_stage("dynamic_enum_metadata", enum_validation)
        target_revision = self._guard_stage("target_revision", lambda: _target_revision(armature, meshes))
        self.previews[preview_id] = {
            "request": request, "scene_id": bpy.context.scene.as_pointer(), "addon": addon,
            "target_revision": target_revision,
            "expires": now + 300,
        }
        return {
            "preview_id": preview_id,
            "expires_in_seconds": 300,
            "scene": bpy.context.scene.name,
            "auto_rig_pro": addon,
            "operation": "create_empty" if create_empty else request["action"],
            "requested_action": request["action"],
            "native_operator": EMPTY_OPERATOR[0] if create_empty else OPERATORS[request["action"]][0],
            "parameters": params,
            "parameter_validation": parameter_validation,
            "targets": ({"context_armature": armature.name, "meshes": []} if create_empty else
                        {"armature": armature.name, "meshes": [obj.name for obj in meshes]}),
            "effects": {
                "add_limb": "Adds Auto-Rig Pro reference limb data/bones to the named armature.",
                "guess_fingers": "Runs the Auto-Rig Pro finger marker guessing operator on the named armature; availability may depend on its optional AI files.",
                "match_to_rig": "Generates the Auto-Rig Pro rig and may add armature objects, controls and collections.",
                "bind_to_rig": "Binds only the explicitly named meshes to the named armature; may add vertex groups/modifiers and change weights.",
            }[request["action"]] if not create_empty else
                "Appends Auto-Rig Pro's Empty starter armature; pass limb_preset='free' for this setup step.",
            "limitations": "One native add-on operator per preview; scene changes are not saved. Auto-Rig Pro internals remain third-party behavior.",
        }
    def apply(self, preview_id, confirmation):
        if not isinstance(preview_id, str) or confirmation != preview_id:
            fail("confirmation_required", "confirmation must equal the reviewed Auto-Rig Pro preview_id.")
        plan = self.previews.pop(preview_id, None)
        if plan is None or plan["expires"] <= time.monotonic():
            fail("preview_not_found", "Auto-Rig Pro preview expired, was consumed, or is not owned by this session.")
        if plan["scene_id"] != bpy.context.scene.as_pointer():
            fail("stale_preview", "The active scene changed after the Auto-Rig Pro preview.")
        addon, op, params, armature, meshes = self.validate(plan["request"])
        if addon != plan["addon"]:
            fail("stale_addon", "Auto-Rig Pro version changed after the preview.")
        if plan["target_revision"] != _target_revision(armature, meshes):
            fail("stale_preview", "The target armature or mesh data changed after the Auto-Rig Pro preview.")
        old_active = bpy.context.view_layer.objects.active
        old_selected = list(bpy.context.selected_objects)
        before_objects = {obj.name for obj in bpy.context.scene.objects}
        before_bone_count = len(armature.data.bones)
        try:
            for obj in old_selected:
                obj.select_set(False)
            for obj in meshes:
                obj.select_set(True)
            armature.select_set(True)
            bpy.context.view_layer.objects.active = armature
            with _operator_context(armature, meshes, pin_active=False):
                if not op.poll():
                    fail("context_not_supported", "Auto-Rig Pro rejected the prepared native context.")
                result = op(**params)
            if "FINISHED" not in result:
                fail("native_execution_failed", "Auto-Rig Pro did not finish the requested operation.")
            request = plan["request"]
            summary = _summary(armature, meshes, before_objects)
            create_empty = request["action"] == "add_limb" and request.get("limb_preset") == EMPTY_PRESET
            if create_empty:
                arp_armatures = [item for item in summary["new_armatures"] if item["has_arp_root_control"]]
                if len(arp_armatures) != 1:
                    fail(
                        "native_postcondition_failed",
                        "Auto-Rig Pro returned FINISHED but did not append exactly one usable Empty starter armature.",
                    )
                summary["armature"] = arp_armatures[0]["name"]
                summary["bone_count"] = arp_armatures[0]["bone_count"]
                summary["created_armature"] = arp_armatures[0]["name"]
            elif request["action"] == "add_limb" and len(armature.data.bones) <= before_bone_count:
                fail(
                    "native_postcondition_failed",
                    "Auto-Rig Pro returned FINISHED but added no bones to the named armature.",
                )
            elif request["action"] == "match_to_rig" and armature.data.get("has_match_to_rig") is not True:
                fail(
                    "native_postcondition_failed",
                    "Auto-Rig Pro returned FINISHED but did not mark the armature as matched to its rig.",
                )
            elif request["action"] == "bind_to_rig":
                binding = [_binding_postcondition(mesh, armature) for mesh in meshes]
                summary["binding"] = binding
                if any(
                    item["vertex_groups"] == 0
                    or item["targeted_armature_modifier_count"] == 0
                    or item["weighted_vertices"] == 0
                    for item in binding
                ):
                    fail(
                        "native_postcondition_failed",
                        "Auto-Rig Pro returned FINISHED without producing vertex weights and an armature modifier for every requested mesh.",
                    )
            return {"state": "completed", "action": "create_empty" if create_empty else request["action"],
                    "requested_action": request["action"],
                    "auto_rig_pro": addon,
                    "result": summary,
                    "blend_saved": False}
        except RecipeError:
            raise
        except Exception:
            fail("native_execution_failed", "Auto-Rig Pro operation failed; inspect the Blender scene before retrying.")
        finally:
            if bpy.context.mode != "OBJECT":
                try:
                    bpy.ops.object.mode_set(mode="OBJECT")
                except RuntimeError:
                    pass
            for obj in bpy.context.selected_objects:
                obj.select_set(False)
            for obj in old_selected:
                if obj.name in bpy.context.scene.objects:
                    obj.select_set(True)
            if old_active and old_active.name in bpy.context.scene.objects:
                bpy.context.view_layer.objects.active = old_active

