# SPDX-License-Identifier: MIT
"""Bounded authenticated image transfer and full decoding, independent of Blender storage."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import io
import json
import math
import re
import warnings
from typing import Annotated, Literal

from mcp.server.fastmcp.utilities.types import Image
from mcp.types import TextContent
from PIL import Image as PillowImage
from PIL import UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_SOURCE_PIXELS = 16 * 1024 * 1024
MAX_OUTPUT_BYTES = 710_000
CHUNK_BYTES = 192 * 1024
_decoders = asyncio.Semaphore(2)
View = Literal["current", "front", "rear", "left", "right", "three_quarter"]
ImageFormat = Literal["png", "jpeg"]


class ViewFraming(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    center: Annotated[list[float], Field(min_length=3, max_length=3)]
    vertical_span: Annotated[float, Field(ge=0.001, le=100000)]

    @model_validator(mode="after")
    def bounded_center(self):
        if any(abs(v) > 100000 for v in self.center):
            raise ValueError("Framing center exceeds coordinate bounds")
        return self


class ViewportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    view: View = "current"
    width: Annotated[int, Field(ge=64, le=1600)] = 1024
    height: Annotated[int, Field(ge=64, le=1600)] = 768
    framing: ViewFraming | None = None
    include_overlays: bool = False

    @model_validator(mode="after")
    def explicit_framing(self):
        if (self.view == "current") != (self.framing is None):
            raise ValueError("Canonical views require framing; current view preserves its framing")
        return self


class ImageError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _decode(raw: bytes, width: int, height: int, image_format: str,
            output_width: int, output_height: int) -> tuple[bytes, tuple[int, int]]:
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ImageError("invalid_image_response", "Expected a native PNG image signature.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", PillowImage.DecompressionBombWarning)
            with PillowImage.open(io.BytesIO(raw)) as image:
                if (image.format != "PNG" or image.size != (width, height)
                        or width * height > MAX_SOURCE_PIXELS or image.n_frames != 1):
                    raise ImageError("invalid_image_response", "Image dimensions or format differ.")
                image.verify()
            with PillowImage.open(io.BytesIO(raw)) as image:
                image.load()
                output = image.convert("RGB" if image_format == "jpeg" else "RGBA")
                output.info.clear()  # Do not forward source text, EXIF, filenames or private metadata.
        try:
            output.thumbnail((output_width, output_height), PillowImage.Resampling.LANCZOS)
            for quality in (88, 75, 60, 50, 40, 30, 25, 20):
                with io.BytesIO() as stream:
                    if image_format == "jpeg":
                        output.save(stream, format="JPEG", quality=quality, optimize=False)
                    else:
                        output.save(stream, format="PNG", compress_level=6)
                    data = stream.getvalue()
                if 0 < len(data) <= MAX_OUTPUT_BYTES:
                    return data, output.size
                output = _smaller(output)
        finally:
            output.close()
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError,
            PillowImage.DecompressionBombError, PillowImage.DecompressionBombWarning):
        raise ImageError("invalid_image_response", "Native image failed full decoding.") from None
    raise ImageError("image_too_large", "Image cannot fit the bounded MCP image payload.")


def _smaller(image):
    smaller = image.resize((max(1, int(image.width * .75)), max(1, int(image.height * .75))),
                           PillowImage.Resampling.LANCZOS)
    image.close()
    return smaller


async def image_content(connections, command: str, args: dict, session_id: str | None,
                        image_format: str, width: int, height: int):
    """Resolve the session once, pin all chunks to it, release temporary bytes on every exit."""
    capture_id = owner = None
    try:
        if (image_format not in {"png", "jpeg"} or type(width) is not int
                or type(height) is not int or not 64 <= width <= 1600
                or not 64 <= height <= 1600):
            raise ImageError("invalid_arguments", "Use PNG/JPEG and dimensions from 64 to 1600.")
        async with asyncio.timeout(25):
            response = await connections.dispatch("blender", command, session_id, args)
            if not response.get("ok"):
                return response
            owner, data = response.get("session_id"), response.get("data")
            if (not isinstance(owner, str) or (session_id and owner != session_id)
                    or not isinstance(data, dict)):
                raise ImageError("invalid_image_response", "Image session identity is invalid.")
            capture_id = data.get("capture_id")
            if not isinstance(capture_id, str) or not re.fullmatch(r"[0-9a-f]{32}", capture_id):
                capture_id = None
                raise ImageError("invalid_image_response", "Image transfer identity is invalid.")
            total, source_width, source_height = data.get("byte_length"), data.get("width"), data.get("height")
            if (type(total) is not int or not 1 <= total <= MAX_SOURCE_BYTES
                    or type(source_width) is not int or type(source_height) is not int
                    or not 1 <= source_width <= 8192 or not 1 <= source_height <= 8192
                    or source_width * source_height > MAX_SOURCE_PIXELS
                    or data.get("mime_type") != "image/png"
                    or not isinstance(data.get("sha256"), str)
                    or not re.fullmatch(r"[0-9a-f]{64}", data["sha256"])):
                raise ImageError("invalid_image_response", "Image descriptor exceeds its contract.")
            scene = data.get("scene")
            if (not isinstance(scene, str) or not 1 <= len(scene) <= 256
                    or data.get("capture_method") not in {"gpu_offscreen", "render_job"}
                    or data.get("view") not in {"current", "front", "rear", "left", "right", "three_quarter", "render"}):
                raise ImageError("invalid_image_response", "Capture metadata is invalid.")
            raw = bytearray()
            while len(raw) < total:
                offset = len(raw)
                reply = await connections.dispatch("blender", "image_chunk", owner,
                    {"capture_id": capture_id, "offset": offset,
                     "length": min(CHUNK_BYTES, total - offset)})
                if not reply.get("ok"):
                    return reply
                chunk = reply.get("data", {})
                if not isinstance(chunk, dict):
                    raise ImageError("invalid_image_response", "Image chunk must be an object.")
                encoded = chunk.get("image_base64")
                if (reply.get("session_id") != owner or chunk.get("capture_id") != capture_id
                        or chunk.get("offset") != offset or chunk.get("byte_length") != total
                        or not isinstance(encoded, str) or len(encoded) > CHUNK_BYTES * 4 // 3 + 4):
                    raise ImageError("invalid_image_response", "Image chunk identity or bounds differ.")
                try:
                    block = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error):
                    raise ImageError("invalid_image_response", "Malformed image encoding.") from None
                if not block or len(block) != min(CHUNK_BYTES, total-offset):
                    raise ImageError("invalid_image_response", "Image chunk is incomplete or oversized.")
                raw.extend(block)
            if hashlib.sha256(raw).hexdigest() != data["sha256"]:
                raise ImageError("invalid_image_response", "Image integrity check failed.")
            async with asyncio.timeout(1):
                await _decoders.acquire()
            try:
                # Shield keeps a decoder slot occupied until its bounded worker finishes,
                # even if the caller disconnects. Native codecs cannot be safely killed.
                worker = asyncio.create_task(asyncio.to_thread(_decode, bytes(raw), source_width,
                    source_height, image_format, width, height))
                try:
                    encoded_image, dimensions = await asyncio.shield(worker)
                finally:
                    if worker.done():
                        _decoders.release()
                    else:
                        def release(task):
                            if not task.cancelled():
                                task.exception()
                            _decoders.release()
                        worker.add_done_callback(release)
            finally:
                raw.clear()
            metadata = {"session_id": owner, "scene": scene, "view": data["view"],
                "capture_method": data["capture_method"], "width": dimensions[0],
                "height": dimensions[1], "source_dimensions": [source_width, source_height],
                "mime_type": "image/" + image_format, "source_sha256": data["sha256"],
                "pixels_received": True, "visual_match_verified": False}
            for key in ("framing", "view_matrix", "projection_matrix", "shading", "job_id", "frame", "include_overlays"):
                value = data.get(key)
                if value is not None and len(json.dumps(value, allow_nan=False)) <= 2048:
                    if key == "framing":
                        value = ViewFraming.model_validate(value).model_dump()
                    elif key in {"view_matrix", "projection_matrix"}:
                        if (not isinstance(value, list) or len(value) != 4
                                or any(not isinstance(row, list) or len(row) != 4 for row in value)
                                or any(type(v) not in {int, float} or not math.isfinite(v)
                                       for row in value for v in row)):
                            raise ImageError("invalid_image_response", "Invalid capture matrix.")
                    elif key == "shading" and value not in {"WIREFRAME", "SOLID", "MATERIAL", "RENDERED"}:
                        raise ImageError("invalid_image_response", "Invalid viewport shading metadata.")
                    elif key == "job_id" and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value)):
                        raise ImageError("invalid_image_response", "Invalid render identity metadata.")
                    elif key == "frame" and (type(value) is not int or not -100000 <= value <= 100000):
                        raise ImageError("invalid_image_response", "Invalid render frame metadata.")
                    elif key == "include_overlays" and type(value) is not bool:
                        raise ImageError("invalid_image_response", "Invalid overlay metadata.")
                    metadata[key] = value
            return [TextContent(type="text", text=json.dumps(metadata, allow_nan=False)),
                    Image(data=encoded_image, format=image_format)]
    except TimeoutError:
        return {"ok": False, "error": {"code": "image_timeout", "message": "Image processing deadline exceeded."}}
    except ImageError as error:
        return {"ok": False, "error": {"code": error.code, "message": str(error)}}
    except (ValueError, TypeError, KeyError):
        return {"ok": False, "error": {"code": "invalid_image_response", "message": "Image metadata failed validation."}}
    finally:
        if capture_id and owner:
            try:
                async with asyncio.timeout(2):
                    await connections.dispatch("blender", "image_release", owner,
                                               {"capture_id": capture_id})
            except Exception:
                pass  # Adapter TTL/eviction also releases bytes after a disconnect.
