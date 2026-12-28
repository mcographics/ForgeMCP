"""Bounded, one-time Tanya photo-studio builder."""

from __future__ import annotations

import hashlib
import math
import secrets
import time
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector, Matrix

from .automation import RecipeError

ROOT_NAME = "TANYA — PHOTO STUDIO"
CAMERA_COLLECTION = "CAMERAS"
LIGHT_COLLECTION = "LIGHTS"
SET_COLLECTION = "SET"
CONTROL_COLLECTION = "TARGETS"
BODY_NAME = "Genesis 8.1 Female Mesh"
PLAYBACK_NAME = "Tanya Playback - Genesis 8.1 Female Mesh"
FULL_POINTS = 2_938_770
POINT_GROUP = "Tanya Photo Studio Render Density"
DENSITY_MODIFIER = "Tanya Photo Studio Render Density"
WORK_PREFIX = "Tanya_PhotoStudio_Working_"
FINAL_FILE_NAME = "Tanya_Photo_Studio.blend"
STAGED_FILE_NAME = "Tanya_PhotoStudio_Staged_20261215.blend"
CAMERA_NAMES = {
    "CAM_" + label.replace(" ", "_")
    for label in (
        "Full Body — Front", "Full Body — Three Quarter", "Full Body — Side",
        "Full Body — Rear", "Upper Body", "Portrait", "Facial Close-Up",
        "Walking Animation",
    )
}


def require(condition, message, code="photo_studio_invalid"):
    if not condition:
        raise RecipeError(code, message)


def _working_context(require_unbuilt=True):
    scene = bpy.context.scene
    path = Path(bpy.data.filepath)
    require(
        bpy.app.background
        and scene is not None
        and scene.name == "Tanya Editing"
        and (
            path.stem.startswith(WORK_PREFIX)
            or path.name in {FINAL_FILE_NAME, STAGED_FILE_NAME}
        )
        and path.is_file()
        and bpy.context.mode == "OBJECT",
        "Studio setup requires the isolated Tanya_PhotoStudio_Working_ copy in Object Mode.",
    )
    backup_candidates = tuple(path.parent.glob("Tanya_Photo_Studio_Backup_*.blend"))
    require(backup_candidates, "Verified source backup is missing.")
    require(
        not (bpy.context.screen and bpy.context.screen.is_animation_playing),
        "Pause animation playback before studio setup.",
    )
    body = scene.objects.get(BODY_NAME)
    playback = scene.objects.get(PLAYBACK_NAME)
    rig = scene.objects.get("Genesis 8.1 Female")
    controls = scene.objects.get("Genesis 8.1 Female - IK Controls")
    require(body and playback and rig and controls, "Tanya mesh, playback mesh, or DAZ rig is missing.")
    require(body.type == playback.type == "MESH" and rig.type == controls.type == "ARMATURE",
            "Tanya object types differ from the reviewed Genesis setup.")
    require(len(body.data.vertices) == len(playback.data.vertices) == 16_556,
            "Genesis topology does not match the reviewed Tanya mesh.")
    require(controls.get("tanya_ik_source") == rig.name,
            "Genesis DAZ control-rig link is missing.")
    if require_unbuilt:
        require(not bpy.data.collections.get(ROOT_NAME), "The photo studio already exists.")
        require(not any(m.name == DENSITY_MODIFIER for o in (body, playback) for m in o.modifiers),
                "Photo render density modifier already exists.")
    else:
        require(bpy.data.collections.get(ROOT_NAME), "Build the photo studio before configuring it.")
        require(all(o.modifiers.get(DENSITY_MODIFIER) for o in (body, playback)),
                "Photo render density modifiers are incomplete.")
    return scene, body, playback, rig, controls


def _signature():
    scene, body, playback, rig, controls = _working_context(
        require_unbuilt=not bool(bpy.data.collections.get(ROOT_NAME))
    )
    def mod_state(obj):
        return [(m.name, m.type, bool(m.show_render), bool(m.show_viewport),
                 m.node_group.name if m.type == "NODES" and m.node_group else "")
                for m in obj.modifiers]
    state = {
        "file": str(Path(bpy.data.filepath).resolve()),
        "frame": int(scene.frame_current),
        "camera": scene.camera.name if scene.camera else "",
        "engine": scene.render.engine,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "body_hide_render": bool(body.hide_render),
        "playback_hide_render": bool(playback.hide_render),
        "range": [int(scene.frame_start), int(scene.frame_end)],
        "objects": sorted((o.name, o.type) for o in scene.objects),
        "body_modifiers": mod_state(body),
        "playback_modifiers": mod_state(playback),
        "body_matrix": [list(row) for row in body.matrix_world],
        "rig_action": rig.animation_data.action.name if rig.animation_data and rig.animation_data.action else "",
        "control_action": controls.animation_data.action.name if controls.animation_data and controls.animation_data.action else "",
        "sample_vertices": {
            o.name: len(o.data.vertices) if o.type == "MESH" and o.data else 0
            for o in scene.objects
            if o.name in {"Tanya Point Samples - Original", "Tanya Face Microdots Cache Original"}
        },
    }
    return hashlib.sha256(repr(state).encode("utf-8")).hexdigest()


def _evaluated_bounds(body):
    scene = bpy.context.scene
    view_layer = bpy.context.view_layer
    prior_hide_viewport = bool(body.hide_viewport)
    try:
        prior_hide_set = bool(body.hide_get(view_layer=view_layer))
    except (RuntimeError, TypeError):
        prior_hide_set = False
    try:
        # Tanya's editable source can be hidden in the viewport while its cached
        # point representation is shown. Temporarily expose only the source for
        # depsgraph evaluation and restore the exact viewport flags immediately.
        body.hide_viewport = False
        if prior_hide_set:
            body.hide_set(False, view_layer=view_layer)
        view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = body.evaluated_get(depsgraph)
        matrix = evaluated.matrix_world.copy()
        local = np.asarray([tuple(corner) for corner in evaluated.bound_box], dtype=np.float64)
        require(local.shape == (8, 3) and np.isfinite(local).all(),
                "Tanya's evaluated bounds are unavailable.")
        world = (
            np.asarray(matrix.to_3x3(), dtype=np.float64) @ local.T
        ).T + np.asarray(matrix.translation, dtype=np.float64)
        lo = world.min(axis=0)
        hi = world.max(axis=0)
        require(np.all(hi - lo > (0.15, 0.15, 0.5)),
                f"Evaluated Tanya bounds are degenerate: {(hi - lo).tolist()}.")
    finally:
        body.hide_viewport = prior_hide_viewport
        if prior_hide_set:
            body.hide_set(True, view_layer=view_layer)
        view_layer.update()
    return tuple(float(v) for v in lo), tuple(float(v) for v in hi)


def preview(request):
    if not isinstance(request, dict) or not isinstance(request.get("action"), str):
        raise RecipeError("invalid_arguments", "Choose the bounded build or configure operation.")
    if request["action"] == "build":
        if request != {"action": "build"}:
            raise RecipeError("invalid_arguments", "The build request accepts only action=build.")
        scene, body, playback, rig, controls = _working_context()
    elif request["action"] == "configure":
        allowed = {
            "action", "camera", "point_density", "resolution", "engine", "source", "solid_blue",
            "frame", "pose", "lighting_intensity", "background_color", "cycles_samples",
        }
        if set(request) - allowed:
            raise RecipeError("invalid_arguments", "Unknown photo-studio configuration field.")
        scene, body, playback, rig, controls = _working_context(require_unbuilt=False)
        require(type(request.get("solid_blue", False)) is bool, "Expected a boolean material option.")
        if request.get("solid_blue"):
            _blue_target(body)
        if request.get("camera") is not None and request["camera"] not in CAMERA_NAMES:
            raise RecipeError("invalid_arguments", "Choose one of the eight built-in Tanya studio cameras.")
        if request.get("point_density") not in (None, "preview", "full"):
            raise RecipeError("invalid_arguments", "Point density must be preview or full.")
        if request.get("resolution") not in (
            None, "landscape_preview", "landscape", "portrait", "portrait_4k"
        ):
            raise RecipeError("invalid_arguments", "Choose a supported studio resolution.")
        if request.get("engine") not in (None, "eevee", "cycles"):
            raise RecipeError("invalid_arguments", "Render engine must be eevee or cycles.")
        cycles_samples = request.get("cycles_samples")
        if cycles_samples is not None and (
            type(cycles_samples) is not int or not 1 <= cycles_samples <= 4096
        ):
            raise RecipeError("invalid_arguments", "Cycles samples must be between 1 and 4096.")
        if request.get("source") not in (None, "auto", "original", "cached"):
            raise RecipeError("invalid_arguments", "Character source must be auto, original, or cached.")
        if request.get("frame") is not None and (
            type(request["frame"]) is not int or not scene.frame_start <= request["frame"] <= scene.frame_end
        ):
            raise RecipeError("invalid_arguments", "Render frame must be within Tanya's existing animation range.")
        if request.get("pose", "current") not in ("current", "ik_hand_lift"):
            raise RecipeError("invalid_arguments", "Pose must be current or ik_hand_lift.")
        intensity = request.get("lighting_intensity")
        if intensity is not None and (
            type(intensity) not in (int, float) or not math.isfinite(intensity) or not 0.0 <= intensity <= 4.0
        ):
            raise RecipeError("invalid_arguments", "Lighting intensity must be within 0–4.")
        color = request.get("background_color")
        if color is not None and (
            not isinstance(color, list) or len(color) != 3
            or any(type(value) not in (int, float) or not math.isfinite(value) or not 0.0 <= value <= 1.0 for value in color)
        ):
            raise RecipeError("invalid_arguments", "Background color requires three finite RGB values in 0–1.")
        if request.get("pose") == "ik_hand_lift":
            require(not bool(rig.get("tanya_ik_enabled", False)),
                    "The isolated IK test requires Original mode so it can enter DAZ control mode cleanly.")
    else:
        raise RecipeError("invalid_arguments", "Choose the bounded build or configure operation.")
    if request["action"] == "configure":
        settings = getattr(scene, "tanya_photo_studio", None)
        require(settings is not None, "Enable Tanya Workspace before configuring the studio.")
        return {
            "plan": {
                "source_file": bpy.data.filepath,
                "scene": scene.name,
                "action": "configure",
                "point_emission_rgba": list(body.color) if request.get("solid_blue") else None,
                "camera": request.get("camera", scene.camera.name if scene.camera else None),
                "point_density": request.get("point_density", settings.point_density.lower()),
                "resolution": request.get("resolution", settings.resolution.lower()),
                "engine": request.get("engine", settings.engine.lower()),
                "cycles_samples": request.get("cycles_samples", scene.cycles.samples),
                "source": request.get("source", "auto"),
                "frame": request.get("frame", scene.frame_current),
                "pose": request.get("pose", "current"),
                "lighting_intensity": request.get("lighting_intensity", settings.lighting_intensity),
                "background_color": request.get("background_color", list(settings.background_color)),
                "preserved": [BODY_NAME, PLAYBACK_NAME, "Genesis 8.1 Female", "Genesis 8.1 Female - IK Controls"],
            },
            "signature": _signature(),
        }
    lo, hi = _evaluated_bounds(body)
    span = [hi[i] - lo[i] for i in range(3)]
    center = [(lo[i] + hi[i]) * 0.5 for i in range(3)]
    plan = {
        "source_file": bpy.data.filepath,
        "backup_present": True,
        "scene": scene.name,
        "frame": scene.frame_current,
        "bounds_world_min": list(lo),
        "bounds_world_max": list(hi),
        "bounds_world_size": span,
        "studio_root": ROOT_NAME,
        "collections": [CAMERA_COLLECTION, LIGHT_COLLECTION, SET_COLLECTION, CONTROL_COLLECTION],
        "cameras": [
            "Full Body — Front", "Full Body — Three Quarter", "Full Body — Side",
            "Full Body — Rear", "Upper Body", "Portrait", "Facial Close-Up",
            "Walking Animation",
        ],
        "lights": ["Key", "Fill", "Left Rim", "Right Rim", "Overhead", "Background"],
        "render_density": {"full_points": FULL_POINTS, "preview_points": 1_000_000},
        "preserved": {
            "body_vertices": len(body.data.vertices),
            "playback_vertices": len(playback.data.vertices),
            "genesis_bones": len(rig.data.bones),
            "control_bones": len(controls.data.bones),
            "body_modifiers": [m.name for m in body.modifiers],
            "playback_modifiers": [m.name for m in playback.modifiers],
        },
    }
    return {"plan": plan, "signature": _signature()}


def _collection(parent, name):
    item = bpy.data.collections.new(name)
    parent.children.link(item)
    item["tanya_photo_studio_owner"] = "ForgeMCP"
    return item


def _link_exclusively(obj, collection):
    for current in tuple(obj.users_collection):
        current.objects.unlink(obj)
    collection.objects.link(obj)
    obj["tanya_photo_studio_owner"] = "ForgeMCP"


def _point_density_group():
    group = bpy.data.node_groups.new(POINT_GROUP, "GeometryNodeTree")
    group["tanya_photo_studio_owner"] = "ForgeMCP"
    group["tanya_photo_studio_role"] = "render_density"
    group.is_modifier = True
    group.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    density = group.interface.new_socket(
        name="Render Points", in_out="INPUT", socket_type="NodeSocketInt"
    )
    density.default_value = FULL_POINTS
    density.min_value = 1
    density.max_value = FULL_POINTS
    group.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes = group.nodes
    links = group.links
    source = nodes.new("NodeGroupInput")
    source.location = (-600, 80)
    output = nodes.new("NodeGroupOutput")
    output.location = (500, 80)
    index = nodes.new("GeometryNodeInputIndex")
    index.location = (-600, -180)
    compare = nodes.new("ShaderNodeMath")
    compare.operation = "GREATER_THAN"
    compare.location = (20, -100)
    threshold = nodes.new("ShaderNodeMath")
    threshold.operation = "SUBTRACT"
    threshold.location = (-180, -100)
    threshold.inputs[1].default_value = 1.0
    links.new(source.outputs[density.identifier], threshold.inputs[0])
    links.new(index.outputs["Index"], compare.inputs[0])
    links.new(threshold.outputs[0], compare.inputs[1])
    delete = nodes.new("GeometryNodeDeleteGeometry")
    delete.domain = "POINT"
    delete.mode = "ALL"
    delete.location = (260, 80)
    links.new(source.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(compare.outputs[0], delete.inputs["Selection"])
    links.new(delete.outputs["Geometry"], output.inputs["Geometry"])
    return group, density.identifier


def _add_density_modifier(obj, group, socket_identifier):
    modifier = obj.modifiers.new(DENSITY_MODIFIER, "NODES")
    modifier.node_group = group
    modifier.show_viewport = False
    modifier.show_render = True
    _set_modifier_input(modifier, socket_identifier, FULL_POINTS)
    return modifier


def _set_modifier_input(modifier, identifier, value):
    properties = getattr(modifier, "properties", None)
    inputs = getattr(properties, "inputs", None) if properties is not None else None
    prop = getattr(inputs, identifier, None) if inputs is not None else None
    if prop is not None and hasattr(prop, "value"):
        prop.value = value
    else:
        modifier[identifier] = value


def _get_modifier_input(modifier, identifier):
    properties = getattr(modifier, "properties", None)
    inputs = getattr(properties, "inputs", None) if properties is not None else None
    prop = getattr(inputs, identifier, None) if inputs is not None else None
    if prop is not None and hasattr(prop, "value"):
        return prop.value
    return modifier.get(identifier)


def _aim(obj, target):
    constraint = obj.constraints.new("TRACK_TO")
    constraint.name = "Photo Studio Aim"
    constraint.target = target
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"


def _target(collection, name, location, display_size):
    obj = bpy.data.objects.new(name, None)
    collection.objects.link(obj)
    obj.empty_display_type = "SPHERE"
    obj.empty_display_size = display_size
    obj.show_in_front = True
    obj.hide_render = True
    obj.location = location
    obj["tanya_photo_studio_owner"] = "ForgeMCP"
    return obj


def _camera(collection, control_collection, label, location, aim, lens, framing, sensor_fit="AUTO"):
    data = bpy.data.cameras.new("CAM_" + label.replace(" ", "_"))
    data.lens = lens
    data.sensor_width = 36.0
    data.sensor_height = 24.0
    data.sensor_fit = sensor_fit
    data.clip_start = 0.01
    data.clip_end = 500.0
    data.dof.use_dof = False
    obj = bpy.data.objects.new("CAM_" + label.replace(" ", "_"), data)
    collection.objects.link(obj)
    obj.location = location
    obj["tanya_photo_studio_owner"] = "ForgeMCP"
    target = _target(control_collection, "TARGET_" + label.replace(" ", "_"), aim, max(0.04, framing[2] * 0.04))
    direction = Vector(aim) - Vector(location)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    _aim(obj, target)
    obj["tanya_photo_studio_framing"] = list(framing)
    return obj


def _area_light(collection, control_collection, label, location, aim, power, size, color):
    data = bpy.data.lights.new("LGT_" + label.replace(" ", "_"), "AREA")
    data.energy = power
    data.shape = "RECTANGLE"
    data.size = size
    data.size_y = size * 0.68
    data.color = color
    data.use_shadow = True
    obj = bpy.data.objects.new("LGT_" + label.replace(" ", "_"), data)
    collection.objects.link(obj)
    obj.location = location
    obj["tanya_photo_studio_owner"] = "ForgeMCP"
    obj["tanya_photo_studio_base_energy"] = float(power)
    target = _target(control_collection, "TARGET_Light_" + label.replace(" ", "_"), aim, max(0.04, size * 0.025))
    obj.rotation_euler = (Vector(aim) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    _aim(obj, target)
    return obj


def _make_cyclorama(collection, lo, hi):
    lo = Vector(lo)
    hi = Vector(hi)
    span = hi - lo
    height = span.z
    margin = max(0.05, height * 0.025)
    floor_z = lo.z - margin
    width = max(span.x + 2.0 * height, height * 2.4)
    front_y = lo.y - 3.5 * height
    radius = 0.22 * height
    back_y = hi.y + 3.5 * height
    wall_top = hi.z + 2.0 * height
    profile = [(front_y, floor_z), (back_y - radius, floor_z)]
    for i in range(1, 17):
        angle = 0.5 * math.pi * i / 16.0
        y = back_y - radius + radius * math.sin(angle)
        z = floor_z + radius - radius * math.cos(angle)
        profile.append((y, z))
    profile.append((back_y, wall_top))
    vertices = []
    for y, z in profile:
        vertices.extend([(-width * 0.5, y, z), (width * 0.5, y, z)])
    faces = [
        (i * 2, i * 2 + 1, (i + 1) * 2 + 1, (i + 1) * 2)
        for i in range(len(profile) - 1)
    ]
    mesh = bpy.data.meshes.new("Tanya Photo Studio Cyclorama")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("SET_Matte_Black_Cyclorama", mesh)
    collection.objects.link(obj)
    obj["tanya_photo_studio_owner"] = "ForgeMCP"
    obj["tanya_photo_studio_floor_z"] = float(floor_z)
    obj["tanya_photo_studio_world_bounds"] = [list(lo), list(hi)]
    material = bpy.data.materials.new("Tanya Photo Studio Background")
    material.use_nodes = True
    material.diffuse_color = (0.001, 0.001, 0.001, 1.0)
    material["tanya_photo_studio_owner"] = "ForgeMCP"
    principled = material.node_tree.nodes.get("Principled BSDF")
    principled.inputs["Base Color"].default_value = material.diffuse_color
    principled.inputs["Roughness"].default_value = 0.92
    principled.inputs["Metallic"].default_value = 0.0
    obj.data.materials.append(material)
    return obj, material, floor_z, width, front_y, back_y, wall_top


def _build():
    scene, body, playback, rig, controls = _working_context()
    lo, hi = _evaluated_bounds(body)
    lo_v, hi_v = Vector(lo), Vector(hi)
    span = hi_v - lo_v
    center = (lo_v + hi_v) * 0.5
    h = float(span.z)
    studio = bpy.data.collections.new(ROOT_NAME)
    scene.collection.children.link(studio)
    studio["tanya_photo_studio_owner"] = "ForgeMCP"
    cameras = _collection(studio, CAMERA_COLLECTION)
    lights = _collection(studio, LIGHT_COLLECTION)
    set_collection = _collection(studio, SET_COLLECTION)
    targets = _collection(studio, CONTROL_COLLECTION)
    group, density_socket = _point_density_group()
    _add_density_modifier(body, group, density_socket)
    _add_density_modifier(playback, group, density_socket)
    cyclorama, background_material, floor_z, width, front_y, back_y, wall_top = _make_cyclorama(set_collection, lo, hi)

    world = bpy.data.worlds.new("Tanya Photo Studio World")
    world.use_nodes = True
    world.node_tree.nodes.get("Background").inputs["Color"].default_value = (0.001, 0.001, 0.001, 1.0)
    world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0.1
    world["tanya_photo_studio_owner"] = "ForgeMCP"
    old_world = scene.world
    scene.world = world

    cz = float(center.z)
    cx, cy = float(center.x), float(center.y)

    # Both portrait and landscape aspect ratios fit within the full-body views.
    def distance(lens, height_span, width_span, margin=1.12):
        landscape = max(height_span * lens / (36.0 * 9.0 / 16.0),
                        width_span * lens / 36.0)
        portrait = max(height_span * lens / 24.0,
                       width_span * lens / (24.0 * 9.0 / 16.0))
        return max(landscape, portrait) * margin

    full_d = distance(35.0, h, float(span.x) + 0.12 * h, 1.14)
    quarter_d = distance(35.0, h, math.hypot(float(span.x), float(span.y)) + 0.12 * h, 1.15)
    camera_specs = [
        ("Full Body — Front", (cx, cy - full_d, cz), (cx, cy, cz), 35.0, (float(span.x), h, full_d)),
        ("Full Body — Three Quarter", (cx + quarter_d * 0.58, cy - quarter_d * 0.82, cz), (cx, cy, cz), 35.0, (float(span.x), h, quarter_d)),
        ("Full Body — Side", (cx + full_d, cy, cz), (cx, cy, cz), 35.0, (float(span.y), h, full_d)),
        ("Full Body — Rear", (cx, cy + full_d, cz), (cx, cy, cz), 35.0, (float(span.x), h, full_d)),
        ("Upper Body", (cx, cy - distance(70.0, h * 0.55, float(span.x) * 1.5, 1.12), cz + h * 0.18),
         (cx, cy, cz + h * 0.18), 70.0, (float(span.x) * 1.5, h * 0.55, distance(70.0, h * 0.55, float(span.x) * 1.5))),
        ("Portrait", (cx, cy - distance(85.0, h * 0.48, float(span.x) * 1.65, 1.12), cz + h * 0.26),
         (cx, cy, cz + h * 0.26), 85.0, (float(span.x) * 1.65, h * 0.48, distance(85.0, h * 0.48, float(span.x) * 1.65))),
        ("Facial Close-Up", (cx, cy - distance(105.0, h * 0.23, float(span.x) * 0.55, 1.14), cz + h * 0.39),
         (cx, cy, cz + h * 0.39), 105.0, (float(span.x) * 0.55, h * 0.23, distance(105.0, h * 0.23, float(span.x) * 0.55))),
        ("Walking Animation", (cx, cy - full_d * 1.22, cz), (cx, cy, cz), 35.0, (float(span.x) + 0.35 * h, h + 0.20 * h, full_d * 1.22)),
    ]
    cameras_created = []
    for spec in camera_specs:
        label, location, aim, lens, framing = spec
        cameras_created.append(_camera(cameras, targets, label, location, aim, lens, framing))
    front_camera = cameras_created[0]

    aim = (cx, cy, cz + 0.48 * h)
    lights_created = [
        _area_light(lights, targets, "Key", (cx - 1.15 * h, cy - 1.25 * h, cz + 0.85 * h), aim, 1800.0, 1.25 * h, (1.0, 0.82, 0.68)),
        _area_light(lights, targets, "Fill", (cx + 1.3 * h, cy - 0.85 * h, cz + 0.25 * h), aim, 650.0, 1.7 * h, (0.68, 0.82, 1.0)),
        _area_light(lights, targets, "Left Rim", (cx - 1.05 * h, cy + 0.85 * h, cz + 0.75 * h), aim, 1500.0, 0.9 * h, (0.55, 0.78, 1.0)),
        _area_light(lights, targets, "Right Rim", (cx + 1.05 * h, cy + 0.9 * h, cz + 0.65 * h), aim, 1450.0, 0.9 * h, (1.0, 0.5, 0.3)),
        _area_light(lights, targets, "Overhead", (cx, cy + 0.1 * h, cz + 1.8 * h), aim, 700.0, 1.4 * h, (1.0, 0.94, 0.84)),
        _area_light(lights, targets, "Background", (cx, back_y - 0.55 * h, cz + 0.75 * h),
                    (cx, back_y, cz + 0.7 * h), 800.0, 2.0 * h, (0.52, 0.72, 1.0)),
    ]

    scene.camera = front_camera
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.render.filepath = "//Tanya_Photo_Studio_Renders/"
    scene.render.engine = "BLENDER_EEVEE"
    scene.world.color = (0.001, 0.001, 0.001)
    scene["tanya_photo_studio_enabled"] = True
    scene["tanya_photo_studio_full_points"] = FULL_POINTS
    scene["tanya_photo_studio_preview_points"] = 1_000_000
    scene["tanya_photo_studio_default_camera"] = front_camera.name
    scene["tanya_photo_studio_density_socket"] = density_socket
    scene["tanya_photo_studio_material_emission_untouched"] = True
    scene["tanya_photo_studio_original_world"] = old_world.name if old_world else ""
    scene["tanya_photo_studio_bounds_min"] = list(lo)
    scene["tanya_photo_studio_bounds_max"] = list(hi)
    scene["tanya_photo_studio_floor_z"] = float(floor_z)
    scene["tanya_photo_studio_dimensions"] = [float(width), float(back_y - front_y), float(wall_top - floor_z)]
    scene["tanya_photo_studio_render_source"] = (
        playback.name
        if scene.get("tanya_performance_mode", "LIVE") == "CACHED"
        and not bool(rig.get("tanya_ik_enabled", False))
        else body.name
    )
    body.hide_render = scene["tanya_photo_studio_render_source"] != body.name
    playback.hide_render = scene["tanya_photo_studio_render_source"] != playback.name
    return {
        "created": {
            "collection": studio.name,
            "subcollections": [CAMERA_COLLECTION, LIGHT_COLLECTION, SET_COLLECTION, CONTROL_COLLECTION],
            "cameras": [camera.name for camera in cameras_created],
            "lights": [light.name for light in lights_created],
            "cyclorama": cyclorama.name,
            "density_modifiers": [f"{body.name}:{DENSITY_MODIFIER}", f"{playback.name}:{DENSITY_MODIFIER}"],
        },
        "bounds_world_min": list(lo),
        "bounds_world_max": list(hi),
        "floor_z": float(floor_z),
        "studio_dimensions": [float(width), float(back_y - front_y), float(wall_top - floor_z)],
        "full_point_target": FULL_POINTS,
        "preview_point_target": 1_000_000,
        "cycles_gpu_available": _cycles_gpu_available(),
        "scene_camera": front_camera.name,
        "render_engine": scene.render.engine,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
    }


def _cycles_gpu_available():
    try:
        addon = bpy.context.preferences.addons.get("cycles")
        if not addon:
            return False
        prefs = addon.preferences
        prefs.refresh_devices()
        return any(device.use and device.type == prefs.compute_device_type
                   and device.type != "CPU" for device in prefs.devices)
    except Exception:
        return False


def _blue_target(body):
    group = body.modifiers["Tanya Point Cloud Workspace"].node_group
    mat = group.nodes["Independent Point Material"].inputs["Material"].default_value
    require(mat and mat.name == "Tanya Point Cloud Workspace - Points" and mat.node_tree
            and not mat.library and body.color[2] > body.color[1] > body.color[0],
            "Expected Tanya's local blue point material.")
    return mat


def _configure(request):
    scene, body, playback, rig, controls = _working_context(require_unbuilt=False)
    if request.get("solid_blue"):
        mat = _blue_target(body)
        tree = mat.node_tree
        output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
        node = tree.nodes.get("Tanya Solid Blue")
        if node is None:
            node = tree.nodes.new("ShaderNodeEmission")
            node.name = "Tanya Solid Blue"
            node.location = (output.location.x - 240, output.location.y + 280)
        node.inputs["Color"].default_value = tuple(body.color)
        node.inputs["Strength"].default_value = 1.0
        tree.links.new(node.outputs[0], output.inputs["Surface"])
        mat.diffuse_color = tuple(body.color)
        # Bind after all workspace branches, including the facial microdots.
        for obj in (body, playback):
            mod = obj.modifiers.get("Tanya Solid Blue Points")
            if mod:
                require(mod.node_group.get("tanya_blue"), "Unexpected modifier owner.")
                continue
            group = bpy.data.node_groups.new("Tanya Solid Blue Points", "GeometryNodeTree")
            group["tanya_blue"] = True
            for direction in ("INPUT", "OUTPUT"):
                group.interface.new_socket(name="Geometry", in_out=direction, socket_type="NodeSocketGeometry")
            inp = group.nodes.new("NodeGroupInput")
            out = group.nodes.new("NodeGroupOutput")
            assign = group.nodes.new("GeometryNodeSetMaterial")
            assign.inputs["Material"].default_value = mat
            inp.location.x = -300
            out.location.x = 300
            group.links.new(inp.outputs[0], assign.inputs[0])
            group.links.new(assign.outputs[0], out.inputs[0])
            mod = obj.modifiers.new("Tanya Solid Blue Points", "NODES")
            mod.node_group = group
    settings = getattr(scene, "tanya_photo_studio", None)
    if request.get("frame") is not None:
        scene.frame_set(request["frame"])
    if request.get("camera"):
        if settings:
            settings.camera = request["camera"]
        else:
            scene.camera = bpy.data.objects.get(request["camera"])
    if request.get("resolution"):
        if settings:
            settings.resolution = {
                "landscape_preview": "LANDSCAPE_PREVIEW", "landscape": "LANDSCAPE",
                "portrait": "PORTRAIT", "portrait_4k": "PORTRAIT_4K",
            }[request["resolution"]]
        else:
            scene.render.resolution_x, scene.render.resolution_y = {
                "landscape_preview": (960, 540), "landscape": (1920, 1080),
                "portrait": (1080, 1920), "portrait_4k": (2160, 3840),
            }[request["resolution"]]
    if request.get("engine"):
        if settings:
            settings.engine = request["engine"].upper()
        else:
            scene.render.engine = "BLENDER_EEVEE" if request["engine"] == "eevee" else "CYCLES"
            if request["engine"] == "cycles":
                scene.cycles.device = "GPU" if _cycles_gpu_available() else "CPU"
    if request.get("cycles_samples") is not None:
        if settings:
            settings.cycles_samples = request["cycles_samples"]
        scene.cycles.samples = request["cycles_samples"]
    if request.get("lighting_intensity") is not None and settings:
        settings.lighting_intensity = float(request["lighting_intensity"])
    if request.get("background_color") is not None and settings:
        settings.background_color = tuple(float(value) for value in request["background_color"])
    if request.get("point_density"):
        if settings:
            settings.point_density = request["point_density"].upper()
        else:
            value = 1_000_000 if request["point_density"] == "preview" else FULL_POINTS
            socket_id = str(scene.get("tanya_photo_studio_density_socket", ""))
            for obj in (body, playback):
                _set_modifier_input(obj.modifiers[DENSITY_MODIFIER], socket_id, value)
    if request.get("pose", "current") == "ik_hand_lift":
        from tanya_workspace import tanya_daz_ik
        tanya_daz_ik.controls_mode(rig, controls, select=False)
        hand = controls.pose.bones.get("lHandIK")
        require(hand is not None, "DAZ left-hand IK control was not found.")
        hand.location.z += 0.08
        hand.keyframe_insert(data_path="location", frame=scene.frame_current)
        scene.frame_set(scene.frame_current)
        scene["tanya_photo_studio_test_pose"] = "IK_HAND_LIFT_8CM"
    source_mode = request.get("source", "auto")
    if settings:
        settings.source = source_mode.upper()
    if source_mode == "auto":
        source_name = (
            playback.name
            if scene.get("tanya_performance_mode", "LIVE") == "CACHED"
            and not bool(rig.get("tanya_ik_enabled", False))
            else body.name
        )
    else:
        source_name = playback.name if source_mode == "cached" else body.name
    scene["tanya_photo_studio_render_source"] = source_name
    body.hide_render = source_name != body.name
    playback.hide_render = source_name != playback.name
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False if settings is None else settings.transparent
    return {
        "state": "configured",
        "blue": list(node.inputs["Color"].default_value) if request.get("solid_blue") else None,
        "camera": scene.camera.name if scene.camera else None,
        "render_engine": scene.render.engine,
        "cycles_samples": int(scene.cycles.samples),
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "frame": scene.frame_current,
        "render_source": source_name,
        "point_target": int(_get_modifier_input(body.modifiers[DENSITY_MODIFIER],
                                                scene["tanya_photo_studio_density_socket"])),
        "body_render_visible": not body.hide_render,
        "playback_render_visible": not playback.hide_render,
        "test_pose": scene.get("tanya_photo_studio_test_pose", "none"),
        "gpu_available": _cycles_gpu_available(),
    }


PORTRAIT_FILE = "Tanya_PhotoStudio_Portrait_Backing.blend"
VISIBLE_PORTRAIT_FILE = "Tanya_Portrait_Backing_Always_Visible.blend"
BACKING_REMOVAL_FILE = "Tanya_PhotoStudio_Backing_Removal_Working.blend"
OVERLAY_FILE = "Tanya_PhotoStudio_Overlay_Working.blend"
DARK_SOLID_FILE = "Tanya_PhotoStudio_Dark_Solid_Working.blend"
MICRODOT_FILE = "Tanya_PhotoStudio_Microdots_Working.blend"
DOT_OFFSET_FILE = "Tanya_PhotoStudio_Dot_Offset_Working.blend"
DOT_OFFSET_2MM_FILE = "Tanya_PhotoStudio_Dot_Offset_2mm_Working.blend"


def _fixed_falloff(scene):
    import numpy as np
    from tanya_workspace import tanya_pointcloud as pc, limb_falloff
    body = scene.objects[BODY_NAME]
    settings = scene.tanya_pointcloud_settings
    group = pc._node_group(body)
    nodes = group.nodes
    link = group.links.new
    mesh = body.data
    data = pc._sample_object(body).data
    require(group.users == 1 and not group.get("tanya_fixed_falloff")
            and pc._topology_signature(mesh) == body.get("tanya_pointcloud_source_topology_signature")
            and pc._face_micro_sample_object(body).get("tanya_pointcloud_face_microdot_signature")
            == pc._face_microdot_mask_signature(body, settings.face_mask_group), "Anchor mismatch.")
    require(abs(settings.point_size-.00025)<1.e-9, "Unexpected reference radius")
    pc._write_point_attribute(data, pc.REGIONAL_RADIUS_ATTRIBUTE,
                              np.full(len(data.vertices),settings.point_size,dtype=np.float32))
    body["tanya_pointcloud_mode"] = True
    body["tanya_pointcloud_face_microdots"] = True
    coords = [tuple(body.matrix_world @ v.co) for v in mesh.vertices]
    mesh.calc_loop_triangles()
    ids = np.asarray(pc._point_attribute_values(data,"tpc_body_region"))
    polygons = np.asarray(pc._point_attribute_values(data,"tpc_poly_id"))
    require(polygons.min()>=0 and polygons.max()<len(mesh.polygons),"Invalid Genesis samples")
    labels = np.zeros(len(mesh.polygons),dtype=np.int32)
    labels[polygons] = ids
    plan = {key: [(0,tuple(t.vertices),t.polygon_index,0) for t in mesh.loop_triangles
                  if labels[t.polygon_index]==pc.BODY_REGION_IDS[key.upper()]]
            for key in ("Hands","Feet","Arms","Legs")}
    regular = nodes["Full Render Density"].outputs["Output"]
    group["tanya_fixed_falloff"] = True
    for i, (part, parent) in enumerate(limb_falloff.PAIRS):
        key = part.lower()
        distances = limb_falloff.distances(coords,plan,parent,part,scene.unit_settings.scale_length)
        select = ids == pc.BODY_REGION_IDS[part.upper()]
        d = sum(distances[np.asarray(pc._point_attribute_values(data,"tpc_tri_"+c))[select]]
                * np.asarray(pc._point_attribute_values(data,"tpc_weight_"+c))[select] for c in "abc")
        require(np.min(d)<5 and np.median(d)<500, "Unexpected limb boundary")
        # Inverse smoothstep gives each fixed anchor a stable width threshold.
        rank = np.random.default_rng(819+i).random(len(d))
        u = .5 - np.sin(np.arcsin(1-2*np.clip((rank-.42)/.58,0,1))/3)
        threshold = np.full(len(ids),1.e8,dtype=np.float32)
        threshold[select] = np.where(rank>.42,d/np.maximum(u,1.e-8),1.e8)
        field = "tanya_inward_"+key
        pc._write_point_attribute(data,field,threshold)
        attr = nodes.new("GeometryNodeInputNamedAttribute")
        attr.data_type = "FLOAT"
        attr.inputs["Name"].default_value = field
        compare = nodes.new("FunctionNodeCompare")
        compare.name = "Tanya inward "+key
        compare.data_type = "FLOAT"
        compare.operation = "LESS_THAN"
        link(attr.outputs["Attribute"],compare.inputs["A"])
        delete = nodes.new("GeometryNodeDeleteGeometry")
        delete.domain = "POINT"
        link(regular,delete.inputs["Geometry"])
        link(compare.outputs["Result"],delete.inputs["Selection"])
        regular = delete.outputs["Geometry"]
        for j,node in enumerate((attr,compare,delete)):
            node.location = (200+220*j,-2750-330*i)
    data.update()
    gate = nodes["Face Density Falloff Gate"]
    face = nodes["Independent Face Microdot Material"].outputs[0]
    link(face,nodes["Taper extra face anchors"].inputs["Geometry"])
    link(face,gate.inputs["False"])
    join = nodes.new("GeometryNodeJoinGeometry")
    join.name = "Tanya original dots plus facial detail"
    join.location = (1900,-2100)
    link(regular,join.inputs["Geometry"])
    link(gate.outputs["Output"],join.inputs["Geometry"])
    switch = nodes["Point Cloud or Face Microdots"]
    link(join.outputs[0],switch.inputs["True"])
    link(regular,switch.inputs["False"])
    pc._SYNCING_SCENES.add(scene.as_pointer())
    try:
        settings.point_mode = True
        settings.face_microdots = True
    finally:
        pc._SYNCING_SCENES.discard(scene.as_pointer())
    switch.inputs["Switch"].default_value = True
    settings.face_density_falloff = True
    settings.face_blend_width_mm = 15.
    pc._sync_face_falloff(group,settings,force=True)
    for key in ("hands","feet"):
        setattr(settings,key+"_blend_width_mm",20.)
        setattr(settings,key+"_density_falloff",False)
    group.update_tag()
    body.update_tag()
    bpy.context.view_layer.update()
    def totals():
        geo = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
        values = np.asarray(pc._point_attribute_values(geo.pointcloud,"tpc_body_region"))
        return [int((values==i).sum()) for i in range(-1,7)]
    base = totals()
    trials = {}
    for key, slot in (("hands",5),("feet",7),("face",1)):
        setattr(settings,key+"_density_falloff",True)
        measured = []
        for width in (0.,10.,30.):
            setattr(settings,key+"_blend_width_mm",width)
            current = totals()
            require(all(v==base[i] for i,v in enumerate(current) if i!=slot), "Leak: "+str(current))
            measured.append(current[slot])
        require(measured[0]>measured[1]>measured[2],key+str(measured))
        trials[key] = measured
        setattr(settings,key+"_density_falloff",False)
        require(totals()[slot]==measured[0],key+" toggle did not restore")
        setattr(settings,key+"_blend_width_mm",15. if key=="face" else 20.)
        if key=="face":
            settings.face_density_falloff=True
    require(totals()==base,"Unable to restore defaults")
    return {"state":"applied","trials":trials,"counts":base}


def _dense_body():
    body = bpy.context.scene.objects[BODY_NAME]
    tree = body.modifiers["Tanya Point Cloud Workspace"].node_group
    nodes = tree.nodes
    require(tree.users == 1 and not nodes.get("Tanya Body Detail"), "Unexpected density setup.")
    frame = nodes.new("NodeFrame")
    frame.name = "Tanya Body Detail"
    frame.label = "Body detail • fixed tangent rings"
    frame.location = (0, -4200)
    created = []

    def node(kind, label, **props):
        item = nodes.new(kind)
        item.parent = frame
        item.label = label
        item.location = (220 * (len(created) % 8), -360 * (len(created) // 8))
        created.append(item)
        for key, value in props.items():
            setattr(item, key, value)
        return item

    def put(socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math_node(op, a, b):
        item = node("ShaderNodeMath", op, operation=op)
        put(item.inputs[0], a)
        put(item.inputs[1], b)
        return item.outputs[0]

    def vector(op, a, b=None):
        item = node("ShaderNodeVectorMath", op, operation=op)
        put(item.inputs[0], a)
        if b is not None:
            put(item.inputs["Scale"] if op == "SCALE" else item.inputs[1], b)
        return item.outputs[0]

    def attr(kind, name):
        item = node("GeometryNodeInputNamedAttribute", name, data_type=kind)
        put(item.inputs["Name"], name)
        return item.outputs["Attribute"]

    store = node("GeometryNodeStoreNamedAttribute", "Animated normal", data_type="FLOAT_VECTOR", domain="POINT")
    put(store.inputs["Geometry"], nodes["Follow Deformed Surface"].outputs["Geometry"])
    put(store.inputs["Name"], "tanya_detail_normal")
    put(store.inputs["Value"], nodes["Normalize Deformed Sample Normal"].outputs["Vector"])
    put(nodes["Independent Dot Radius"].inputs["Points"], store.outputs["Geometry"])
    region = attr("INT", "tpc_body_region")
    normal = attr("FLOAT_VECTOR", "tanya_detail_normal")
    amount = 2
    for index in (2, 3, 5):
        match = node("FunctionNodeCompare", "Region %d" % index, data_type="INT", operation="EQUAL")
        put(match.inputs["A"], region)
        put(match.inputs["B"], index)
        amount = math_node("ADD", amount, math_node("MULTIPLY", match.outputs[0], 4))
    torso = node("FunctionNodeCompare", "Torso", data_type="INT", operation="EQUAL")
    put(torso.inputs["A"], region)
    put(torso.inputs["B"], 1)
    index = node("GeometryNodeInputIndex", "Anchor").outputs[0]
    amount = math_node("ADD", amount, math_node("MULTIPLY", torso.outputs[0], math_node("MODULO", index, 2)))
    duplicate = node("GeometryNodeDuplicateElements", "Extra body dots", domain="POINT")
    put(duplicate.inputs["Geometry"], nodes["Point Cloud Outside Solid Face"].outputs["Geometry"])
    put(duplicate.inputs["Selection"], math_node("GREATER_THAN", region, 0))
    put(duplicate.inputs["Amount"], amount)
    # Carry the original count and phase through duplication.
    for name, field in (("tanya_ring_count", amount), ("tanya_ring_phase", math_node("MODULO", math_node("MULTIPLY", index, 2.399963), 6.283185))):
        capture = node("GeometryNodeStoreNamedAttribute", name, data_type="FLOAT", domain="POINT")
        put(capture.inputs["Geometry"], duplicate.inputs["Geometry"].links[0].from_socket)
        put(capture.inputs["Name"], name)
        put(capture.inputs["Value"], field)
        put(duplicate.inputs["Geometry"], capture.outputs["Geometry"])
    count = attr("FLOAT", "tanya_ring_count")
    angle = math_node("ADD", attr("FLOAT", "tanya_ring_phase"),
                      math_node("MULTIPLY", duplicate.outputs["Duplicate Index"], math_node("DIVIDE", 6.283185, count)))
    tangent = vector("NORMALIZE", vector("CROSS_PRODUCT", normal, (0.31, 0.57, 0.76)))
    turn = node("ShaderNodeVectorRotate", "Tangent ring", rotation_type="AXIS_ANGLE")
    put(turn.inputs["Vector"], tangent)
    put(turn.inputs["Axis"], normal)
    put(turn.inputs["Angle"], angle)
    radius = math_node("ADD", .00032, math_node("MULTIPLY", count, .000018))
    move = node("GeometryNodeSetPosition", "Separate dots")
    put(move.inputs["Geometry"], duplicate.outputs["Geometry"])
    put(move.inputs["Offset"], vector("SCALE", turn.outputs[0], radius))
    put(nodes["Masked Face Microdots with Protected Features"].inputs["Geometry"], move.outputs[0])
    tree.update_tag()
    body.update_tag()
    bpy.context.view_layer.update()
    return {"state": "applied", "nodes": len(created)}


def _offset_overlay_dots(offset_mm=5):
    body = bpy.context.scene.objects.get(BODY_NAME)
    modifier = body.modifiers.get("Tanya Point Cloud Workspace") if body else None
    tree = modifier.node_group if modifier else None
    require(tree and tree.nodes.get("Tanya Solid Body and Dots"),
            "Expected the committed solid-and-dots overlay.")
    nodes, links = tree.nodes, tree.links
    ordinary = nodes.get("Follow Deformed Surface")
    face = nodes.get("Follow Deformed Face Surface")
    body_normal = nodes.get("Normalize Deformed Sample Normal")
    anchors = [nodes.get(f"Sample Face Microdot Vertex {letter}") for letter in "ABC"]
    weights = [nodes.get(f"Face Microdot Barycentric {letter}") for letter in "ABC"]
    require(ordinary and face and body_normal and all(anchors) and all(weights),
            "The body or face point attachment is incomplete.")
    distance = offset_mm / 1000 / bpy.context.scene.unit_settings.scale_length
    if offset_mm == 2:
        scales = []
        for target in (ordinary, face):
            pin = target.inputs["Offset"]
            scale = pin.links[0].from_node if pin.is_linked else None
            require(scale and scale.bl_idname == "ShaderNodeVectorMath"
                    and scale.operation == "SCALE" and scale.label == "5 mm away from solid body",
                    "Expected the existing 5 mm overlay offset.")
            scales.append(scale)
        for scale in scales:
            scale.inputs["Scale"].default_value = distance
            scale.label = "2 mm away from solid body"
        return {"state": "applied", "offset_mm": offset_mm, "group": tree.name}
    require(not ordinary.inputs["Offset"].is_linked and not face.inputs["Offset"].is_linked,
            "The overlay already uses a point offset.")

    def vector(operation, label):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = operation
        node.label = label
        return node

    def apply_offset(target, normal):
        scale = vector("SCALE", "5 mm away from solid body")
        scale.inputs["Scale"].default_value = distance
        links.new(normal, scale.inputs[0])
        links.new(scale.outputs["Vector"], target.inputs["Offset"])

    normal_field = nodes.new("GeometryNodeInputNormal").outputs["Normal"]
    face_normals = []
    for anchor, weight in zip(anchors, weights, strict=True):
        sample = nodes.new("GeometryNodeSampleIndex")
        sample.data_type = "FLOAT_VECTOR"
        sample.domain = "POINT"
        for name in ("Geometry", "Index"):
            links.new(anchor.inputs[name].links[0].from_socket, sample.inputs[name])
        links.new(normal_field, sample.inputs["Value"])
        scaled = vector("SCALE", "Weight face anchor normal")
        links.new(sample.outputs["Value"], scaled.inputs[0])
        links.new(weight.outputs["Attribute"], scaled.inputs["Scale"])
        face_normals.append(scaled.outputs["Vector"])
    total = face_normals[0]
    for component in face_normals[1:]:
        blend = vector("ADD", "Blend face anchor normals")
        links.new(total, blend.inputs[0])
        links.new(component, blend.inputs[1])
        total = blend.outputs["Vector"]
    normalize = vector("NORMALIZE", "Normalize posed face normal")
    links.new(total, normalize.inputs[0])
    apply_offset(face, normalize.outputs["Vector"])
    apply_offset(ordinary, body_normal.outputs["Vector"])
    return {"state": "applied", "offset_mm": 5, "group": tree.name}
PORTRAIT_SWITCH = "Forge Portrait Render Backing"
PORTRAIT_OFFSET = 0.003


def _portrait_context():
    scene = bpy.context.scene
    path = Path(bpy.data.filepath)
    require(
        bpy.app.background and path.name in {PORTRAIT_FILE, "Tanya_Portrait_Frame_2_Backing.blend"}
        and scene and scene.name == "Tanya Editing" and bpy.context.mode == "OBJECT",
        "Portrait edits require the isolated Tanya backing test copy.",
    )
    body = scene.objects.get(BODY_NAME)
    require(
        body and body.type == "MESH" and len(body.data.vertices) == 16556
        and scene.camera and scene.frame_current == 2
        and scene.get("tanya_performance_mode", "LIVE") == "LIVE",
        "Expected the Genesis body, active camera and Live mode at frame 2.",
    )
    cloud = body.modifiers.get("Tanya Point Cloud Workspace")
    display = body.modifiers.get("Tanya Solid Blue Points")
    require(cloud and cloud.node_group and display and display.node_group,
            "The reviewed point and blue display modifiers are required.")
    return scene, body, cloud, display


def _portrait_signature():
    scene, body, cloud, display = _portrait_context()
    return (
        bpy.data.filepath, scene.as_pointer(), scene.frame_current,
        scene.camera.as_pointer(), body.as_pointer(), cloud.node_group.as_pointer(),
        display.node_group.as_pointer(),
        scene.get("forge_portrait_backing"),
    )


def _portrait_feature_material(original):
    material = original.copy()
    material.name = "Tanya Portrait Blue · Features"
    tree = material.node_tree
    emission = next(node for node in tree.nodes if node.type == "EMISSION")
    socket = emission.inputs["Color"]
    require(not socket.is_linked, "Expected a solid blue emission material.")
    color = tuple(socket.default_value)
    # Masks are calibrated to frame 2 of this fixed portrait camera.
    coords = tree.nodes.new("ShaderNodeTexCoord")
    masks = []
    for x, y, width, height in (
        (957, 372, 19, 7), (1073, 372, 19, 7), (1012, 446, 30, 9),
    ):
        origin = tree.nodes.new("ShaderNodeVectorMath")
        origin.operation = "SUBTRACT"
        origin.inputs[1].default_value = (x / 1920, 1 - y / 1080, 0)
        tree.links.new(coords.outputs["Window"], origin.inputs[0])
        scale = tree.nodes.new("ShaderNodeVectorMath")
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = (1920 / width, 1080 / height, 0)
        tree.links.new(origin.outputs["Vector"], scale.inputs[0])
        length = tree.nodes.new("ShaderNodeVectorMath")
        length.operation = "LENGTH"
        tree.links.new(scale.outputs["Vector"], length.inputs[0])
        falloff = tree.nodes.new("ShaderNodeMapRange")
        falloff.interpolation_type = "SMOOTHSTEP"
        falloff.inputs["From Min"].default_value = 0.25
        falloff.inputs["From Max"].default_value = 1.0
        falloff.inputs["To Min"].default_value = 1.0
        falloff.inputs["To Max"].default_value = 0.0
        tree.links.new(length.outputs["Value"], falloff.inputs["Value"])
        masks.append(falloff.outputs["Result"])
    mask = masks[0]
    for other in masks[1:]:
        maximum = tree.nodes.new("ShaderNodeMath")
        maximum.operation = "MAXIMUM"
        tree.links.new(mask, maximum.inputs[0])
        tree.links.new(other, maximum.inputs[1])
        mask = maximum.outputs[0]
    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.inputs[1].default_value = color
    mix.inputs[2].default_value = (*[value * 0.78 for value in color[:3]], color[3])
    tree.links.new(mask, mix.inputs[0])
    tree.links.new(mix.outputs[0], socket)
    return material


def _portrait_apply(enabled):
    scene, _, cloud, display = _portrait_context()
    if "forge_portrait_backing" not in scene:
        cloud_copy = cloud.node_group.copy()
        display_copy = display.node_group.copy()
        assign = display_copy.nodes.get("Blue")
        require(assign and assign.type == "SET_MATERIAL", "Expected the blue point assignment.")
        assign.inputs["Material"].default_value = _portrait_feature_material(
            assign.inputs["Material"].default_value
        )
        nodes, links = cloud_copy.nodes, cloud_copy.links
        output = next(node for node in nodes if node.type == "GROUP_OUTPUT" and node.is_active_output)
        socket = output.inputs["Geometry"]
        require(socket.is_linked, "Point output is not connected.")
        point_output = socket.links[0].from_socket
        posed_input = next(node.outputs["Geometry"] for node in nodes
                           if node.type == "GROUP_INPUT" and "Geometry" in node.outputs)
        normal = nodes.new("GeometryNodeInputNormal")
        offset = nodes.new("ShaderNodeVectorMath")
        offset.operation = "SCALE"
        offset.inputs["Scale"].default_value = -PORTRAIT_OFFSET
        links.new(normal.outputs["Normal"], offset.inputs[0])
        inset = nodes.new("GeometryNodeSetPosition")
        links.new(posed_input, inset.inputs["Geometry"])
        links.new(offset.outputs["Vector"], inset.inputs["Offset"])
        material = bpy.data.materials.new("Tanya Portrait Matte Backing")
        material.diffuse_color = (0.001, 0.005, 0.018, 1)
        material.use_nodes = True
        bsdf = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = material.diffuse_color
        bsdf.inputs["Roughness"].default_value = 1
        bsdf.inputs["Specular IOR Level"].default_value = 0
        bsdf.inputs["Emission Color"].default_value = (0.001, 0.004, 0.013, 1)
        bsdf.inputs["Emission Strength"].default_value = 1
        backing = nodes.new("GeometryNodeSetMaterial")
        backing.inputs["Material"].default_value = material
        links.new(inset.outputs[0], backing.inputs[0])
        viewport = nodes.new("GeometryNodeIsViewport")
        render_only = nodes.new("GeometryNodeSwitch")
        render_only.input_type = "GEOMETRY"
        links.new(viewport.outputs[0], render_only.inputs["Switch"])
        links.new(backing.outputs[0], render_only.inputs["False"])
        join = nodes.new("GeometryNodeJoinGeometry")
        links.new(point_output, join.inputs[0])
        links.new(render_only.outputs[0], join.inputs[0])
        toggle = nodes.new("GeometryNodeSwitch")
        toggle.name = PORTRAIT_SWITCH
        toggle.input_type = "GEOMETRY"
        links.new(point_output, toggle.inputs["False"])
        links.new(join.outputs[0], toggle.inputs["True"])
        links.new(toggle.outputs[0], socket)
        cloud.node_group = cloud_copy
        display.node_group = display_copy
    cloud.node_group.nodes[PORTRAIT_SWITCH].inputs["Switch"].default_value = enabled
    scene["forge_portrait_backing"] = enabled
    return {"state": "applied", "frame": scene.frame_current, "backing": enabled}


def _portrait_make_visible():
    _portrait_apply(True)
    scene, _, cloud, _ = _portrait_context()
    tree = cloud.node_group
    for node in tree.nodes:
        if node.bl_idname == "GeometryNodeIsViewport":
            for link in list(node.outputs[0].links):
                target = link.to_node
                if target.bl_idname == "GeometryNodeSwitch" and target.input_type == "GEOMETRY":
                    false_input = target.inputs["False"]
                    if false_input.is_linked and false_input.links[0].from_node.type == "SET_MATERIAL":
                        tree.links.remove(link)
                        target.inputs["Switch"].default_value = False
                        return {"state": "applied", "frame": scene.frame_current, "backing": True,
                                "viewport": True}
    raise RecipeError("portrait_gate_missing", "Could not identify the portrait render-only gate.")


class PhotoStudioAutomation:
    def __init__(self):
        self.previews = {}

    def preview(self, request):
        if request in ({"action":"stream_build"}, {"action":"stream_preview"}, {"action":"nucleus_build"}, {"action":"nucleus_subset"}, {"action":"nucleus_preview"}):
            from . import stream
            if request["action"].startswith("nucleus_"): from . import nucleus as stream
            plan = stream.inspect(request["action"])
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return dict(plan,preview_id=key)
        if request in ({"action":"materialize"}, {"action":"materialize_preview"}):
            from . import materialize
            plan = materialize.inspect(request["action"])
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return dict(plan,preview_id=key)
        if request == {"action": "portrait_offset_dots_2mm"}:
            require(bpy.app.background and Path(bpy.data.filepath).name == DOT_OFFSET_2MM_FILE,
                    "Use the isolated 2 mm dot-offset copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "offset_mm": 2}
        if request == {"action": "portrait_offset_dots"}:
            require(bpy.app.background and Path(bpy.data.filepath).name == DOT_OFFSET_FILE,
                    "Use the isolated dot-offset copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "offset_mm": 5}
        if request == {"action": "portrait_body_density"}:
            require(bpy.app.background and Path(bpy.data.filepath).name in {
                "Tanya_PhotoStudio_BodyDensity_Working.blend", "Tanya_FINAL_Dots_2mm.blend",
                MICRODOT_FILE, "Tanya_PhotoStudio_Dense_Working.blend",
                "Tanya_PhotoStudio_Falloff_Working.blend", "Tanya_PhotoStudio_Falloff.blend",
                "Tanya_PhotoStudio_Falloff_Anchors.blend",
                "Tanya_PhotoStudio_Color_Working.blend","Tanya_PhotoStudio_FaceColor.blend",
                "Tanya_PhotoStudio_Edge_Working.blend","Tanya_PhotoStudio_EdgeBlend.blend",
                "Tanya_PhotoStudio_DenseBody.blend", "Tanya_PhotoStudio_DensityVerified_Working.blend"}, "Expected Tanya density copy.")
            body = bpy.context.scene.objects[BODY_NAME]
            tree = body.modifiers["Tanya Point Cloud Workspace"].node_group
            settings = bpy.context.scene.tanya_pointcloud_settings
            import numpy as np
            geo = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
            cloud = geo.pointcloud
            require(cloud and len(cloud.points), "Missing evaluated points")
            xyz = np.empty(len(cloud.points)*3, dtype=np.float32)
            cloud.points.foreach_get("co", xyz)
            radii = np.empty(len(cloud.points), dtype=np.float32)
            cloud.points.foreach_get("radius", radii)
            z = xyz[2::3]
            def counts(data):
                attr = data.attributes.get("tpc_body_region")
                if not attr:
                    return list(data.attributes.keys())[:25]
                values = np.empty(len(attr.data), dtype=np.int32)
                attr.data.foreach_get("value", values)
                return np.unique(values, return_counts=True)[1].tolist()
            plan = {}
            if "Edge" in Path(bpy.data.filepath).stem:
                import hashlib
                from tanya_workspace import tanya_pointcloud as pc
                require(tree.get("tanya_fixed_falloff") and body.name == "Genesis 8.1 Female Mesh"
                        and settings.face_microdots, "Expected Genesis face overlay.")
                face = pc._face_micro_sample_object(body).data
                ids = np.asarray(pc._point_attribute_values(cloud,"tpc_body_region"))
                distance = np.asarray(pc._point_attribute_values(cloud,"tpc_inward_mm"))
                total = np.asarray(pc._point_attribute_values(face,"tpc_inward_mm"))
                bands = [0,2,5,10,15,20,25,30,40,60,1.e12]
                plan["bands"] = [np.histogram(arr,bands)[0].tolist() for arr in (distance[ids==0],total)]
                plan["widths"] = [settings.face_density_falloff,settings.face_blend_width_mm,
                                  settings.face_tint_width,settings.face_tint_enabled]
                plan["fingerprint"] = hashlib.sha256(np.column_stack((xyz.reshape(-1,3),radii))[ids!=0].tobytes()).hexdigest()
                if Path(bpy.data.filepath).name == "Tanya_PhotoStudio_Edge_Working.blend":
                    key = secrets.token_hex(16)
                    self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
                    plan.update(preview_id=key,change="Feather only extra microdots at the face boundary, minimum 30 mm blend")
            if "Color" in Path(bpy.data.filepath).stem:
                import hashlib
                require(tree.get("tanya_fixed_falloff") and body.name == "Genesis 8.1 Female Mesh",
                        "Expected fixed Genesis falloff.")
                plan["fingerprint"] = hashlib.sha256(np.column_stack((xyz.reshape(-1,3),radii)).tobytes()).hexdigest()
                plan["materials"] = [m.name for m in cloud.materials if m]
                plan["enabled"] = settings.face_tint_enabled
                if Path(bpy.data.filepath).name == "Tanya_PhotoStudio_Color_Working.blend" and not settings.face_tint_enabled:
                    key = secrets.token_hex(16)
                    self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
                    plan.update(preview_id=key, change="Add isolated Live face tint and 15 mm color transition; retain original blue")
            if "Falloff" in Path(bpy.data.filepath).stem:
                from tanya_workspace import tanya_pointcloud as pc
                helper = pc._face_micro_sample_object(body)
                require(body.name == "Genesis 8.1 Female Mesh" and tree.users == 1 and helper
                        and len(helper.data.vertices) == 900000 and tree.nodes.get("Tanya Solid Body and Dots"),
                        "Expected Genesis 8.1 overlay and face cache.")
                plan["profile"] = [settings.face_mask_group, settings.point_mode, settings.face_microdots,
                    helper.get("tanya_pointcloud_face_microdot_signature"),
                    pc._face_microdot_mask_signature(body, settings.face_mask_group),
                    [(l.from_node.name,l.to_node.name) for l in tree.links if l.to_node.name in
                    {"Masked Face Microdots with Protected Features","Tanya Solid Body and Dots","Point Cloud or Face Microdots"}],
                    [(k,getattr(settings,k)) for k in ("hands_blend_width_mm","feet_blend_width_mm","face_blend_width_mm")]]
                import hashlib
                ids = np.asarray(pc._point_attribute_values(cloud,"tpc_body_region"))
                plan["fingerprint"] = hashlib.sha256(np.column_stack((xyz.reshape(-1,3),radii))[ids!=0].tobytes()).hexdigest()
                plan["radii"] = np.unique(radii)[:5].tolist()
                if Path(bpy.data.filepath).name in {"Tanya_PhotoStudio_Falloff_Working.blend","Tanya_PhotoStudio_Falloff_Anchors.blend"}:
                    key = secrets.token_hex(16)
                    self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
                    plan.update(preview_id=key, change="Enable face anchors and inward face, hand and foot fades with fixed Genesis samples")
            if "Dense" in Path(bpy.data.filepath).stem:
                ids = np.empty(len(z), dtype=np.int32)
                cloud.attributes["tpc_body_region"].data.foreach_get("value", ids)
                stats = {}
                for region in np.unique(ids):
                    points = xyz.reshape(-1, 3)[ids == region]
                    sample = points[::max(1,len(points)//80)][:80]
                    heights = points[:, 2].copy()
                    order = heights.argsort()
                    heights = heights[order]
                    local = []
                    coincident = 0
                    for center in sample:
                        lo, hi = heights.searchsorted([center[2]-.004, center[2]+.004])
                        nearby = points[order[lo:hi]]
                        delta = nearby-center
                        distances = np.einsum("ij,ij->i", delta, delta)
                        local.append(int(np.sum(distances < .004**2)))
                        coincident += int(np.sum(distances == 0) > 1)
                    stats[str(region)] = [len(points), float(points[:,2].mean()), np.percentile(local,[25,50,75]).tolist(), coincident]
                plan["stats"] = stats
                if (Path(bpy.data.filepath).name == "Tanya_PhotoStudio_Dense_Working.blend"
                        and tree.users == 1 and not tree.nodes.get("Tanya Body Detail")
                        and len(z) == 2604268 and settings.face_microdots):
                    key = secrets.token_hex(16)
                    self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
                    plan.update(preview_id=key, change="Add tangent dots only on regular body regions 1-6, 3 to 7 total per anchor")
                plan["route"] = [(l.from_node.name, l.to_node.name) for l in tree.links
                    if l.from_node.name in {"Follow Deformed Surface","Independent Dot Radius",
                    "Point Cloud Outside Solid Face","Normalize Deformed Sample Normal"}]
            if (Path(bpy.data.filepath).name == "Tanya_PhotoStudio_BodyDensity_Working.blend"
                    and settings.face_microdots and tree.users == 1
                    and tree.nodes.get("Protect Tanya Neck") is None):
                key = secrets.token_hex(16)
                self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
                plan = {"preview_id": key, "change": "Exclude neck region 2 from regular face deletion only"}
            return {**plan, "regions": [counts(tree.nodes["Stored Surface Samples"].inputs["Object"].default_value.data),
                counts(cloud), bpy.context.scene.frame_current],
                "draw": [len(z), float(z.min()), float(z.max()),
                np.histogram(z, bins=20, range=(0,2))[0].tolist(),
                np.unique(radii[:100000])[:5].tolist(),
                [(m.name, list(m.diffuse_color)) for m in cloud.materials if m],
                [n.name for n in tree.nodes if n.type == "SWITCH" and n.inputs[0].default_value]],
                "settings": {k: getattr(settings, k) for k in (
                "point_size", "preview_density", "body_preview_density", "face_microdots",
                "face_preview_density", "body_density", "face_point_size") if hasattr(settings, k)},
                "nodes": {n.name: [n.label, [s.default_value for s in (*n.inputs, *n.outputs)
                    if s.type in {"VALUE", "BOOLEAN", "INT"} and hasattr(s, "default_value")][:6]]
                    for n in tree.nodes if any(w in n.name for w in
                    ("Density Factor", "Requested Fraction", "Dot Radius", "Preview Budget", "Solid Body and Dots", "Microdot Radius"))
                    or "mm away" in n.label}}
        if request == {"action": "portrait_enable_microdots"}:
            require(bpy.app.background and Path(bpy.data.filepath).name == MICRODOT_FILE,
                    "Use the isolated Microdots Face copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "enables_face_microdots": True}
        if request == {"action": "portrait_darken_solid"}:
            require(bpy.app.background and Path(bpy.data.filepath).name == DARK_SOLID_FILE,
                    "Use the isolated solid-overlay copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "changes_solid_material": True}
        if request == {"action": "portrait_solid_dot_overlay"}:
            require(bpy.app.background and Path(bpy.data.filepath).name == OVERLAY_FILE,
                    "Use the isolated overlay copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "joins_existing_solid_and_points": True}
        if request == {"action": "portrait_remove_backing"}:
            require(bpy.app.background and Path(bpy.data.filepath).name == BACKING_REMOVAL_FILE,
                    "Use the isolated backing-removal copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "removes_portrait_backing": True}
        if request == {"action": "portrait_verify_cached"}:
            scene = bpy.context.scene
            require(bpy.app.background and Path(bpy.data.filepath).name == VISIBLE_PORTRAIT_FILE
                    and scene.name == "Tanya Editing", "Use the isolated saved portrait copy.")
            key = secrets.token_hex(16)
            self.previews[key] = (time.monotonic(), bpy.data.filepath, request)
            return {"preview_id": key, "expires_in_seconds": 300, "transient": True}
        if request.get("action") in {"portrait_backing_on", "portrait_backing_off", "portrait_backing_visible"}:
            require(set(request) == {"action"}, "Portrait backing only accepts an action.")
            result = {"signature": _portrait_signature(), "frame": 2, "offset_m": PORTRAIT_OFFSET,
                      "backing": request["action"] != "portrait_backing_off"}
        else:
            result = preview(request)
        key = secrets.token_hex(16)
        self.previews[key] = (time.monotonic(), result["signature"], request)
        return {"preview_id": key, "expires_in_seconds": 300, **result}

    def apply(self, request):
        if not isinstance(request, dict) or set(request) != {"preview_id", "confirmation"}:
            raise RecipeError("invalid_arguments", "Expected preview_id and confirmation.")
        key = request["preview_id"]
        record = self.previews.pop(key, None)
        require(record and request["confirmation"] == key, "A matching preview is required.")
        require(time.monotonic() - record[0] < 300, "The photo-studio preview expired.")
        operation = record[2].get("action")
        if operation in {"stream_build", "stream_preview","nucleus_build","nucleus_subset","nucleus_preview"}:
            from . import stream
            if operation.startswith("nucleus_"): from . import nucleus as stream
            require(record[1] == bpy.data.filepath, "Stream copy changed")
            try:
                return stream.apply(operation)
            except Exception as exc:
                import traceback
                raise RecipeError("stream_failed",traceback.format_exc()[-194:]) from exc
        if operation in {"materialize","materialize_preview"}:
            from . import materialize
            require(bpy.data.filepath == record[1], "Changed materialization copy")
            try:
                return materialize.apply(operation)
            except Exception as exc:
                import traceback
                raise RecipeError("materialize_failed",traceback.format_exc()[-190:]) from exc
        if operation == "portrait_offset_dots_2mm":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == DOT_OFFSET_2MM_FILE,
                    "The isolated copy changed.", "stale_preview")
            return _offset_overlay_dots(2)
        if operation == "portrait_offset_dots":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == DOT_OFFSET_FILE,
                    "The isolated copy changed.", "stale_preview")
            return _offset_overlay_dots()
        if operation == "portrait_body_density":
            if Path(record[1]).name == "Tanya_PhotoStudio_Edge_Working.blend":
                require(bpy.app.background and bpy.data.filepath == record[1], "Expected isolated edge copy.")
                scene = bpy.context.scene
                settings = scene.tanya_pointcloud_settings
                settings.face_density_falloff = True
                settings.face_blend_width_mm = max(30.,settings.face_blend_width_mm)
                require(not scene.get("tpc_falloff_error"),"Face falloff failed")
                return {"state":"applied","width":settings.face_blend_width_mm}
            if Path(record[1]).name == "Tanya_PhotoStudio_Color_Working.blend":
                require(bpy.app.background and bpy.data.filepath == record[1], "Expected isolated color copy.")
                try:
                    import numpy as np
                    from tanya_workspace import tanya_pointcloud as pc
                    scene = bpy.context.scene
                    settings = scene.tanya_pointcloud_settings
                    body = scene.objects[BODY_NAME]
                    settings.face_tint_enabled = True
                    require(body.modifiers["Tanya Solid Blue Points"].node_group.get("tanya_face_tint"),"Tint unavailable")
                    def tinted():
                        geo = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
                        cloud = geo.pointcloud
                        ids = np.asarray(pc._point_attribute_values(cloud,"tpc_body_region"))
                        shader = cloud.materials[0].node_tree
                        ramp = shader.nodes["Face color width"]
                        require(shader.nodes["Baked Color"].inputs["Color"].is_linked, "Missing tint")
                        distance = np.asarray(pc._point_attribute_values(cloud,"tanya_face_color_limit"))
                        mask = distance >= ramp.inputs["From Max"].default_value
                        require(not np.any(ids[mask]>0),"Tint reached body")
                        return int(mask.sum())
                    original = tuple(settings.face_tint_rgb)
                    settings.face_tint_rgb = (.1,.2,.3)
                    results = []
                    for width in (0.,30.,15.):
                        settings.face_tint_width = width
                        results.append(tinted())
                    settings.face_tint_rgb = original
                    require(results[0]>results[2]>results[1]>0,"Unexpected color transition "+str(results))
                    return {"state":"applied","tinted":results}
                except Exception as exc:
                    raise RecipeError("color_error",str(exc)[:350]) from exc
            if Path(record[1]).name == "Tanya_PhotoStudio_Falloff_Anchors.blend":
                require(bpy.app.background and bpy.data.filepath == record[1], "Expected isolated anchor copy.")
                try:
                    return _fixed_falloff(bpy.context.scene)
                except Exception as exc:
                    raise RecipeError("falloff_error",str(exc)[:350]) from exc
            if Path(record[1]).name == "Tanya_PhotoStudio_Falloff_Working.blend":
                require(bpy.app.background and bpy.data.filepath == record[1], "Expected isolated face copy.")
                from tanya_workspace import tanya_pointcloud as pc
                scene = bpy.context.scene
                settings = scene.tanya_pointcloud_settings
                body = scene.objects[BODY_NAME]
                require(scene.frame_current == 19 and settings.face_mask_group == "Tanya Face Mask"
                        and pc._target_object(scene) == body, "Unexpected face target")
                try:
                    count = pc._ensure_face_microdots(scene, body, settings)
                    return {"state":"applied", "anchors":count}
                except Exception as exc:
                    raise RecipeError("face_error",str(exc)[:350]) from exc
            if Path(record[1]).name == "Tanya_PhotoStudio_Dense_Working.blend":
                require(bpy.app.background and bpy.data.filepath == record[1], "Expected isolated dense copy.")
                try:
                    return _dense_body()
                except Exception as exc:
                    raise RecipeError("density_error", str(exc)[:300]) from exc
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(record[1]).name == "Tanya_PhotoStudio_BodyDensity_Working.blend",
                    "Expected isolated density copy.")
            body = bpy.context.scene.objects[BODY_NAME]
            tree = body.modifiers["Tanya Point Cloud Workspace"].node_group
            nodes = tree.nodes
            try:
                filters = [n for n in nodes if n.type == "DELETE_GEOMETRY"]
                matches = [n for n in filters if n.inputs["Selection"].is_linked and
                           n.inputs["Selection"].links[0].from_node.name == "Remove Solid Face and Feature Samples"]
                require(len(matches) == 1, "Filters: " + str([(n.name, n.inputs["Selection"].links[0].from_node.name)
                        for n in filters if n.inputs["Selection"].is_linked])[:500])
                pin = matches[0].inputs["Selection"]
                source = pin.links[0].from_socket
                require(tree.users == 1 and not nodes.get("Protect Tanya Neck")
                        and source.node.name == "Remove Solid Face and Feature Samples",
                        "Unexpected face filter.")
                attr = nodes.new("GeometryNodeInputNamedAttribute")
                attr.data_type = "INT"
                attr.inputs["Name"].default_value = "tpc_body_region"
                compare = nodes.new("FunctionNodeCompare")
                compare.data_type = "INT"
                compare.operation = "NOT_EQUAL"
                compare.inputs["B"].default_value = 2
                gate = nodes.new("FunctionNodeBooleanMath")
                gate.name = "Protect Tanya Neck"
                gate.operation = "AND"
                for i, node in enumerate((attr, compare, gate)):
                    node.location = (200 + 220*i, -2200)
                link = tree.links.new
                link(attr.outputs["Attribute"], compare.inputs["A"])
                link(compare.outputs["Result"], gate.inputs[1])
                link(source, gate.inputs[0])
                link(gate.outputs[0], pin)
                taper = nodes["Taper extra face anchors"].inputs["Selection"]
                protect = nodes.new("FunctionNodeBooleanMath")
                protect.operation = "AND"
                protect.location = (1300, -1700)
                link(taper.links[0].from_socket, protect.inputs[0])
                link(compare.outputs["Result"], protect.inputs[1])
                link(protect.outputs[0], taper)
                tree.update_tag()
                body.update_tag()
                bpy.context.view_layer.update()
                return {"state": "applied", "protected_region": 2}
            except Exception as exc:
                raise RecipeError("density_error", str(exc)[:500]) from exc
        if operation == "portrait_enable_microdots":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == MICRODOT_FILE,
                    "The isolated copy changed.", "stale_preview")
            from tanya_workspace import motion, tanya_performance_controller as perf
            from tanya_workspace import tanya_pointcloud as pc

            scene = bpy.context.scene
            if scene.get("tanya_performance_mode", "LIVE") == "CACHED":
                perf.set_mode(bpy.context, "LIVE")
            settings = scene.tanya_pointcloud_settings
            settings.body_target = "ORIGINAL"
            body = scene.objects[BODY_NAME]
            require(pc._sample_object(body), "The committed body point samples are missing.")
            if not pc._face_mask_is_ready(body, settings.face_mask_group):
                require(pc._face_mask_is_ready(body, pc.FACE_MASK_GROUP_DEFAULT),
                        "The original mesh has no populated Tanya Face Mask.")
                settings.face_mask_group = pc.FACE_MASK_GROUP_DEFAULT
            if not settings.point_mode:
                settings.point_mode = True
            require(settings.point_mode,
                    scene.get("tanya_pointcloud_status", "Point Mode could not be enabled."))
            if not settings.face_microdots:
                settings.face_microdots = True
            count = int(body.get("tanya_pointcloud_face_microdot_count", 0))
            require(settings.face_microdots and count > 0,
                    scene.get("tanya_pointcloud_status", "Microdots Face setup did not finish."))
            return {"state": "applied", "face_dots": count, "bake_blocker": motion.blocked(scene)}
        if operation == "portrait_darken_solid":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == DARK_SOLID_FILE,
                    "The isolated copy changed.", "stale_preview")
            body = bpy.context.scene.objects.get(BODY_NAME)
            modifier = body.modifiers.get("Tanya Point Cloud Workspace") if body else None
            tree = modifier.node_group if modifier else None
            require(tree and tree.nodes.get("Tanya Solid Body and Dots"),
                    "The solid and dot overlay is missing.")
            selector = tree.nodes["Fail Closed to Body Mesh"]
            join = tree.nodes["Tanya Solid Body and Dots"]
            solid = selector.inputs["False"].links[0].from_socket
            link = next((item for item in join.inputs[0].links if item.from_socket == solid), None)
            require(link, "The solid mesh branch is missing from the overlay.")
            material = bpy.data.materials.new("Tanya Solid Body · Dark Blue")
            material.diffuse_color = (0.008, 0.022, 0.065, 1)
            material.use_nodes = True
            bsdf = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
            bsdf.inputs["Base Color"].default_value = material.diffuse_color
            bsdf.inputs["Roughness"].default_value = 0.9
            bsdf.inputs["Specular IOR Level"].default_value = 0.12
            bsdf.inputs["Emission Color"].default_value = material.diffuse_color
            bsdf.inputs["Emission Strength"].default_value = 0.35
            assignment = tree.nodes.new("GeometryNodeSetMaterial")
            assignment.name = "Dark Blue Solid Body"
            assignment.inputs["Material"].default_value = material
            tree.links.remove(link)
            tree.links.new(solid, assignment.inputs["Geometry"])
            tree.links.new(assignment.outputs[0], join.inputs[0])
            return {"state": "applied", "material": material.name}
        if operation == "portrait_solid_dot_overlay":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == OVERLAY_FILE,
                    "The isolated copy changed.", "stale_preview")
            scene = bpy.context.scene
            body = scene.objects.get(BODY_NAME)
            require(body and scene.get("tanya_performance_mode", "LIVE") == "LIVE",
                    "The Genesis body must be in Live mode.")
            modifier = body.modifiers.get("Tanya Point Cloud Workspace")
            tree = modifier.node_group if modifier else None
            require(tree, "Genesis Point Cloud Workspace is missing.")
            selector = tree.nodes.get("Fail Closed to Body Mesh")
            gate = tree.nodes.get("Require Point Mode and Matching Topology")
            require(selector and gate and selector.inputs["True"].is_linked
                    and selector.inputs["False"].is_linked and gate.inputs[1].is_linked,
                    "The existing solid, dot and topology branches must be connected.")
            dots = selector.inputs["True"].links[0].from_socket
            solid = selector.inputs["False"].links[0].from_socket
            topology = gate.inputs[1].links[0].from_socket
            join = tree.nodes.new("GeometryNodeJoinGeometry")
            join.name = "Tanya Solid Body and Dots"
            tree.links.new(solid, join.inputs[0])
            tree.links.new(dots, join.inputs[0])
            tree.links.new(join.outputs[0], selector.inputs["True"])
            tree.links.new(topology, selector.inputs["Switch"])
            output = next(node for node in tree.nodes if node.type == "GROUP_OUTPUT" and node.is_active_output)
            tree.links.new(selector.outputs[0], output.inputs["Geometry"])
            if "forge_portrait_backing" in scene:
                del scene["forge_portrait_backing"]
            return {"state": "applied", "body": body.name, "group": tree.name}
        if operation == "portrait_remove_backing":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == BACKING_REMOVAL_FILE,
                    "The isolated copy changed.", "stale_preview")
            scene = bpy.context.scene
            trees = set()
            for obj in scene.objects:
                for modifier in obj.modifiers:
                    tree = modifier.node_group if modifier.type == "NODES" else None
                    if tree and tree.nodes.get(PORTRAIT_SWITCH):
                        trees.add(tree)
                    elif tree and modifier.name == "Tanya Cached Portrait Backing":
                        output = next(node for node in tree.nodes if node.type == "GROUP_OUTPUT")
                        for link in list(output.inputs["Geometry"].links):
                            tree.links.remove(link)
            for tree in trees:
                toggle = tree.nodes[PORTRAIT_SWITCH]
                for link in list(toggle.inputs["True"].links):
                    tree.links.remove(link)
                toggle.inputs["Switch"].default_value = False
            if "forge_portrait_backing" in scene:
                del scene["forge_portrait_backing"]
            require(trees, "No portrait backing branch was found in this saved copy.")
            return {"state": "applied", "disabled_groups": sorted(tree.name for tree in trees)}
        if operation == "portrait_verify_cached":
            require(bpy.app.background and bpy.data.filepath == record[1]
                    and Path(bpy.data.filepath).name == VISIBLE_PORTRAIT_FILE,
                    "The isolated portrait file changed.", "stale_preview")
            from tanya_workspace import motion

            scene = bpy.context.scene
            require(not motion.ACTIVE and not motion.JOB, "Finish the active motion task first.")
            try:
                state = motion.play(scene, 30)
                backing = state.get("portrait_backing")
                require(backing and not backing.hide_viewport, "Cache has no visible backing mesh.")
                scene.frame_set(min(scene.frame_current + 1, scene.frame_preview_end))
                require(motion.ACTIVE is state, "Cached playback stopped during frame evaluation.")
                return {"state": "verified", "frame": scene.frame_current,
                        "backing": backing.name, "points": len(state["points"].data.points)}
            finally:
                motion.stop()
        if operation in {"portrait_backing_on", "portrait_backing_off", "portrait_backing_visible"}:
            require(_portrait_signature() == record[1], "Portrait changed after preview.", "stale_preview")
            if operation == "portrait_backing_visible":
                return _portrait_make_visible()
            return _portrait_apply(operation == "portrait_backing_on")
        require(_signature() == record[1], "Scene changed after preview; inspect and preview again.", "stale_preview")
        try:
            operation = record[2].get("action")
            if operation == "build":
                return {"state": "applied", **_build()}
            return _configure(record[2])
        except Exception as exc:
            frames = traceback.extract_tb(exc.__traceback__)
            location = f" at {frames[-1].name}:{frames[-1].lineno}" if frames else ""
            raise RecipeError(
                "photo_studio_build_failed",
                f"{type(exc).__name__}{location}: {str(exc)[:200]}",
            ) from exc
