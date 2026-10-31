# SPDX-License-Identifier: MIT
"""Read-only GPU pixels and session-owned, expiring image transfers. No path endpoints."""

import base64
import binascii
import hashlib
import math
import secrets
import struct
import threading
import time
import zlib
from collections import OrderedDict

MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 16 * 1024 * 1024
CHUNK_BYTES = 192 * 1024
VIEWS = {"current", "front", "rear", "left", "right", "three_quarter"}


class ImageError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def png_dimensions(blob):
    if (len(blob) < 33 or blob[:8] != b"\x89PNG\r\n\x1a\n" or blob[12:16] != b"IHDR"
            or struct.unpack(">I", blob[8:12])[0] != 13
            or binascii.crc32(blob[12:29]) & 0xffffffff != struct.unpack(">I", blob[29:33])[0]):
        raise ImageError("invalid_image", "Image has an invalid PNG header.")
    width, height = struct.unpack(">II", blob[16:24])
    if not 1 <= width <= 8192 or not 1 <= height <= 8192 or width*height > MAX_PIXELS:
        raise ImageError("image_too_large", "Source image dimensions exceed decoding limits.")
    return width, height


class ImageStore:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.entries = OrderedDict()

    def expire(self):
        for key, entry in list(self.entries.items()):
            if self.clock() - entry[0] > 60:
                del self.entries[key]

    def add(self, blob, metadata):
        self.expire()
        if not isinstance(blob, bytes) or not 1 <= len(blob) <= MAX_IMAGE_BYTES:
            raise ImageError("image_too_large", "Source image exceeds the 16 MiB limit.")
        width, height = png_dimensions(blob)
        while len(self.entries) >= 2:
            self.entries.popitem(last=False)
        capture_id = secrets.token_hex(16)
        self.entries[capture_id] = (self.clock(), blob)
        return {**metadata, "capture_id": capture_id, "mime_type": "image/png",
                "byte_length": len(blob), "sha256": hashlib.sha256(blob).hexdigest(),
                "width": width, "height": height}

    def chunk(self, capture_id, offset, length):
        self.expire()
        entry = self.entries.get(capture_id) if isinstance(capture_id, str) else None
        if entry is None:
            raise ImageError("image_expired", "Image is expired or not owned by this adapter.")
        blob = entry[1]
        if (type(offset) is not int or type(length) is not int or not 0 <= offset < len(blob)
                or not 1 <= length <= CHUNK_BYTES or offset+length > len(blob)):
            raise ImageError("invalid_arguments", "Image chunk is outside its bounded transfer.")
        return {"capture_id": capture_id, "offset": offset, "byte_length": len(blob),
                "image_base64": base64.b64encode(blob[offset:offset+length]).decode("ascii")}

    def release(self, capture_id):
        if not isinstance(capture_id, str) or len(capture_id) != 32:
            raise ImageError("invalid_arguments", "Expected an opaque capture ID.")
        self.entries.pop(capture_id, None)
        return {"released": True}

    def close(self):
        self.entries.clear()


def validate_capture(args):
    if not isinstance(args, dict) or set(args) - {"width", "height", "view", "framing", "include_overlays"}:
        raise ImageError("invalid_arguments", "Unknown capture arguments.")
    width, height, view = args.get("width", 1024), args.get("height", 768), args.get("view", "current")
    if (type(args.get("include_overlays", False)) is not bool
            or type(width) is not int or type(height) is not int or not 64 <= width <= 1600
            or not 64 <= height <= 1600 or not isinstance(view, str) or view not in VIEWS):
        raise ImageError("invalid_arguments", "Use a supported view and dimensions 64..1600.")
    framing = args.get("framing")
    if view == "current":
        if framing is not None:
            raise ImageError("invalid_arguments", "Current capture preserves the current framing.")
    elif (not isinstance(framing, dict) or set(framing) != {"center", "vertical_span"}
            or not isinstance(framing["center"], list) or len(framing["center"]) != 3
            or any(type(v) not in (float, int) or not math.isfinite(v) or abs(v)>100000
                   for v in framing["center"])
            or type(framing["vertical_span"]) not in (float, int)
            or not math.isfinite(framing["vertical_span"])
            or not .001 <= framing["vertical_span"] <= 100000):
        raise ImageError("invalid_arguments", "Canonical views require a bounded center and vertical_span.")
    return width, height, view, framing


def _png_rgba(width, height, pixels):
    if len(pixels) != width*height*4:
        raise ImageError("capture_failed", "GPU readback returned incomplete pixel data.")
    def chunk(kind, data):
        return struct.pack(">I", len(data))+kind+data+struct.pack(">I", binascii.crc32(kind+data)&0xffffffff)
    stride = width*4
    # GPU framebuffer rows start at the bottom; PNG rows start at the top.
    rows = b"".join(b"\0"+pixels[y*stride:(y+1)*stride] for y in range(height-1, -1, -1))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"sRGB", b"\0") + chunk(b"IDAT", zlib.compress(rows, 3)) + chunk(b"IEND", b""))


def _matrices(view, framing, width, height, region, region_3d):
    from mathutils import Matrix, Vector
    aspect = width/height
    if view == "current":
        projection = region_3d.window_matrix.copy()
        projection[0][0] *= (region.width/max(1, region.height))/aspect
        return region_3d.view_matrix.copy(), projection
    directions = {"front": (0, -1, 0), "rear": (0, 1, 0), "left": (-1, 0, 0),
                  "right": (1, 0, 0), "three_quarter": (1, -1, .45)}
    center = Vector(framing["center"])
    span = framing["vertical_span"]
    direction = Vector(directions[view]).normalized()
    distance = span*3
    camera = (-direction).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    camera.translation = center+direction*distance
    near, far = span*.001, span*20
    if view == "three_quarter":
        f = 1/math.tan(math.radians(40)/2)
        camera.translation = center+direction*(span*.5*f*1.15)
        projection = Matrix(((f/aspect, 0, 0, 0), (0, f, 0, 0),
            (0, 0, -(far+near)/(far-near), -2*far*near/(far-near)), (0, 0, -1, 0)))
    else:
        projection = Matrix(((2/(span*aspect), 0, 0, 0), (0, 2/span, 0, 0),
            (0, 0, -2/(far-near), -(far+near)/(far-near)), (0, 0, 0, 1)))
    return camera.inverted(), projection


def capture_viewport(args, store):
    width, height, view, framing = validate_capture(args)
    import bpy
    if bpy.app.background:
        raise ImageError("headless_blender", "A GUI Blender 3D viewport is required.")
    if threading.current_thread() is not threading.main_thread():
        raise ImageError("invalid_context", "Viewport capture requires Blender's main thread.")
    candidates = []
    for window in bpy.context.window_manager.windows:
        if window.scene != bpy.context.scene:
            continue
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                for region in area.regions:
                    if region.type == "WINDOW" and region.width > 0 and region.height > 0:
                        candidates.append((window, area, region))
    if not candidates:
        raise ImageError("viewport_unavailable", "No visible 3D viewport exists for the active scene.")
    window, area, region = max(candidates, key=lambda c: c[2].width*c[2].height)
    space = area.spaces.active
    if space.shading.type == "RENDERED":
        raise ImageError("viewport_busy", "Use a solid/material viewport or retrieve a render job image.")
    import gpu
    started = time.monotonic()
    offscreen = None
    old_viewport = None
    old_overlay, old_gizmo = space.overlay.show_overlays, space.show_gizmo
    try:
        if not args.get("include_overlays", False):
            space.overlay.show_overlays = False
            space.show_gizmo = False
        with bpy.context.temp_override(window=window, area=area, region=region):
            region_3d = getattr(bpy.context, "region_data", None) or space.region_3d
            view_matrix, projection = _matrices(view, framing, width, height, region, region_3d)
            old_viewport = gpu.state.viewport_get()
            offscreen = gpu.types.GPUOffScreen(width, height, format="RGBA8")
            offscreen.draw_view3d(window.scene, window.view_layer, space, region,
                view_matrix, projection, do_color_management=True, draw_background=True)
            with offscreen.bind():
                buffer = gpu.state.active_framebuffer_get().read_color(0, 0, width, height, 4, 0, "UBYTE")
                buffer.dimensions = width*height*4
                pixels = bytes(buffer)
            blob = _png_rgba(width, height, pixels)
        if time.monotonic()-started > 5:
            raise ImageError("capture_timeout", "GPU capture exceeded its processing budget.")
        metadata = {"scene": window.scene.name, "view": view, "capture_method": "gpu_offscreen",
                    "shading": space.shading.type, "framing": framing,
                    "include_overlays": args.get("include_overlays", False),
                    "view_matrix": [list(row) for row in view_matrix],
                    "projection_matrix": [list(row) for row in projection]}
        return store.add(blob, metadata)
    except ImageError:
        raise
    except Exception:
        raise ImageError("capture_failed", "The viewport GPU context could not produce pixels.") from None
    finally:
        try:
            if offscreen is not None:
                offscreen.free()
        finally:
            space.overlay.show_overlays, space.show_gizmo = old_overlay, old_gizmo
            if old_viewport is not None:
                gpu.state.viewport_set(*old_viewport)
