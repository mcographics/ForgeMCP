# SPDX-License-Identifier: MIT
"""Bounded, previewed edits of existing Auto-Rig Pro reference bone endpoints.

Routed through creative edit_properties, type=arp_reference_bones. Coordinates
are world-space Blender units. No bone creation, deletion, parenting or Python
execution is accepted by this adapter.
"""

import json
import math
import secrets
import time

import bpy
from mathutils import Vector

from .autorigpro import _addon_info, _operator_context, _target_revision, _validate_context, fail
from .rigging import MAX_RIG_BONES


def vector3(value, label):
    if (not isinstance(value, list) or len(value) != 3
            or any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 10000 for v in value)):
        fail("invalid_arguments", label + " must contain three finite coordinates within 10000 units.")
    return Vector(value)


class ARPReferenceEditor:
    def __init__(self):
        self.previews = {}

    def validate(self, request):
        _validate_context()
        if request.get("action") != "edit_properties" or request.get("type") != "arp_reference_bones":
            fail("unsupported_operation", "Use the bounded ARP reference edit operation.")
        if request.get("properties") or request.get("nodes") or request.get("links") or request.get("keyframes"):
            fail("invalid_arguments", "Reference editing accepts only the target and bones parameters.")
        target = request.get("target", {})
        if (not isinstance(target, dict) or target.get("kind") != "object"
                or target.get("component") or target.get("socket")):
            fail("invalid_arguments", "Name the exact local ARP armature object.")
        rig = bpy.context.scene.objects.get(target.get("name", ""))
        if (rig is None or rig.type != "ARMATURE" or rig.library or rig.data.library
                or rig.data.bones.get("c_pos") is None or len(rig.data.bones) > MAX_RIG_BONES):
            fail("armature_not_found", f"A local Auto-Rig Pro armature with at most {MAX_RIG_BONES} bones is required.")
        params = request.get("parameters", {})
        if not isinstance(params, dict) or set(params) != {"bones"}:
            fail("invalid_arguments", "Reference parameters must contain only bones.")
        edits = params["bones"]
        if not isinstance(edits, list) or not 1 <= len(edits) <= 64:
            fail("invalid_arguments", "Edit between one and 64 existing reference bones.")
        planned = {}
        for item in edits:
            if not isinstance(item, dict) or set(item) - {"name", "head", "tail", "roll", "roll_axis"}:
                fail("invalid_arguments", "Unknown reference bone fields.")
            name = item.get("name")
            bone = rig.data.bones.get(name) if isinstance(name, str) else None
            if bone is None or "_ref" not in name or name in planned:
                fail("invalid_arguments", "Use unique existing ARP reference bone names.")
            head, tail = vector3(item.get("head"), "head"), vector3(item.get("tail"), "tail")
            if (tail - head).length < 0.000001:
                fail("invalid_arguments", "Reference bones must have nonzero length.")
            if "roll" in item and "roll_axis" in item:
                fail("invalid_arguments", "Specify roll or roll_axis, not both.")
            if "roll" in item:
                roll = item["roll"]
                if type(roll) not in (int, float) or not math.isfinite(roll) or abs(roll) > 2 * math.pi:
                    fail("invalid_arguments", "Roll must be a finite angle within plus or minus 2 pi.")
            if "roll_axis" in item:
                axis = vector3(item["roll_axis"], "roll_axis")
                if axis.length < 0.000001 or (tail - head).normalized().cross(axis.normalized()).length < 0.0001:
                    fail("invalid_arguments", "The roll axis must not be zero or parallel to the bone.")
            planned[name] = (head, tail)
        for bone in rig.data.bones:
            if bone.use_connect and bone.parent and (bone.name in planned or bone.parent.name in planned):
                head = planned[bone.name][0] if bone.name in planned else rig.matrix_world @ bone.head_local
                tail = planned[bone.parent.name][1] if bone.parent.name in planned else rig.matrix_world @ bone.parent.tail_local
                if (head - tail).length > 0.00001:
                    fail("connected_bone_mismatch", "Connected reference heads must equal their parent tails: " + bone.name)
        return rig, edits

    def preview(self, request):
        request = json.loads(json.dumps(request, allow_nan=False))
        rig, edits = self.validate(request)
        now = time.monotonic()
        self.previews = {key: p for key, p in self.previews.items() if p["expires"] > now}
        if len(self.previews) >= 16:
            fail("preview_limit", "Too many pending reference edits.")
        preview_id = "arpref_" + secrets.token_hex(16)
        self.previews[preview_id] = {
            "request": request, "scene": bpy.context.scene.as_pointer(),
            "revision": _target_revision(rig, []), "addon": _addon_info(), "expires": now + 600,
        }
        return {
            "preview_id": preview_id, "expires_in_seconds": 600,
            "operation": "edit_arp_reference_bones", "armature": rig.name,
            "coordinates": "world_space_blender_units", "changes": edits,
            "effects": "Moves only the named reference bones and requires Match to Rig again.",
            "blend_saved": False,
        }

    def apply(self, preview_id, confirmation):
        if confirmation != preview_id:
            fail("confirmation_required", "Confirmation must equal the reviewed reference preview.")
        plan = self.previews.pop(preview_id, None)
        if plan is None or plan["expires"] <= time.monotonic():
            fail("preview_not_found", "Reference preview expired or was consumed.")
        rig, edits = self.validate(plan["request"])
        if (plan["scene"] != bpy.context.scene.as_pointer() or plan["addon"] != _addon_info()
                or plan["revision"] != _target_revision(rig, [])):
            fail("stale_preview", "The ARP reference rig changed after preview.")
        old_active = bpy.context.view_layer.objects.active
        old_selected = list(bpy.context.selected_objects)
        saved = []
        old_match = rig.data.get("has_match_to_rig")
        try:
            for obj in old_selected:
                obj.select_set(False)
            rig.select_set(True)
            bpy.context.view_layer.objects.active = rig
            with _operator_context(rig, [], pin_active=False):
                bpy.ops.object.mode_set(mode="EDIT")
                saved = [(b.name, b.head.copy(), b.tail.copy(), b.roll, b.use_connect) for b in rig.data.edit_bones]
                inverse = rig.matrix_world.inverted()
                for item in edits:
                    rig.data.edit_bones[item["name"]].use_connect = False
                for item in edits:
                    bone = rig.data.edit_bones[item["name"]]
                    bone.head = inverse @ Vector(item["head"])
                    bone.tail = inverse @ Vector(item["tail"])
                    if "roll" in item:
                        bone.roll = item["roll"]
                    elif "roll_axis" in item:
                        bone.align_roll(inverse.to_3x3() @ Vector(item["roll_axis"]))
                for name, _, _, _, connected in saved:
                    rig.data.edit_bones[name].use_connect = connected
                bpy.ops.object.mode_set(mode="OBJECT")
                for item in edits:
                    bone = rig.data.bones[item["name"]]
                    if ((rig.matrix_world @ bone.head_local - Vector(item["head"])).length > 0.00001
                            or (rig.matrix_world @ bone.tail_local - Vector(item["tail"])).length > 0.00001):
                        raise RuntimeError("Reference endpoint read-back did not match")
                rig.data["has_match_to_rig"] = False
            return {"state": "completed", "operation": "edit_arp_reference_bones", "armature": rig.name,
                    "edited_bones": [item["name"] for item in edits], "match_to_rig_required": True,
                    "blend_saved": False}
        except Exception as error:
            restored = False
            if saved:
                try:
                    with _operator_context(rig, [], pin_active=False):
                        bpy.context.view_layer.objects.active = rig
                        bpy.ops.object.mode_set(mode="EDIT")
                        for bone in rig.data.edit_bones:
                            bone.use_connect = False
                        for name, head, tail, roll, _ in saved:
                            bone = rig.data.edit_bones[name]
                            bone.head, bone.tail, bone.roll = head, tail, roll
                        for name, _, _, _, connected in saved:
                            rig.data.edit_bones[name].use_connect = connected
                        bpy.ops.object.mode_set(mode="OBJECT")
                    if old_match is None:
                        rig.data.pop("has_match_to_rig", None)
                    else:
                        rig.data["has_match_to_rig"] = old_match
                    restored = True
                except Exception:
                    pass
            fail("reference_edit_failed", "Reference edit failed (" + type(error).__name__ + "); restored=" + str(restored))
        finally:
            if bpy.context.mode != "OBJECT":
                try:
                    bpy.ops.object.mode_set(mode="OBJECT")
                except RuntimeError:
                    pass
            for obj in list(bpy.context.selected_objects):
                obj.select_set(False)
            for obj in old_selected:
                if obj.name in bpy.context.scene.objects:
                    obj.select_set(True)
            if old_active and old_active.name in bpy.context.scene.objects:
                bpy.context.view_layer.objects.active = old_active
