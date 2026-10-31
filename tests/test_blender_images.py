import base64
import hashlib
import importlib.util
import io
import json
import random
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.server.fastmcp.utilities.types import Image
from mcp.types import TextContent
from PIL import Image as PILImage
from PIL.PngImagePlugin import PngInfo
from pydantic import ValidationError

from server import main
from server.core.blender_images import MAX_OUTPUT_BYTES, ViewportRequest, _decode
from server.core.recipes import SceneRecipe

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("native_visual", ROOT / "blender-addon/majestic_forge/visual.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def png(width=64, height=64):
    with io.BytesIO() as stream:
        PILImage.new("RGB", (width, height), (30, 120, 230)).save(stream, format="PNG")
        return stream.getvalue()


class ImagesBridge:
    def __init__(self, blob=None):
        self.store = native.ImageStore()
        self.descriptor = self.store.add(png() if blob is None else blob,
            {"scene": "Disposable", "view": "front", "capture_method": "gpu_offscreen"})
        self.calls = []

    async def dispatch(self, kind, command, session_id, args):
        self.calls.append((kind, command, session_id, args))
        if command in {"viewport_capture", "render_image"}:
            data = self.descriptor
        elif command == "image_chunk":
            data = self.store.chunk(**args)
        elif command == "image_release":
            data = self.store.release(**args)
        else:
            raise AssertionError(command)
        return {"ok": True, "session_id": "blender-fixture", "data": data}


@pytest.mark.asyncio
@pytest.mark.parametrize("image_format", ["png", "jpeg"])
async def test_viewport_returns_decodable_mcp_image_and_session_metadata(monkeypatch, image_format):
    bridge = ImagesBridge()
    monkeypatch.setattr(main, "connections", bridge)
    result = await main.blender_capture_viewport("blender-fixture", image_format=image_format)
    assert isinstance(result[0], TextContent) and isinstance(result[1], Image)
    metadata = json.loads(result[0].text)
    assert metadata["session_id"] == "blender-fixture"
    assert metadata["scene"] == "Disposable" and metadata["view"] == "front"
    assert metadata["capture_method"] == "gpu_offscreen"
    content = result[1].to_image_content()
    assert content.type == "image" and content.mimeType == "image/"+image_format
    with PILImage.open(io.BytesIO(base64.b64decode(content.data))) as image:
        image.load()
        assert image.size == (64, 64)
    assert bridge.store.entries == {}
    assert all(call[2] == "blender-fixture" for call in bridge.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["viewport_unavailable", "headless_blender", "disconnected",
    "session_not_found", "ambiguous_session", "unauthorized", "render_incomplete", "render_failed",
    "render_cancelled", "job_expired", "job_not_found", "image_access_denied"])
async def test_image_errors_are_preserved(monkeypatch, code):
    async def dispatch(*args, **kwargs):
        return {"ok": False, "error": {"code": code, "message": "Bounded error"}}
    monkeypatch.setattr(main.connections, "dispatch", dispatch)
    assert (await main.blender_capture_viewport())["error"]["code"] == code


@pytest.mark.parametrize("kwargs", [{"width": 0}, {"height": 1601}, {"width": True},
    {"view": "unknown"}, {"view": "front"}, {"framing": {"center": [0, 0, 0], "vertical_span": 2.0}},
    {"view": "front", "framing": {"center": [float("nan"), 0, 0], "vertical_span": 2.0}},
    {"view": "front", "framing": {"center": [0, 0, 0], "vertical_span": -1.0}}])
def test_host_and_native_capture_bounds(kwargs):
    with pytest.raises(ValidationError):
        ViewportRequest(**kwargs)
    with pytest.raises(native.ImageError):
        native.validate_capture(kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["encoding", "sha", "size", "dimensions", "owner", "truncated", "png_crc"])
async def test_malformed_or_cross_session_images_rejected_and_released(monkeypatch, fault):
    bridge = ImagesBridge()
    original = bridge.dispatch
    async def dispatch(kind, command, session_id, args):
        result = await original(kind, command, session_id, args)
        if command == "viewport_capture":
            if fault == "sha":
                result["data"]["sha256"] = "0"*64
            if fault == "size":
                result["data"]["byte_length"] = 17*1024*1024
            if fault == "dimensions":
                result["data"]["width"] = 8192
                result["data"]["height"] = 8192
            if fault == "owner":
                result["session_id"] = "another-session"
        if command == "image_chunk" and fault in {"encoding", "truncated"}:
            result["data"]["image_base64"] = "!invalid!" if fault == "encoding" else ""
        return result
    if fault == "png_crc":
        blob = bytearray(png())
        blob[-5] ^= 1
        bridge = ImagesBridge(bytes(blob))
        original = bridge.dispatch
    monkeypatch.setattr(main, "connections", SimpleNamespace(dispatch=dispatch))
    result = await main.blender_capture_viewport("blender-fixture")
    assert result["error"]["code"] == "invalid_image_response"
    if fault != "owner":
        assert not bridge.store.entries


def test_downscaling_and_full_png_decoding():
    raw = png(2200, 1400)
    encoded, dims = _decode(raw, 2200, 1400, "jpeg", 800, 800)
    assert dims == (800, 509) and len(encoded) <= MAX_OUTPUT_BYTES
    with PILImage.open(io.BytesIO(encoded)) as image:
        image.load()
    with pytest.raises(Exception, match="decoding"):
        _decode(raw[:-15], 2200, 1400, "jpeg", 800, 800)


def test_transfer_ownership_expiry_eviction_and_bounds():
    now = [1.0]
    a, b = native.ImageStore(clock=lambda: now[0]), native.ImageStore()
    descriptor = a.add(png(), {"scene": "Fixture"})
    with pytest.raises(native.ImageError, match="owned"):
        b.chunk(descriptor["capture_id"], 0, 10)
    for offset, length in [(-1, 1), (0, 0), (0, native.CHUNK_BYTES+1), (99999, 1), (True, 1)]:
        with pytest.raises(native.ImageError):
            a.chunk(descriptor["capture_id"], offset, length)
    now[0] = 62
    with pytest.raises(native.ImageError, match="expired"):
        a.chunk(descriptor["capture_id"], 0, 1)
    for _ in range(3):
        a.add(png(), {})
    assert len(a.entries) == 2
    a.close()
    assert not a.entries


def fake_gpu(monkeypatch, *, headless=False, missing=False, broken=False):
    states = {"freed": 0, "viewport": (1, 2, 3, 4), "override_exits": 0}
    class Buffer(bytearray):
        pass
    class Offscreen:
        def __init__(self, width, height, **kwargs):
            self.width, self.height = width, height
        def draw_view3d(self, *args, **kwargs):
            if broken:
                raise RuntimeError("GPU unavailable")
            states["viewport"] = (0, 0, self.width, self.height)
        @contextmanager
        def bind(self):
            yield
        def free(self):
            states["freed"] += 1
    region = SimpleNamespace(type="WINDOW", width=200, height=100)
    space = SimpleNamespace(shading=SimpleNamespace(type="SOLID"), region_3d=object(),
                            overlay=SimpleNamespace(show_overlays=True), show_gizmo=True)
    area = SimpleNamespace(type="VIEW_3D", regions=[region], spaces=SimpleNamespace(active=space))
    scene = SimpleNamespace(name="Disposable")
    window = SimpleNamespace(scene=scene, screen=SimpleNamespace(areas=[area]), view_layer=object())
    @contextmanager
    def override(**kwargs):
        try:
            yield
        finally:
            states["override_exits"] += 1
    bpy = SimpleNamespace(app=SimpleNamespace(background=headless), context=SimpleNamespace(
        scene=scene, window_manager=SimpleNamespace(windows=[] if missing else [window]), temp_override=override))
    def restore(*values):
        states["viewport"] = values
    gpu = SimpleNamespace(types=SimpleNamespace(GPUOffScreen=Offscreen), state=SimpleNamespace(
        viewport_get=lambda: states["viewport"], viewport_set=restore,
        active_framebuffer_get=lambda: SimpleNamespace(read_color=lambda *args: Buffer(bytes([50, 100, 150, 255])*64*64))))
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setitem(sys.modules, "gpu", gpu)
    matrix = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    monkeypatch.setattr(native, "_matrices", lambda *args: (matrix, matrix))
    return states


def test_native_gpu_pixels_decode_and_resources_are_restored(monkeypatch):
    states = fake_gpu(monkeypatch)
    store = native.ImageStore()
    d = native.capture_viewport({"width": 64, "height": 64}, store)
    raw = base64.b64decode(store.chunk(d["capture_id"], 0, d["byte_length"])["image_base64"])
    assert hashlib.sha256(raw).hexdigest() == d["sha256"]
    with PILImage.open(io.BytesIO(raw)) as image:
        image.load()
        assert image.getpixel((0, 0)) == (50, 100, 150, 255)
    assert states == {"freed": 1, "viewport": (1, 2, 3, 4), "override_exits": 1}


@pytest.mark.parametrize("options,code", [({"headless": True}, "headless_blender"),
    ({"missing": True}, "viewport_unavailable"), ({"broken": True}, "capture_failed")])
def test_native_gpu_errors_and_cleanup(monkeypatch, options, code):
    states = fake_gpu(monkeypatch, **options)
    with pytest.raises(native.ImageError) as error:
        native.capture_viewport({"width": 64, "height": 64}, native.ImageStore())
    assert error.value.code == code
    assert states["viewport"] == (1, 2, 3, 4)
    if options.get("broken"):
        assert states["freed"] == 1 and states["override_exits"] == 1


def test_dense_geometry_and_scoped_patch_contracts():
    recipe = SceneRecipe(operations=[{"op": "create_mesh", "name": "ConnectedSurface",
                                      "vertices": [[float(i), 0.0, 0.0] for i in range(2000)]}])
    assert len(recipe.operations[0].vertices) == 2000
    SceneRecipe(operations=[{"op": "patch_vertices", "name": "ConnectedSurface",
                             "vertex_patches": [{"index": 1200, "co": [0, 0, 1]}]}])
    for operation in [{"op": "create_mesh", "name": "TooLarge", "vertices": [[0, 0, 0]]*4097},
        {"op": "patch_vertices", "name": "Mesh", "vertex_patches": [{"index": -1, "co": [0, 0, 1]}]},
        {"op": "patch_vertices", "name": "Mesh", "vertex_patches": [{"index": 1, "co": [0, 0, 1]}]*2},
        {"op": "assign_face_material", "name": "Mesh", "material": "Gold", "face_indices": [0, 0]}]:
        with pytest.raises(ValidationError):
            SceneRecipe(operations=[operation])


@pytest.mark.asyncio
async def test_completed_render_tool_passes_only_job_and_frame(monkeypatch):
    bridge = ImagesBridge()
    bridge.descriptor.update(view="render", capture_method="render_job", job_id="a"*32, frame=3)
    monkeypatch.setattr(main, "connections", bridge)
    content = await main.blender_get_render_image("a"*32, "blender-fixture", frame=3)
    assert isinstance(content[1], Image)
    assert bridge.calls[0][3] == {"job_id": "a"*32, "frame": 3}
    assert json.loads(content[0].text)["frame"] == 3


@pytest.mark.asyncio
async def test_large_image_chunks_pin_discovered_session_and_compress_png(monkeypatch):
    image = PILImage.frombytes("RGB", (512, 512), random.Random(42).randbytes(512*512*3))
    with io.BytesIO() as stream:
        image.save(stream, format="PNG")
        blob = stream.getvalue()
    image.close()
    assert len(blob) > MAX_OUTPUT_BYTES
    bridge = ImagesBridge(blob)
    monkeypatch.setattr(main, "connections", bridge)
    result = await main.blender_capture_viewport(image_format="png")
    assert isinstance(result[1], Image)
    encoded = base64.b64decode(result[1].to_image_content().data)
    assert len(encoded) <= MAX_OUTPUT_BYTES
    with PILImage.open(io.BytesIO(encoded)) as output:
        output.load()
        assert output.width < 512
    chunks = [call for call in bridge.calls if call[1] == "image_chunk"]
    assert len(chunks) > 3 and all(call[2] == "blender-fixture" for call in chunks)
    assert bridge.calls[0][2] is None and not bridge.store.entries


def test_encoded_output_strips_source_metadata():
    info = PngInfo()
    info.add_text("private_path", "private-workstation-source")
    with io.BytesIO() as stream:
        PILImage.new("RGB", (64, 64)).save(stream, format="PNG", pnginfo=info)
        raw = stream.getvalue()
    result, _ = _decode(raw, 64, 64, "png", 64, 64)
    with PILImage.open(io.BytesIO(result)) as image:
        assert "private_path" not in image.info
