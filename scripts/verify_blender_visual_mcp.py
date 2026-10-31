"""Real MCP image delivery from an isolated disposable GUI Blender, never a user's scene."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import ImageContent
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blender", type=Path)
    parser.add_argument("--addon-root", type=Path, help="Optional installed add-ons directory for native acceptance")
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix="BlenderVisualAcceptance-", dir=ROOT / "Saved"))
    (work / "temp").mkdir()
    env = {**os.environ, "FORGE_VISUAL_FIXTURE_ROOT": str(work), "FORGE_VISUAL_DISPOSABLE": "1",
        "FORGE_HOST_MODE": "production", "FORGE_PROJECT_ROOT": str(ROOT),
        "FORGE_BLENDER_SESSION_DIR": str(work / "sessions"),
        "FORGE_UNREAL_SESSION_DIR": str(work / "unreal"),
        "BLENDER_USER_CONFIG": str(work / "config"), "BLENDER_USER_SCRIPTS": str(work / "scripts"),
        "BLENDER_USER_EXTENSIONS": str(work / "extensions")}
    env.update(TMP=str(work / "temp"), TEMP=str(work / "temp"))
    if args.addon_root is not None:
        addon_root = args.addon_root.resolve(strict=True)
        if not (addon_root / "majestic_forge" / "__init__.py").is_file():
            raise ValueError("--addon-root must contain the ForgeMCP add-on package")
        env["FORGE_VISUAL_ADDON_ROOT"] = str(addon_root)
    startup = None
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
    with (work / "blender.log").open("wb") as log:
        process = subprocess.Popen([str(args.blender), "--factory-startup", "--disable-autoexec", "--python",
            str(ROOT / "scripts/blender_visual_fixture.py")], env=env, stdout=log,
            stderr=subprocess.STDOUT, startupinfo=startup)
    checks = []
    try:
        deadline = time.monotonic()+75
        while not (work / "fixture.json").exists():
            if process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Disposable Blender did not become ready; inspect blender.log")
            await asyncio.sleep(.25)
        fixture = json.loads((work / "fixture.json").read_text(encoding="utf-8"))
        sid = fixture["session_id"]
        params = StdioServerParameters(command=sys.executable, args=["-m", "server.main"],
                                       cwd=str(ROOT), env=env)
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                assert {"blender_capture_viewport", "blender_get_render_image",
                        "blender_inspect_mesh_topology"} <= names
                checks.append("new tools discovered through real stdio MCP")

                async def call(name, args):
                    response = await client.call_tool(name, args)
                    assert not response.isError, response
                    data = response.structuredContent
                    assert data and data.get("ok"), data
                    return data["data"]

                sessions = await call("forge_list_sessions", {})
                session = next(s for s in sessions["sessions"] if s["session_id"] == sid)
                assert session["connected"]
                scene = await call("blender_scene_info", {"session_id": sid})
                assert any(o["name"] == "VisualProbe" for o in scene["objects"])
                checks.append("isolated Blender authenticated and exact disposable scene inspected")
                before_topology = await call("blender_inspect_mesh_topology", {"session_id": sid, "name": "VisualProbe"})
                assert before_topology["components"] == 1 and before_topology["non_manifold_edges"] == 0
                preview = await call("blender_preview_scene", {"session_id": sid, "recipe": {"operations": [
                    {"op": "patch_vertices", "name": "VisualProbe", "vertex_patches": fixture["corrections"]}]}})
                frame = {"center": [0.0, 0.0, .8], "vertical_span": 2.0}

                async def capture(view, filename):
                    response = await client.call_tool("blender_capture_viewport", {"session_id": sid,
                        "view": view, "framing": frame, "width": 512, "height": 768, "image_format": "png"})
                    assert not response.isError, response
                    images = [c for c in response.content if isinstance(c, ImageContent)]
                    assert len(images) == 1, response
                    raw = base64.b64decode(images[0].data, validate=True)
                    with Image.open(io.BytesIO(raw)) as image:
                        image.load()
                        assert image.size == (512, 768)
                        assert image.convert("L").getextrema()[0] < image.convert("L").getextrema()[1]
                    (work / filename).write_bytes(raw)
                    return hashlib.sha256(raw).hexdigest()

                before = await capture("front", "front_before.png")
                for view in ("rear", "left", "right", "three_quarter"):
                    await capture(view, view+".png")
                checks.append("five real GPU views delivered as decodable MCP ImageContent")
                current = await client.call_tool("blender_capture_viewport", {"session_id": sid,
                    "width": 320, "height": 240, "image_format": "jpeg"})
                images = [c for c in current.content if isinstance(c, ImageContent)]
                assert len(images) == 1 and images[0].mimeType == "image/jpeg", current
                raw = base64.b64decode(images[0].data, validate=True)
                with Image.open(io.BytesIO(raw)) as image:
                    image.load()
                    assert image.size == (320, 240)
                (work / "current.jpg").write_bytes(raw)
                checks.append("current viewport framing also returns an actual JPEG MCP image")
                applied = await call("blender_apply_scene", {"session_id": sid,
                    "preview_id": preview["preview_id"], "confirmation": preview["preview_id"]})
                assert applied["state"] == "completed"
                after = await capture("front", "front_after.png")
                assert before != after
                after_topology = await call("blender_inspect_mesh_topology", {"session_id": sid, "name": "VisualProbe"})
                assert after_topology["symmetry_x_unmatched_vertices"] < before_topology["symmetry_x_unmatched_vertices"]
                checks.append("reviewed vertex correction changed real pixels and reduced source symmetry discrepancies")
                checks.append("capture did not invalidate the pending geometry preview")
                render = await call("blender_preview_creative", {"session_id": sid,
                    "request": {"action": "render", "frame_start": 1, "frame_end": 1}})
                started = await call("blender_apply_creative", {"session_id": sid,
                    "preview_id": render["preview_id"], "confirmation": render["preview_id"]})
                assert started["state"] == "running"
                job = started["job_id"]
                deadline = time.monotonic()+180
                while True:
                    status = await call("blender_render_job_status", {"session_id": sid, "job_id": job})
                    if status["state"] != "running":
                        break
                    assert time.monotonic() < deadline, "Disposable render timed out"
                    await asyncio.sleep(.5)
                assert status["state"] == "completed", status
                response = await client.call_tool("blender_get_render_image", {"session_id": sid,
                    "job_id": job, "image_format": "png"})
                images = [c for c in response.content if isinstance(c, ImageContent)]
                assert len(images) == 1, response
                raw = base64.b64decode(images[0].data, validate=True)
                with Image.open(io.BytesIO(raw)) as image:
                    image.load()
                    assert image.size == (384, 512)
                (work / "render.png").write_bytes(raw)
                checks.append("completed background render decoded and delivered as MCP ImageContent")
        (work / "stop").write_text("stop", encoding="ascii")
        await asyncio.to_thread(process.wait, 30)
        final = json.loads((work / "final-state.json").read_text(encoding="utf-8"))
        assert final == fixture["state"], "Camera, selection, viewport or layout was not restored"
        checks.append("active camera, selection, file, window layout and viewport state preserved")
        report = {"status": "passed", "checks": checks, "blender_pid": process.pid,
                  "session_id": sid, "artifact_directory": str(work),
                  "addon_root": str(args.addon_root.resolve()) if args.addon_root else str(ROOT / "blender-addon")}
        (work / "acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    except BaseException:
        (work / "failure.json").write_text(json.dumps({"status": "failed", "completed_checks": checks}), encoding="utf-8")
        print("FAILED: inspect disposable artifacts in " + str(work), file=sys.stderr)
        raise
    finally:
        (work / "stop").write_text("stop", encoding="ascii")
        if process.poll() is None:
            try:
                await asyncio.to_thread(process.wait, 15)
            except subprocess.TimeoutExpired:
                # Only this disposable child process is terminated; never an existing Blender.
                process.terminate()
                await asyncio.to_thread(process.wait, 15)


if __name__ == "__main__":
    asyncio.run(main())
