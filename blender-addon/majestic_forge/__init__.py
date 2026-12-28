# SPDX-License-Identifier: MIT
# ruff: noqa: E402
"""Original ForgeMCP Blender adapter, using only bpy and stdlib."""

import atexit
import hmac
import importlib
import json
import os
import secrets
import socket
import sys
import time
from pathlib import Path

import bpy
import bpy.utils.previews

# Blender can replace an installed package while retaining its child modules.
# Reload dependencies before dependents so cached old modules cannot break imports.
# Blender unregisters an enabled add-on before reloading its package.
MODULE_RELOAD_ORDER = (
    "security",
    "materials",
    "geometry_capacity",
    "automation",
    "rigging",
    "character_inspection",
    "geometry_nodes",
    "pose_cleanup",
    "photo_studio",
    "visual",
    "topology",
    "mesh_repair",
    "ui_mesh_repair",
    "autorigpro",
    "arp_reference",
    "cad_schema",
    "cad_validation",
    "cad_sketcher",
    "cad_loft",
    "creative",
    "origin",
    "skinning",
    "exporting",
    "importing",
    "transfer_ui",
    "ui_diagnostics",
)
for _module_name in MODULE_RELOAD_ORDER:
    _cached_module = sys.modules.get(f"{__name__}.{_module_name}")
    if _cached_module is not None:
        importlib.reload(_cached_module)

from . import (
    autorigpro,
    cad_sketcher,
    character_inspection,
    creative,
    geometry_nodes,
    mesh_repair,
    origin,
    photo_studio,
    pose_cleanup,
    topology,
    transfer_ui,
    ui_diagnostics,
    ui_mesh_repair,
    visual,
)
from .automation import (
    RecipeError,
    SceneAutomation,
    animation_info,
    mesh_edge_info,
    mesh_face_vertices_info,
    mesh_geometry_info,
    mesh_uv_info,
    object_info,
    scene_objects,
)
from .exporting import StaticMeshExporter
from .geometry_capacity import (
    DEFAULT_DIAGNOSTIC_MEMORY_MIB,
    MAX_DIAGNOSTIC_MEMORY_MIB,
    MAX_DIAGNOSTIC_SECONDS,
    MAX_GEOMETRY_ELEMENTS,
    MIN_DIAGNOSTIC_MEMORY_MIB,
    GeometryLimits,
)
from .importing import StaticMeshImporter
from .materials import material_info
from .rigging import rig_info
from .security import protect_path
from .skinning import skin_info

bl_info = {
    "name": "ForgeMCP",
    "author": "Majestic Creations",
    "version": (0, 2, 54),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar > ForgeMCP; Preferences > Add-ons",
    "description": "Authenticated native inspection and reviewed scene recipes for ForgeMCP",
    "category": "Development",
}
_bridge = None
_ui_registered = False
_exit_registered = False
_next_redraw = 0.0
ADDON_VERSION = "0.2.54-alpha.1"
BRIDGE_PROTOCOL_VERSION = 1
TRANSFER_CONTRACT_VERSION = 1
_logo_previews = None
_banner_previews = None


def _load_logo():
    global _logo_previews
    if _logo_previews is None:
        previews = bpy.utils.previews.new()
        try:
            previews.load("logo", str(Path(__file__).parent / "resources" / "logo.png"), "IMAGE")
        except Exception:
            bpy.utils.previews.remove(previews)
            raise
        _logo_previews = previews


def _draw_logo(layout):
    if _logo_previews is not None:
        layout.template_icon(icon_value=_logo_previews["logo"].icon_id, scale=6.0)


def _load_banner():
    global _banner_previews
    if _banner_previews is None:
        previews = bpy.utils.previews.new()
        try:
            previews.load(
                "banner", str(Path(__file__).parent / "resources" / "banner.png"), "IMAGE"
            )
        except Exception:
            bpy.utils.previews.remove(previews)
            raise
        _banner_previews = previews


def _draw_banner(layout):
    if _banner_previews is not None:
        row = layout.row(align=True)
        row.alignment = "CENTER"
        row.template_icon(icon_value=_banner_previews["banner"].icon_id, scale=10.0)


MAX_REQUEST_BYTES = 512 * 1024


def parse_request(raw):
    if len(raw) > MAX_REQUEST_BYTES:
        raise ValueError("Request too large")
    depth = 0
    in_string = escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                in_string = False
        elif byte == 34:
            in_string = True
        elif byte in (123, 91):
            depth += 1
            # Native shader RGBA/vector defaults need nine containers in the
            # protocol envelope. Keep a fixed bound rather than unbounded parsing.
            if depth > 9:
                raise ValueError("Request nesting too deep")
        elif byte in (125, 93):
            depth -= 1
            if depth < 0:
                raise ValueError("Unbalanced JSON")
    if depth or in_string:
        raise ValueError("Incomplete JSON")

    def fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON field")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError("Non-finite JSON number")

    return json.loads(raw, object_pairs_hook=fields, parse_constant=invalid_constant)


class Bridge:
    def __init__(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.bind(("127.0.0.1", 0))
        self.host, self.port = self.listener.getsockname()[:2]
        self.listener.listen(16)
        self.listener.setblocking(False)
        self.clients = []
        self.token = secrets.token_hex(32)
        self.session_id = f"blender-{os.getpid()}"
        self.last_request = None
        self.automation = SceneAutomation()
        root = Path(
            os.environ.get(
                "FORGE_BLENDER_SESSION_DIR",
                str(
                    Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MajesticForge" / "sessions"
                ),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        try:
            protect_path(root)
        except OSError:
            self.listener.close()
            raise
        self.registration = root / f"{self.session_id}.json"
        self.exporter = StaticMeshExporter(root / "transfers" / self.session_id)
        self.importer = StaticMeshImporter(root / "transfers" / self.session_id)
        self.creative = creative.CreativeAutomation(root / "renders" / self.session_id)
        self.origin = origin.OriginToGeometry()
        self.autorigpro = autorigpro.AutoRigProAutomation()
        self.cad_sketcher = cad_sketcher.CADSketcherAutomation()
        self.pose_cleanup = pose_cleanup.PoseCleanup()
        self.photo_studio = photo_studio.PhotoStudioAutomation()
        self.geometry_nodes = geometry_nodes.GeometryNodeAutomation()
        self.images = self.creative.images
        self.topology_jobs = topology.TopologyJobManager()
        self.mesh_repair_jobs = mesh_repair.MeshRepairJobManager()
        data = {
            "protocol_version": BRIDGE_PROTOCOL_VERSION,
            "session_id": self.session_id,
            "kind": "blender",
            "host": self.host,
            "port": self.port,
            "pid": os.getpid(),
            "token": self.token,
        }
        temporary = self.registration.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(data), encoding="utf-8")
            protect_path(temporary)
            temporary.replace(self.registration)
        except Exception:
            self.listener.close()
            raise

    def reply(self, raw):
        request_id = None
        try:
            request = parse_request(raw)
            if not isinstance(request, dict):
                raise ValueError("Expected a JSON object.")
            request_id = request.get("request_id")
            if (
                type(request.get("protocol_version")) is not int
                or request.get("protocol_version") != BRIDGE_PROTOCOL_VERSION
                or not isinstance(request_id, str)
                or not 1 <= len(request_id) <= 128
            ):
                raise ValueError("Unsupported protocol or request identifier.")
            token = request.get("token")
            if not isinstance(token, str) or not hmac.compare_digest(token, self.token):
                return self.error(request_id, "unauthorized", "Session authentication failed.")
            self.last_request = time.monotonic()
            command = request.get("command")
            if _maintenance_active and command not in {
                "health", "scene_info", "object_info", "rig_info", "material_info", "creative_properties",
                "pose_cleanup_preview", "pose_cleanup_apply", "creative_preview", "creative_apply",
                "photo_studio_preview", "photo_studio_apply", "render_job_info", "render_image",
                "image_chunk", "image_release",
            }:
                return self.error(request_id, "command_not_allowed", "Maintenance worker only.")
            if (_maintenance_active and command == "creative_preview"
                    and request.get("args", {}).get("request", {}).get("action") not in {"save_copy", "render"}):
                return self.error(request_id, "command_not_allowed", "Only save_copy and render are supported.")
            if _maintenance_active and command == "creative_apply":
                preview_id = request.get("args", {}).get("preview_id", "")
                planned = self.creative.previews.get(preview_id, {}).get("request", {})
                if planned.get("action") not in {"save_copy", "render"}:
                    return self.error(request_id, "command_not_allowed", "Only save_copy and render are supported.")
            if not isinstance(request.get("args", {}), dict):
                return self.error(request_id, "invalid_arguments", "args must be an object.")
            if command == "health":
                data = {
                    "adapter": "ForgeMCP Blender",
                    "bridge_protocol_version": BRIDGE_PROTOCOL_VERSION,
                    "transfer_contract_version": TRANSFER_CONTRACT_VERSION,
                    "version": ADDON_VERSION,
                    "blender_version": bpy.app.version_string,
                    "read_only": False,
                    "capabilities": ["scene_info", "object_info", "object_catalog", "animation_info", "mesh_geometry_info", "mesh_edge_info", "mesh_uv_info", "material_info", "rig_info", "skin_info", "scene_preview", "scene_apply", "export_preview", "export_apply", "binding_info", "binding_commit_preview", "binding_commit_apply", "import_preview", "import_apply", "command_catalog", "command_schema", "rna_catalog", "rna_schema", "creative_properties", "creative_preview", "creative_apply", "render_job_info", "render_job_cancel", "photo_studio_preview", "photo_studio_apply"],
                }
                data["capabilities"].extend([
                    "viewport_capture", "render_image", "image_chunk", "image_release",
                    "mesh_topology_info", "mesh_face_vertices_info",
                    "mesh_topology_job_start", "mesh_topology_job_status",
                    "mesh_topology_job_cancel",
                    "mesh_auto_repair_start", "mesh_auto_repair_status",
                    "mesh_auto_repair_cancel",
                    "autorigpro_preview", "autorigpro_apply",
                    "cad_sketch_info", "cad_sketch_preview", "cad_sketch_apply", "cad_loft_preview",
                    "geometry_node_groups", "geometry_node_group_info", "geometry_nodes_preview",
                    "geometry_nodes_apply", "character_info", "pose_cleanup_preview", "pose_cleanup_apply",
                    "origin_preview", "origin_apply",
                ])
            elif command == "viewport_capture":
                data = visual.capture_viewport(request.get("args", {}), self.images)
            elif command == "mesh_face_vertices_info":
                args = request.get("args", {})
                if (set(args) - {"name", "face_index", "corner_start", "corner_count"}
                        or not {"name", "face_index"} <= set(args)):
                    raise RecipeError("invalid_arguments", "Expected a mesh name, face index, and bounded corner page.")
                data = mesh_face_vertices_info(
                    args["name"], args["face_index"], args.get("corner_start", 0),
                    args.get("corner_count", 128),
                )
            elif command in {"mesh_topology_job_start", "mesh_topology_job_status", "mesh_topology_job_cancel"}:
                args = request.get("args", {})
                if command == "mesh_topology_job_start":
                    if (set(args) - {"name", "include_evaluated", "include_duplicate_detection"}
                            or "name" not in args):
                        raise RecipeError("invalid_arguments", "Expected a mesh name and optional topology diagnostic flags.")
                    active_repair = self.mesh_repair_jobs.active_job_id
                    if active_repair and self.mesh_repair_jobs.jobs.get(active_repair, {}).get("status") in {"queued", "running", "cancelling"}:
                        raise RecipeError("diagnostic_busy", "Wait for the active mesh repair before starting topology diagnostics.")
                    preferences = _preferences(bpy.context)
                    limits = GeometryLimits.from_preferences(preferences)
                    data = self.topology_jobs.start(
                        args["name"], limits,
                        include_evaluated=args.get("include_evaluated", False),
                        include_duplicate_detection=args.get("include_duplicate_detection", False),
                    )
                elif command == "mesh_topology_job_status" and set(args) == {"job_id"}:
                    data = self.topology_jobs.status(args["job_id"])
                elif command == "mesh_topology_job_cancel" and set(args) == {"job_id", "confirmation"}:
                    data = self.topology_jobs.cancel(args["job_id"], args["confirmation"])
                else:
                    raise RecipeError("invalid_arguments", "Expected exact topology diagnostic job fields.")
            elif command in {
                "mesh_auto_repair_start", "mesh_auto_repair_status", "mesh_auto_repair_cancel",
                "mesh_diagnostics_start", "mesh_diagnostics_status", "mesh_diagnostics_cancel",
            }:
                args = request.get("args", {})
                if command in {"mesh_auto_repair_start", "mesh_diagnostics_start"} and set(args) == {"name"}:
                    active_topology = self.topology_jobs.active_job_id
                    if active_topology and self.topology_jobs.jobs.get(active_topology, {}).get("status") in {"queued", "capturing", "running", "cancelling"}:
                        raise RecipeError("diagnostic_busy", "Wait for the active topology diagnostic before starting mesh analysis or repair.")
                    data = self.mesh_repair_jobs.start(
                        args["name"], GeometryLimits.from_preferences(_preferences(bpy.context)),
                        mode="analyze" if command == "mesh_diagnostics_start" else "repair",
                    )
                elif command in {"mesh_auto_repair_status", "mesh_diagnostics_status"} and set(args) == {"job_id"}:
                    data = self.mesh_repair_jobs.status(args["job_id"])
                elif command in {"mesh_auto_repair_cancel", "mesh_diagnostics_cancel"} and set(args) == {"job_id", "confirmation"}:
                    data = self.mesh_repair_jobs.cancel(args["job_id"], args["confirmation"])
                else:
                    raise RecipeError("invalid_arguments", "Expected exact mesh repair job fields.")
            elif command in {"image_chunk", "image_release", "render_image", "mesh_topology_info"}:
                args = request.get("args", {})
                if command == "image_chunk" and set(args) == {"capture_id", "offset", "length"}:
                    data = self.images.chunk(**args)
                elif command == "image_release" and set(args) == {"capture_id"}:
                    data = self.images.release(**args)
                elif command == "render_image" and set(args) in ({"job_id"}, {"job_id", "frame"}):
                    data = self.creative.render_image(**args)
                elif command == "mesh_topology_info" and set(args) == {"name"}:
                    from .topology import mesh_topology_info
                    data = mesh_topology_info(**args)
                else:
                    raise RecipeError("invalid_arguments", "Expected exact image/topology command fields.")
            elif command == "scene_info":
                scene = bpy.context.scene
                if scene is None:
                    return self.error(
                        request_id, "scene_not_ready", "No active scene is available."
                    )
                types = {}
                for obj in scene.objects:
                    types[obj.type] = types.get(obj.type, 0) + 1
                objects = [
                    {"name": obj.name, "type": obj.type} for obj in list(scene.objects)[:200]
                ]
                data = {
                    "blender_version": bpy.app.version_string,
                    "file": bpy.data.filepath,
                    "scene_name": scene.name,
                    "units": [scene.unit_settings.system, scene.unit_settings.scale_length],
                    "mode": bpy.context.mode,
                    "active_object": bpy.context.view_layer.objects.active.name if bpy.context.view_layer.objects.active else None,
                    "object_count": len(scene.objects),
                    "object_types": types,
                    "objects": objects,
                    "truncated": len(scene.objects) > len(objects),
                    "frame_start": scene.frame_start,
                    "frame_end": scene.frame_end,
                    "frame_current": scene.frame_current,
                    "fps": scene.render.fps,
                    "fps_base": scene.render.fps_base,
                    "effective_fps": scene.render.fps / scene.render.fps_base,
                    "addon_version": ADDON_VERSION,
                }
            elif command == "object_catalog":
                args = request.get("args", {})
                fields = {"name_contains", "object_type", "parent_name", "roots_only", "offset", "limit"}
                if set(args) - fields:
                    raise RecipeError("invalid_arguments", "Unknown object-catalog filters.")
                data = scene_objects(**args)
            elif command == "object_info":
                data = object_info(request.get("args", {}).get("name"))
            elif command == "animation_info":
                args = request.get("args", {})
                if set(args) - {"name", "curve_start", "curve_count", "keyframe_start", "keyframe_count"} or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected an object name and optional bounded Action curve/keyframe pages.")
                data = animation_info(args["name"], args.get("curve_start", 0),
                    args.get("curve_count", 16), args.get("keyframe_start", 0),
                    args.get("keyframe_count", 64))
            elif command == "mesh_geometry_info":
                args = request.get("args", {})
                if set(args) - {"name", "vertex_start", "vertex_count", "face_start", "face_count"} or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected a mesh name and optional bounded vertex/face pages.")
                data = mesh_geometry_info(args["name"], args.get("vertex_start", 0),
                    args.get("vertex_count", 128), args.get("face_start", 0), args.get("face_count", 128))
            elif command == "mesh_edge_info":
                args = request.get("args", {})
                if set(args) - {"name", "edge_start", "edge_count"} or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected a mesh name and optional bounded edge page.")
                data = mesh_edge_info(args["name"], args.get("edge_start", 0), args.get("edge_count", 128))
            elif command == "mesh_uv_info":
                args = request.get("args", {})
                if set(args) - {"name", "layer_name", "loop_start", "loop_count"} or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected a mesh name and optional UV layer/page.")
                data = mesh_uv_info(args["name"], args.get("layer_name", ""),
                    args.get("loop_start", 0), args.get("loop_count", 128))
            elif command == "rig_info":
                args = request.get("args", {})
                allowed = {"name", "include_weights", "include_evaluated", "max_bones", "bone_start", "bone_count"}
                if set(args) - allowed or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected an armature name and bounded bone-page options.")
                data = rig_info(
                    args["name"], args.get("include_weights", False), args.get("include_evaluated", False),
                    args.get("max_bones", 2048), args.get("bone_start", 0), args.get("bone_count", 256),
                )
            elif command == "geometry_node_groups":
                args = request.get("args", {})
                if set(args) - {"group_start", "group_count"}:
                    raise RecipeError("invalid_arguments", "Expected only a bounded Geometry Nodes group page.")
                data = geometry_nodes.list_geometry_node_groups(
                    args.get("group_start", 0), args.get("group_count", 64),
                )
            elif command == "geometry_node_group_info":
                args = request.get("args", {})
                if set(args) - {"name", "modifier_start", "modifier_count"} or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected an exact Geometry Nodes group name and optional modifier page.")
                data = geometry_nodes.inspect_geometry_node_group(
                    args["name"], args.get("modifier_start", 0), args.get("modifier_count", 128),
                )
            elif command == "geometry_nodes_preview":
                args = request.get("args", {})
                if set(args) != {"request"}:
                    raise RecipeError("invalid_arguments", "Expected one typed Geometry Nodes recipe.")
                data = self.geometry_nodes.preview(args["request"])
            elif command == "geometry_nodes_apply":
                args = request.get("args", {})
                if set(args) != {"preview_id", "confirmation"}:
                    raise RecipeError("invalid_arguments", "Expected the reviewed preview ID and confirmation.")
                data = self.geometry_nodes.apply(args["preview_id"], args["confirmation"])
            elif command == "photo_studio_preview":
                args = request.get("args", {})
                data = self.photo_studio.preview(args.get("request", {}))
            elif command == "photo_studio_apply":
                data = self.photo_studio.apply(request.get("args", {}))
            elif command == "pose_cleanup_preview":
                data = self.pose_cleanup.preview(request.get("args", {}))
            elif command == "pose_cleanup_apply":
                data = self.pose_cleanup.apply(request.get("args", {}))
            elif command == "character_info":
                args = request.get("args", {})
                allowed = {
                    "name", "shape_key_start", "shape_key_count", "driver_start", "driver_count",
                    "nla_track_start", "nla_track_count", "action_start", "action_count",
                    "include_visibility", "include_evaluated",
                }
                if set(args) - allowed or "name" not in args:
                    raise RecipeError("invalid_arguments", "Expected a character object and bounded inspection pages.")
                data = character_inspection.inspect_character(
                    args["name"], args.get("shape_key_start", 0), args.get("shape_key_count", 128),
                    args.get("driver_start", 0), args.get("driver_count", 64),
                    args.get("nla_track_start", 0), args.get("nla_track_count", 64),
                    args.get("action_start", 0), args.get("action_count", 128),
                    args.get("include_visibility", True), args.get("include_evaluated", False),
                )
            elif command == "skin_info":
                args = request.get("args", {})
                if "name" not in args or set(args) - {"name", "vertex_start", "vertex_count"}:
                    raise RecipeError("invalid_arguments", "Expected a mesh name and bounded vertex range.")
                data = skin_info(args["name"], args.get("vertex_start", 0), args.get("vertex_count", 128))
            elif command == "material_info":
                args = request.get("args", {})
                if set(args) != {"name"}:
                    raise RecipeError("invalid_arguments", "Expected only a material name.")
                try:
                    data = material_info(args["name"])
                except ValueError as error:
                    raise RecipeError("invalid_arguments", str(error)) from error
            elif command == "scene_preview":
                data = self.automation.preview(request.get("args", {}).get("recipe"))
            elif command == "scene_apply":
                args = request.get("args", {})
                data = self.automation.apply(args.get("preview_id"), args.get("confirmation"))
            elif command in {"origin_preview", "origin_apply"}:
                args = request.get("args", {})
                function, fields = {
                    "origin_preview": (self.origin.preview, {"name"}),
                    "origin_apply": (self.origin.apply, {"preview_id", "confirmation"}),
                }[command]
                if set(args) != fields:
                    raise RecipeError("invalid_arguments", "Expected one exact mesh name or one reviewed preview confirmation.")
                try:
                    data = function(**args)
                except RecipeError:
                    raise
                except Exception as error:
                    detail = " ".join(str(error).split())[:160]
                    raise RecipeError(
                        "origin_apply_failed",
                        f"Blender origin adapter failed ({type(error).__name__}: {detail}); inspect the disposable scene before retrying.",
                    ) from None
            elif command in {"command_catalog", "command_schema", "rna_catalog", "rna_schema", "creative_properties", "creative_preview", "creative_apply", "render_job_info", "render_job_cancel", "autorigpro_preview", "autorigpro_apply"}:
                args = request.get("args", {})
                functions = {
                    "command_catalog": (creative.list_commands, {"query", "offset", "limit"}),
                    "command_schema": (creative.inspect_command, {"identifier"}),
                    "rna_catalog": (creative.list_types, {"query", "offset", "limit"}),
                    "rna_schema": (creative.inspect_type, {"name"}),
                    "creative_properties": (creative.inspect_properties, {"target"}),
                    "creative_preview": (self.creative.preview, {"request"}),
                    "creative_apply": (self.creative.apply, {"preview_id", "confirmation"}),
                    "render_job_info": (self.creative.job_info, {"job_id"}),
                    "render_job_cancel": (self.creative.cancel_job, {"job_id", "confirmation"}),
                    "autorigpro_preview": (self.autorigpro.preview, {"request"}),
                    "autorigpro_apply": (self.autorigpro.apply, {"preview_id", "confirmation"}),
                }
                function, fields = functions[command]
                optional = command in {"command_catalog", "rna_catalog"}
                if set(args) - fields or (not optional and set(args) != fields):
                    raise RecipeError("invalid_arguments", "Expected exact creative command arguments.")
                data = function(**args)
            elif command in {"cad_sketch_info", "cad_sketch_preview", "cad_sketch_apply", "cad_loft_preview"}:
                args = request.get("args", {})
                function, fields = {
                    "cad_sketch_info": (cad_sketcher.inspect, {"name"}),
                    "cad_sketch_preview": (self.cad_sketcher.preview, {"request"}),
                    "cad_loft_preview": (self.cad_sketcher.preview_loft, {"request"}),
                    "cad_sketch_apply": (self.cad_sketcher.apply, {"preview_id", "confirmation"}),
                }[command]
                if set(args) != fields:
                    raise RecipeError("invalid_arguments", "Expected exact CAD Sketcher command arguments")
                data = function(**args)
            elif command == "import_preview":
                data = self.importer.preview(request.get("args", {}))
            elif command == "import_apply":
                args = request.get("args", {})
                if set(args) != {"preview_id", "confirmation"}:
                    raise RecipeError("invalid_arguments", "Expected preview ID and confirmation.")
                data = self.importer.apply(args["preview_id"], args["confirmation"])
            elif command == "export_preview":
                args = request.get("args", {})
                if set(args) != {"name"}:
                    raise RecipeError("invalid_arguments", "Expected only an exact source mesh name.")
                data = self.exporter.preview(args["name"])
            elif command == "binding_info":
                args = request.get("args", {})
                if set(args) != {"name"}:
                    raise RecipeError("invalid_arguments", "Expected only an exact source mesh name.")
                data = self.exporter.binding_info(args["name"])
            elif command == "binding_commit_preview":
                args = request.get("args", {})
                if set(args) != {"name", "binding_id", "source_revision_sha256", "expected_previous_revision_sha256"}:
                    raise RecipeError("invalid_arguments", "Expected exact object, binding and revision identities.")
                data = self.exporter.binding_commit_preview(args["name"], args["binding_id"],
                    args["source_revision_sha256"], args["expected_previous_revision_sha256"])
            elif command == "binding_commit_apply":
                args = request.get("args", {})
                if set(args) != {"preview_id", "confirmation"}:
                    raise RecipeError("invalid_arguments", "Expected binding-baseline preview ID and confirmation.")
                data = self.exporter.binding_commit_apply(args["preview_id"], args["confirmation"])
            elif command == "export_apply":
                args = request.get("args", {})
                if set(args) != {"preview_id", "confirmation"}:
                    raise RecipeError("invalid_arguments", "Expected export preview ID and confirmation.")
                data = self.exporter.apply(args["preview_id"], args["confirmation"])
            else:
                return self.error(request_id, "command_not_allowed", "Command is not allowlisted.")
            return {"ok": True, "request_id": request_id, "data": data}
        except (RecipeError, mesh_repair.MeshRepairError, mesh_repair.TopologyError, visual.ImageError) as error:
            return self.error(request_id, error.code, str(error))
        except (ValueError, TypeError, UnicodeError, RecursionError):
            return self.error(
                request_id if isinstance(request_id, str) else None,
                "invalid_request",
                "Expected a valid protocol-v1 JSON request.",
            )
        except Exception:
            return self.error(request_id, "inspection_failed", "Blender scene inspection failed.")

    @staticmethod
    def error(request_id, code, message):
        return {"ok": False, "request_id": request_id, "error": {"code": code, "message": message}}

    def tick(self):
        # Invoked by bpy.app.timers on Blender's main thread. No background bpy access.
        self.images.expire()
        for _ in range(max(0, 16 - len(self.clients))):
            try:
                client, _ = self.listener.accept()
                client.setblocking(False)
                self.clients.append(
                    {
                        "socket": client,
                        "input": bytearray(),
                        "output": b"",
                        "started": time.monotonic(),
                    }
                )
            except BlockingIOError:
                break
            except OSError:
                break
        for client in list(self.clients):
            close = time.monotonic() - client["started"] > 10
            try:
                if not close and not client["output"]:
                    try:
                        data = client["socket"].recv(4096)
                        if not data:
                            close = True
                        client["input"].extend(data)
                    except BlockingIOError:
                        pass
                    if len(client["input"]) > MAX_REQUEST_BYTES:
                        close = True
                    if not close and b"\n" in client["input"]:
                        raw = bytes(client["input"]).split(b"\n", 1)[0]
                        client["output"] = json.dumps(self.reply(raw)).encode() + b"\n"
                        client["started"] = time.monotonic()
                        if len(client["output"]) > 1024 * 1024:
                            client["output"] = (
                                json.dumps(
                                    self.error(
                                        None, "response_too_large", "Response exceeds limit."
                                    )
                                ).encode()
                                + b"\n"
                            )
                if not close and client["output"]:
                    try:
                        sent = client["socket"].send(client["output"])
                        client["output"] = client["output"][sent:]
                        close = not client["output"]
                    except BlockingIOError:
                        pass
            except OSError:
                close = True
            if close:
                client["socket"].close()
                self.clients.remove(client)
        self.topology_jobs.tick()
        self.mesh_repair_jobs.tick()
        return 0.02

    def close(self):
        self.topology_jobs.close()
        self.mesh_repair_jobs.close()
        self.images.close()
        for client in self.clients:
            client["socket"].close()
        self.clients.clear()
        self.listener.close()
        self.registration.unlink(missing_ok=True)


def _tick():
    global _next_redraw
    if not _bridge:
        return None
    interval = _bridge.tick()
    if time.monotonic() >= _next_redraw:
        _next_redraw = time.monotonic() + 1
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    return interval


def _preferences(context):
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def start_bridge():
    global _bridge
    if _bridge is not None:
        return
    bridge = Bridge()
    try:
        bpy.app.timers.register(_tick, first_interval=0.02, persistent=True)
    except Exception:
        bridge.close()
        raise
    _bridge = bridge


def stop_bridge():
    global _bridge
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _bridge:
        _bridge.close()
        _bridge = None


class MAJESTICFORGE_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    auto_start: bpy.props.BoolProperty(
        name="Start bridge when add-on is enabled",
        description="Automatically start the authenticated local bridge when this add-on loads",
        default=True,
    )

    geometry_max_vertices: bpy.props.IntProperty(
        name="Maximum vertices",
        description="Read-only mesh inspection capacity per mesh",
        default=MAX_GEOMETRY_ELEMENTS,
        min=1,
        max=MAX_GEOMETRY_ELEMENTS,
    )
    geometry_max_edges: bpy.props.IntProperty(
        name="Maximum edges",
        description="Read-only mesh inspection capacity per mesh",
        default=MAX_GEOMETRY_ELEMENTS,
        min=1,
        max=MAX_GEOMETRY_ELEMENTS,
    )
    geometry_max_faces: bpy.props.IntProperty(
        name="Maximum faces",
        description="Read-only mesh inspection capacity per mesh",
        default=MAX_GEOMETRY_ELEMENTS,
        min=1,
        max=MAX_GEOMETRY_ELEMENTS,
    )
    geometry_max_evaluated_triangles: bpy.props.IntProperty(
        name="Maximum evaluated triangles",
        description="Read-only evaluated mesh triangle capacity per mesh",
        default=MAX_GEOMETRY_ELEMENTS,
        min=1,
        max=MAX_GEOMETRY_ELEMENTS,
    )
    geometry_diagnostic_memory_mib: bpy.props.IntProperty(
        name="Topology working memory (MiB)",
        description="Maximum estimated transient memory for one topology diagnostic",
        default=DEFAULT_DIAGNOSTIC_MEMORY_MIB,
        min=MIN_DIAGNOSTIC_MEMORY_MIB,
        max=MAX_DIAGNOSTIC_MEMORY_MIB,
    )
    geometry_diagnostic_time_seconds: bpy.props.IntProperty(
        name="Topology time budget (seconds)",
        description="Maximum worker time for one topology diagnostic",
        default=MAX_DIAGNOSTIC_SECONDS,
        min=1,
        max=MAX_DIAGNOSTIC_SECONDS,
    )

    def draw(self, context):
        _draw_logo(self.layout)
        self.layout.prop(self, "auto_start")
        box = self.layout.box()
        box.label(text="Read-only geometry inspection capacities")
        for field in (
            "geometry_max_vertices", "geometry_max_edges", "geometry_max_faces",
            "geometry_max_evaluated_triangles", "geometry_diagnostic_memory_mib",
            "geometry_diagnostic_time_seconds",
        ):
            box.prop(self, field)
        self.layout.label(text="Open the 3D Viewport sidebar (N) > ForgeMCP.")


class MAJESTICFORGE_OT_Start(bpy.types.Operator):
    bl_idname = "majestic_forge.start_bridge"
    bl_label = "Start Bridge"
    bl_description = "Start the authenticated local ForgeMCP bridge"

    def execute(self, context):
        try:
            start_bridge()
        except OSError:
            self.report({"ERROR"}, "Could not start Forge bridge. Check local socket/file access.")
            return {"CANCELLED"}
        return {"FINISHED"}


class MAJESTICFORGE_OT_Stop(bpy.types.Operator):
    bl_idname = "majestic_forge.stop_bridge"
    bl_label = "Stop Bridge"
    bl_description = "Stop this Blender session's Forge bridge without changing the scene"

    def execute(self, context):
        if transfer_ui.busy():
            self.report({"ERROR"}, "Finish or cancel the transfer before stopping the bridge.")
            return {"CANCELLED"}
        stop_bridge()
        return {"FINISHED"}


class MAJESTICFORGE_PT_Connection(bpy.types.Panel):
    bl_label = "ForgeMCP"
    bl_idname = "MAJESTICFORGE_PT_connection"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ForgeMCP"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        _draw_banner(layout)

        status = layout.box()
        status.label(text="Connection Diagnostics", icon="IPO_EASE_IN_OUT")
        labels = ui_diagnostics.connection_diagnostic_labels(_bridge is not None)
        if _bridge is not None:
            status.label(text=f"Blender bridge: {labels['bridge_state']}", icon="RADIOBUT_ON")
        else:
            status.label(text=f"Blender bridge: {labels['bridge_state']}", icon="RADIOBUT_OFF")
        status.label(text="Adapter: Authenticated local TCP", icon="LINKED")
        status.label(text=f"MCP host: {labels['host_state']}", icon="QUESTION")
        status.label(text=f"Host transport: {labels['host_transport']}", icon="INFO")

        if _bridge is not None:
            action = status.row()
            action.scale_y = 1.0
            action.operator("majestic_forge.stop_bridge", text="Stop Bridge", icon="PAUSE")
        else:
            action = status.row()
            action.scale_y = 1.0
            action.operator("majestic_forge.start_bridge", text="Start Bridge", icon="PLAY")


class MAJESTICFORGE_PT_AdvancedDiagnostics(bpy.types.Panel):
    bl_label = "Advanced Diagnostics"
    bl_description = (
        "Bridge endpoint, protocol, session and request status. MCP host and transport "
        "remain Unknown until verified host telemetry is available."
    )
    bl_idname = "MAJESTICFORGE_PT_advanced_diagnostics"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ForgeMCP"
    bl_parent_id = "MAJESTICFORGE_PT_connection"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 1

    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Add-on {ADDON_VERSION}", icon="PLUGIN")
        if _bridge is None:
            layout.label(text="Listener: Unavailable (bridge stopped)", icon="RADIOBUT_OFF")
            layout.label(text="Session: Unavailable", icon="USER")
        else:
            endpoint = f"{_bridge.host}:{_bridge.port}"
            layout.label(text=f"Endpoint: {endpoint}", icon="LINKED")
            layout.label(
                text=f"Protocol: {BRIDGE_PROTOCOL_VERSION} | Transfer: {TRANSFER_CONTRACT_VERSION}",
                icon="INFO",
            )
            layout.label(text=f"Session: {_bridge.session_id}", icon="USER")
            if _bridge.last_request is None:
                layout.label(text="No auth request yet", icon="TIME")
            else:
                elapsed = int(time.monotonic() - _bridge.last_request)
                layout.label(text=f"Last auth request: {elapsed}s ago", icon="TIME")

        host_labels = ui_diagnostics.connection_diagnostic_labels(
            _bridge is not None, host_connected=None, host_transport=None
        )
        layout.separator(factor=0.5)
        layout.label(text=f"MCP host: {host_labels['host_state']}", icon="QUESTION")
        layout.label(text=f"Host transport: {host_labels['host_transport']}", icon="INFO")
        layout.label(text="Host telemetry: Unknown", icon="INFO")


def _draw_coming_soon(layout, text, icon):
    row = layout.row(align=True)
    row.enabled = False
    row.label(text=text, icon=icon)


class MAJESTICFORGE_PT_LiveMotion(bpy.types.Panel):
    bl_label = "LiveMotion"
    bl_description = (
        "UI placeholders only; no tracking backend is connected. Camera selection/status; "
        "Left/Right/Both hand mode; armature, bone mapping and calibration; smoothing, "
        "sensitivity, recording, keyframes and tracking controls are not implemented."
    )
    bl_idname = "MAJESTICFORGE_PT_livemotion"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ForgeMCP"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 2

    def draw(self, context):
        layout = self.layout
        layout.label(text="Backend: Unavailable", icon="INFO")

        camera = layout.box()
        camera.label(text="Camera", icon="CAMERA_DATA")
        _draw_coming_soon(camera, "Camera: Coming Soon", "CAMERA_DATA")
        _draw_coming_soon(camera, "Status: Unavailable", "INFO")

        hands = layout.box()
        hands.label(text="Hand Tracking", icon="HAND")
        _draw_coming_soon(hands, "Mode: Coming Soon", "EVENT_T")
        _draw_coming_soon(hands, "Armature: Soon", "ARMATURE_DATA")
        _draw_coming_soon(hands, "Mapping: Soon", "CONSTRAINT_BONE")

        motion = layout.box()
        motion.label(text="Motion", icon="IPO_EASE_IN_OUT")
        _draw_coming_soon(motion, "Smoothing: Soon", "MOD_SMOOTH")
        _draw_coming_soon(motion, "Recording / keys: Soon", "KEYFRAME")
        _draw_coming_soon(motion, "Start / Stop: Soon", "PLAY")
        _draw_coming_soon(motion, "Face / body: Future", "INFO")


class MAJESTICFORGE_PT_Settings(bpy.types.Panel):
    bl_label = "Settings"
    bl_description = "ForgeMCP add-on startup and reviewed-recipe settings."
    bl_idname = "MAJESTICFORGE_PT_settings"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ForgeMCP"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 3

    def draw(self, context):
        layout = self.layout
        preferences = _preferences(context)
        if preferences:
            layout.prop(preferences, "auto_start")
        else:
            layout.label(text="Enabled for this session only", icon="INFO")
        layout.label(text="Native recipes require a reviewed preview.", icon="INFO")


_CLASSES = (
    MAJESTICFORGE_Preferences,
    MAJESTICFORGE_OT_Start,
    MAJESTICFORGE_OT_Stop,
    MAJESTICFORGE_PT_Connection,
    MAJESTICFORGE_PT_AdvancedDiagnostics,
    MAJESTICFORGE_PT_LiveMotion,
    MAJESTICFORGE_PT_Settings,
) + transfer_ui.CLASSES + ui_mesh_repair.CLASSES


def _exit_cleanup():
    # Blender tears down RNA before Python atexit; close only native resources here.
    global _bridge
    if _bridge:
        _bridge.close()
        _bridge = None


_maintenance_cli = None
_maintenance_active = False


def _maintenance_worker(argv):
    """Pump authenticated main-thread requests on a bounded background worker."""
    if (argv or not bpy.app.background
            or not (
                Path(bpy.data.filepath).stem.startswith(("Tanya_PoseMaintenance_", "Tanya_PhotoStudio_"))
                or Path(bpy.data.filepath).name in {
                    "Tanya_Photo_Studio.blend", "Tanya_Portrait_Frame_2_Backing.blend",
                    "Tanya_Portrait_Backing_Always_Visible.blend",
                }
            )):
        return 2
    global _maintenance_active
    _maintenance_active = True
    start_bridge()
    try:
        deadline = time.monotonic() + 3600
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            while time.monotonic() < deadline:
                time.sleep(max(0.01, _bridge.tick()))
    finally:
        stop_bridge()
        _maintenance_active = False
    return 0


def register():
    global _maintenance_cli
    if bpy.app.background and _maintenance_cli is None:
        _maintenance_cli = bpy.utils.register_cli_command("forge_pose_maintenance", _maintenance_worker)
    global _ui_registered, _exit_registered
    _load_logo()
    _load_banner()
    if not _ui_registered:
        for cls in _CLASSES:
            bpy.utils.register_class(cls)
        bpy.types.WindowManager.forge_transfer = bpy.props.PointerProperty(
            type=transfer_ui.MAJESTICFORGE_TransferSettings
        )
        _ui_registered = True
    preferences = _preferences(bpy.context)
    if preferences is None or preferences.auto_start:
        start_bridge()
    if not _exit_registered:
        atexit.register(_exit_cleanup)
        _exit_registered = True


def unregister():
    global _maintenance_cli
    if _maintenance_cli is not None:
        bpy.utils.unregister_cli_command(_maintenance_cli)
        _maintenance_cli = None
    global _ui_registered, _logo_previews, _banner_previews
    transfer_ui.shutdown()
    stop_bridge()
    if _ui_registered:
        del bpy.types.WindowManager.forge_transfer
        for cls in reversed(_CLASSES):
            if cls.is_registered:
                bpy.utils.unregister_class(cls)
        _ui_registered = False
    if _logo_previews is not None:
        bpy.utils.previews.remove(_logo_previews)
        _logo_previews = None
    if _banner_previews is not None:
        bpy.utils.previews.remove(_banner_previews)
        _banner_previews = None
