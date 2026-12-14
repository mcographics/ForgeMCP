# SPDX-License-Identifier: MIT
"""Bounded read-only inspection of mesh character animation dependencies."""

import bpy

from .automation import RecipeError

MAX_SHAPE_KEYS = 4_096
MAX_DRIVERS = 8_192
MAX_NLA_TRACKS = 512
MAX_ACTIONS = 4_096
MAX_NLA_STRIPS_PER_TRACK = 256
MAX_SHAPE_KEY_PAGE = 256
MAX_DRIVER_PAGE = 128
MAX_NLA_PAGE = 64
MAX_ACTION_PAGE = 256
MAX_EVALUATED_SOURCE_VERTICES = 100_000
MAX_EVALUATED_MODIFIERS = 32
SAFE_EVALUATED_MODIFIERS = frozenset({
    "ARMATURE", "MESH_CACHE", "LATTICE", "SIMPLE_DEFORM", "CORRECTIVE_SMOOTH",
    "SMOOTH", "LAPLACIANSMOOTH", "DISPLACE", "SHRINKWRAP", "HOOK",
    "SURFACE_DEFORM", "WARP", "WAVE", "WEIGHTED_NORMAL", "NORMAL_EDIT",
    "DATA_TRANSFER", "CAST", "CURVE", "UV_WARP", "VERTEX_WEIGHT_EDIT",
    "VERTEX_WEIGHT_MIX", "VERTEX_WEIGHT_PROXIMITY",
})


def _fail(code, message):
    raise RecipeError(code, message)


def _name(value, label):
    if not isinstance(value, str) or not value or len(value) > 256 or "\x00" in value:
        _fail("invalid_arguments", f"{label} must be an exact object name up to 256 characters.")


def _page(values, start, count, max_count, label):
    if type(start) is not int or type(count) is not int or start < 0 or not 1 <= count <= max_count:
        _fail("invalid_arguments", f"{label} page is outside the supported bounds.")
    if start > len(values):
        _fail("invalid_arguments", f"{label} start must not exceed the available total.")
    items = values[start:start + count]
    next_start = start + len(items) if start + len(items) < len(values) else None
    return items, next_start


def _owner_ids(obj):
    owners = [("object", obj)]
    if obj.data is not None:
        owners.append(("data", obj.data))
    if obj.type == "MESH" and obj.data.shape_keys is not None:
        owners.append(("shape_keys", obj.data.shape_keys))
    unique = []
    seen = set()
    for kind, owner in owners:
        pointer = owner.as_pointer()
        if pointer not in seen:
            seen.add(pointer)
            unique.append((kind, owner))
    return unique


def _driver_info(kind, owner, driver):
    variables = []
    for variable in list(driver.driver.variables)[:32]:
        targets = []
        for target in list(variable.targets)[:4]:
            target_id = getattr(target, "id", None)
            targets.append({
                "id_type": getattr(target, "id_type", ""),
                "id_name": target_id.name if target_id else None,
                "data_path": getattr(target, "data_path", ""),
                "bone_target": getattr(target, "bone_target", ""),
                "transform_type": getattr(target, "transform_type", ""),
                "transform_space": getattr(target, "transform_space", ""),
                "rotation_mode": getattr(target, "rotation_mode", ""),
            })
        variables.append({
            "name": variable.name,
            "type": variable.type,
            "targets": targets,
            "targets_truncated": len(variable.targets) > len(targets),
        })
    return {
        "owner": kind,
        "owner_name": owner.name,
        "data_path": driver.data_path,
        "array_index": driver.array_index,
        "mute": bool(driver.mute),
        "type": driver.driver.type,
        "expression": driver.driver.expression[:512] if driver.driver.type == "SCRIPTED" else "",
        "variables": variables,
        "variables_truncated": len(driver.driver.variables) > len(variables),
    }


def _action_info(action):
    if action is None:
        return None
    frame_range = getattr(action, "frame_range", (0.0, 0.0))
    return {
        "name": action.name,
        "frame_start": float(frame_range[0]),
        "frame_end": float(frame_range[1]),
        "users": action.users,
        "library_linked": bool(action.library),
    }


def _nla_info(kind, owner, track):
    strips = []
    all_strips = list(track.strips)
    if len(all_strips) > MAX_NLA_STRIPS_PER_TRACK:
        _fail("operation_too_large", f"An NLA track exceeds {MAX_NLA_STRIPS_PER_TRACK} strips.")
    for strip in all_strips:
        strips.append({
            "name": strip.name,
            "action": strip.action.name if strip.action else None,
            "frame_start": float(strip.frame_start),
            "frame_end": float(strip.frame_end),
            "action_frame_start": float(strip.action_frame_start),
            "action_frame_end": float(strip.action_frame_end),
            "scale": float(strip.scale),
            "repeat": float(strip.repeat),
            "influence": float(strip.influence),
            "blend_type": strip.blend_type,
            "extrapolation": strip.extrapolation,
            "mute": bool(strip.mute),
            "use_reverse": bool(strip.use_reverse),
        })
    return {
        "owner": kind,
        "owner_name": owner.name,
        "name": track.name,
        "mute": bool(track.mute),
        "is_solo": bool(track.is_solo),
        "lock": bool(track.lock),
        "strips": strips,
    }


def _visibility(obj):
    try:
        hidden_current_layer = bool(obj.hide_get())
    except (RuntimeError, TypeError):
        hidden_current_layer = None
    try:
        visible_current_layer = bool(obj.visible_get())
    except (RuntimeError, TypeError):
        visible_current_layer = None
    return {
        "hide_viewport": bool(obj.hide_viewport),
        "hide_render": bool(obj.hide_render),
        "hide_select": bool(obj.hide_select),
        "hidden_current_view_layer": hidden_current_layer,
        "visible_current_view_layer": visible_current_layer,
        "collections": [
            {"name": collection.name, "hide_viewport": bool(collection.hide_viewport),
             "hide_render": bool(collection.hide_render)}
            for collection in list(obj.users_collection)[:64]
        ],
        "collections_truncated": len(obj.users_collection) > 64,
    }


def _evaluated_mesh_stats(obj):
    if obj.type != "MESH":
        return {"status": "not_applicable", "reason": "Evaluated mesh statistics require a mesh object."}
    if len(obj.data.vertices) > MAX_EVALUATED_SOURCE_VERTICES:
        return {"status": "not_run", "reason": "Source mesh exceeds the 100000-vertex evaluation bound."}
    if len(obj.modifiers) > MAX_EVALUATED_MODIFIERS:
        return {"status": "not_run", "reason": "Modifier stack exceeds the 32-modifier evaluation bound."}
    unsupported = [modifier.type for modifier in obj.modifiers
                   if modifier.type not in SAFE_EVALUATED_MODIFIERS]
    if unsupported:
        return {
            "status": "not_run",
            "reason": "A topology-generating or simulation modifier is present; bounded evaluated output cannot be guaranteed.",
            "unsupported_modifiers": unsupported,
        }
    try:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.data
        if mesh is None or not hasattr(mesh, "vertices"):
            return {"status": "not_available", "reason": "Dependency graph did not return evaluated mesh data."}
        return {
            "status": "complete",
            "source": {"vertices": len(obj.data.vertices), "edges": len(obj.data.edges), "polygons": len(obj.data.polygons)},
            "evaluated": {"vertices": len(mesh.vertices), "edges": len(mesh.edges), "polygons": len(mesh.polygons)},
            "modifier_count": len(obj.modifiers),
        }
    except (RuntimeError, ReferenceError, TypeError) as exc:
        return {"status": "failed", "reason": str(exc)[:256]}


def inspect_character(
    name,
    shape_key_start=0,
    shape_key_count=128,
    driver_start=0,
    driver_count=64,
    nla_track_start=0,
    nla_track_count=64,
    action_start=0,
    action_count=128,
    include_visibility=True,
    include_evaluated=False,
):
    """Inspect shape keys, driven properties, Actions, NLA and visibility without edits."""
    _name(name, "object name")
    obj = bpy.context.scene.objects.get(name) if bpy.context.scene else None
    if obj is None:
        _fail("object_not_found", "Named character object was not found in the active scene.")

    key_data = obj.data.shape_keys if obj.type == "MESH" else None
    shape_keys = list(key_data.key_blocks) if key_data else []
    if len(shape_keys) > MAX_SHAPE_KEYS:
        _fail("operation_too_large", f"Shape key inventory exceeds {MAX_SHAPE_KEYS} entries.")
    key_page, next_key = _page(shape_keys, shape_key_start, shape_key_count, MAX_SHAPE_KEY_PAGE, "Shape key")
    shape_key_entries = [{
        "name": key.name,
        "value": float(key.value),
        "slider_min": float(key.slider_min),
        "slider_max": float(key.slider_max),
        "mute": bool(key.mute),
        "vertex_group": key.vertex_group,
        "relative_key": key.relative_key.name if key.relative_key else None,
        "frame": float(key.frame),
    } for key in key_page]

    owners = _owner_ids(obj)
    actions = []
    all_drivers = []
    all_tracks = []
    for kind, owner in owners:
        animation = getattr(owner, "animation_data", None)
        if animation is None:
            continue
        action = _action_info(animation.action)
        if action is not None:
            actions.append({"owner": kind, "owner_name": owner.name, **action})
        for driver in animation.drivers:
            all_drivers.append(_driver_info(kind, owner, driver))
        all_tracks.extend(_nla_info(kind, owner, track) for track in animation.nla_tracks)
    if len(all_drivers) > MAX_DRIVERS:
        _fail("operation_too_large", f"Driver inventory exceeds {MAX_DRIVERS} entries.")
    if len(all_tracks) > MAX_NLA_TRACKS:
        _fail("operation_too_large", f"NLA track inventory exceeds {MAX_NLA_TRACKS} entries.")
    driver_page, next_driver = _page(all_drivers, driver_start, driver_count, MAX_DRIVER_PAGE, "Driver")
    nla_page, next_nla = _page(all_tracks, nla_track_start, nla_track_count, MAX_NLA_PAGE, "NLA")
    all_actions = sorted(bpy.data.actions, key=lambda action: action.name.casefold())
    if len(all_actions) > MAX_ACTIONS:
        _fail("operation_too_large", f"Action inventory exceeds {MAX_ACTIONS} entries.")
    action_page, next_action = _page(all_actions, action_start, action_count, MAX_ACTION_PAGE, "Action")

    result = {
        "name": obj.name,
        "type": obj.type,
        "data_name": obj.data.name if obj.data else None,
        "shape_keys": {
            "total": len(shape_keys), "start": shape_key_start, "items": shape_key_entries,
            "truncated": next_key is not None, "next_start": next_key,
        },
        "drivers": {
            "total": len(all_drivers), "start": driver_start, "items": driver_page,
            "truncated": next_driver is not None, "next_start": next_driver,
        },
        "active_actions": actions,
        "action_inventory": {
            "total": len(all_actions), "start": action_start,
            "items": [{"name": action.name, **_action_info(action)} for action in action_page],
            "truncated": next_action is not None, "next_start": next_action,
        },
        "nla_tracks": {
            "total": len(all_tracks), "start": nla_track_start, "items": nla_page,
            "truncated": next_nla is not None, "next_start": next_nla,
        },
    }
    if include_visibility:
        result["visibility"] = _visibility(obj)
    if include_evaluated:
        result["evaluated_mesh"] = _evaluated_mesh_stats(obj)
    return result
