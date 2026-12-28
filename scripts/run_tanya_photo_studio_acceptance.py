"""Render the requested Tanya photo-studio checks through typed ForgeMCP tools.

This script never imports Blender Python or writes to a .blend file. It exercises
the registered typed studio and creative tools against an explicit live session,
then saves decoded render-image responses and a compact acceptance manifest.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = Path(
    r"G:\TANYA_AI_Project\TanyaOS\tools\blender_agent\workspace\output\Tanya_Photo_Studio_20261215\render_tests"
)
DEFAULT_STAGED_FILE = Path(
    r"G:\TANYA_AI_Project\TanyaOS\tools\blender_agent\workspace\Tanya_PhotoStudio_Staged_20261215.blend"
)
STUDIO_WORKSPACE = Path(
    r"G:\TANYA_AI_Project\TanyaOS\tools\blender_agent\workspace"
)


class AcceptanceError(RuntimeError):
    pass


async def _call(client: ClientSession, name: str, arguments: dict) -> dict:
    response = await client.call_tool(name, arguments)
    if response.isError:
        message = " ".join(
            item.text for item in response.content if getattr(item, "text", None)
        )
        raise AcceptanceError(f"{name} failed: {message[:1000]}")
    value = response.structuredContent
    if not value or not value.get("ok"):
        raise AcceptanceError(f"{name} returned an unsuccessful result: {value!r}")
    return value["data"]


async def _apply_studio(client: ClientSession, session_id: str, request: dict) -> dict:
    preview = await _call(
        client,
        "blender_preview_photo_studio",
        {"session_id": session_id, "request": request},
    )
    return await _call(
        client,
        "blender_apply_photo_studio",
        {
            "session_id": session_id,
            "request": {
                "preview_id": preview["preview_id"],
                "confirmation": preview["preview_id"],
            },
        },
    )


async def _render(
    client: ClientSession,
    session_id: str,
    output_dir: Path,
    label: str,
    frame: int,
    *,
    camera: str,
    density: str = "full",
    engine: str = "eevee",
    resolution: str = "landscape",
    pose: str = "current",
    cycles_samples: int | None = None,
    intensity: float = 0.04,
) -> dict:
    configured = await _apply_studio(
        client,
        session_id,
        {
            "action": "configure",
            "camera": camera,
            "point_density": density,
            "resolution": resolution,
            "engine": engine,
            "cycles_samples": cycles_samples,
            "source": "original",
            "frame": frame,
            "pose": pose,
            "lighting_intensity": intensity,
            "background_color": [0.001, 0.001, 0.001],
        },
    )
    render_preview = await _call(
        client,
        "blender_preview_creative",
        {
            "session_id": session_id,
            "request": {
                "action": "render",
                "frame_start": frame,
                "frame_end": frame,
            },
        },
    )
    job = await _call(
        client,
        "blender_apply_creative",
        {
            "session_id": session_id,
            "preview_id": render_preview["preview_id"],
            "confirmation": render_preview["preview_id"],
        },
    )
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        status = await _call(
            client,
            "blender_render_job_status",
            {"session_id": session_id, "job_id": job["job_id"]},
        )
        if status["state"] != "running":
            break
        await asyncio.sleep(0.75)
    else:
        raise AcceptanceError(f"{label}: render job timed out: {job['job_id']}")
    if status["state"] != "completed" or status.get("exit_code") != 0:
        raise AcceptanceError(
            f"{label}: render did not complete cleanly: "
            f"state={status.get('state')} exit={status.get('exit_code')} "
            f"invalid={status.get('invalid_frames')} log={status.get('log')}"
        )
    if status.get("completed_frames") != 1 or status.get("invalid_frames"):
        raise AcceptanceError(f"{label}: incomplete frame set: {status}")
    image_result = await client.call_tool(
        "blender_get_render_image",
        {
            "session_id": session_id,
            "job_id": job["job_id"],
            "frame": frame,
            "image_format": "jpeg",
            "width": 1280,
            "height": 1280,
        },
    )
    if image_result.isError:
        message = " ".join(
            item.text for item in image_result.content if getattr(item, "text", None)
        )
        raise AcceptanceError(f"{label}: image retrieval failed: {message[:1000]}")
    images = [item for item in image_result.content if getattr(item, "type", None) == "image"]
    if not images:
        raise AcceptanceError(f"{label}: no image pixels returned by ForgeMCP")
    output_dir.mkdir(parents=True, exist_ok=True)
    image_path = output_dir / f"{label}.jpg"
    image_path.write_bytes(base64.b64decode(images[0].data, validate=True))
    metadata = {
        "label": label,
        "job_id": job["job_id"],
        "frame": frame,
        "scene": status.get("scene"),
        "resolution": status.get("resolution"),
        "state": status["state"],
        "exit_code": status.get("exit_code"),
        "completed_frames": status.get("completed_frames"),
        "invalid_frames": status.get("invalid_frames"),
        "render_directory": status.get("directory"),
        "render_log": status.get("log"),
        "image_path": str(image_path),
        "image_pixels_received": True,
        "configuration": configured,
    }
    print(json.dumps(metadata, ensure_ascii=False), flush=True)
    return metadata


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--suite",
        choices=("primary", "cycles", "ik", "finalize", "verify"),
        default="primary",
        help="primary renders full density, close-up, and three walk frames",
    )
    parser.add_argument("--staged-file", type=Path, default=DEFAULT_STAGED_FILE)
    args = parser.parse_args()
    env = {**os.environ, "FORGE_PROJECT_ROOT": str(ROOT)}
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "server.main"],
        cwd=str(ROOT),
        env=env,
    )
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            needed = {
                "forge_list_sessions",
                "blender_scene_info",
                "blender_preview_photo_studio",
                "blender_apply_photo_studio",
                "blender_preview_creative",
                "blender_apply_creative",
                "blender_render_job_status",
                "blender_get_render_image",
            }
            missing = sorted(needed - names)
            if missing:
                raise AcceptanceError(f"Required typed tools are missing: {missing}")
            sessions = await _call(client, "forge_list_sessions", {})
            match = next(
                (item for item in sessions.get("sessions", []) if item.get("session_id") == args.session_id),
                None,
            )
            if not match or not match.get("connected"):
                raise AcceptanceError(f"Explicit Blender session is not connected: {args.session_id}")
            scene = await _call(
                client,
                "blender_scene_info",
                {"session_id": args.session_id},
            )
            allowed_files = (
                {"Tanya_Photo_Studio.blend", "Tanya_PhotoStudio_Staged_20261215.blend"}
                if args.suite == "verify"
                else {"Tanya_Photo_Studio.blend"}
            )
            if Path(scene.get("file", "")).name not in allowed_files:
                raise AcceptanceError(f"Unexpected active file in selected session: {scene.get('file')}")
            if scene.get("scene_name") != "Tanya Editing":
                raise AcceptanceError(f"Unexpected active scene: {scene.get('scene_name')}")
            print(
                json.dumps(
                    {
                        "verified_session": args.session_id,
                        "file": scene.get("file"),
                        "scene": scene.get("scene_name"),
                        "frame": scene.get("frame_current"),
                        "version": scene.get("blender_version"),
                        "suite": args.suite,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

            results = []
            if args.suite == "primary":
                results.append(
                    await _render(
                        client,
                        args.session_id,
                        args.output_dir,
                        "FullDensity_FullBody_Front_frame_002",
                        2,
                        camera="CAM_Full_Body_—_Front",
                        intensity=0.04,
                    )
                )
                results.append(
                    await _render(
                        client,
                        args.session_id,
                        args.output_dir,
                        "FullDensity_FacialCloseUp_frame_002",
                        2,
                        camera="CAM_Facial_Close-Up",
                        intensity=0.04,
                    )
                )
                for frame in (2, 39, 76):
                    results.append(
                        await _render(
                            client,
                            args.session_id,
                            args.output_dir,
                            f"FullDensity_Walk_frame_{frame:03d}",
                            frame,
                            camera="CAM_Walking_Animation",
                            intensity=0.04,
                        )
                    )
            elif args.suite == "cycles":
                result = await _render(
                    client,
                    args.session_id,
                    args.output_dir,
                    "CyclesPreview_1M_frame_002",
                    2,
                    camera="CAM_Full_Body_—_Front",
                    density="preview",
                    engine="cycles",
                    resolution="landscape_preview",
                    cycles_samples=8,
                    intensity=0.04,
                )
                results.append(result)
            elif args.suite == "ik":
                results.append(
                    await _render(
                        client,
                        args.session_id,
                        args.output_dir,
                        "IKHandLift_8cm_FullDensity_frame_002",
                        2,
                        camera="CAM_Full_Body_—_Front",
                        pose="ik_hand_lift",
                        intensity=0.04,
                    )
                )
            elif args.suite == "finalize":
                staged = args.staged_file.resolve()
                if staged.parent != STUDIO_WORKSPACE.resolve():
                    raise AcceptanceError("The staged .blend path must remain in Tanya's workspace root.")
                if staged.name != "Tanya_PhotoStudio_Staged_20261215.blend":
                    raise AcceptanceError("Use the fixed, non-overwriting Tanya studio staging name.")
                if staged.exists():
                    raise AcceptanceError(f"Refusing to overwrite a staged .blend: {staged}")
                configured = await _apply_studio(
                    client,
                    args.session_id,
                    {
                        "action": "configure",
                        "camera": "CAM_Full_Body_—_Front",
                        "point_density": "full",
                        "resolution": "landscape",
                        "engine": "eevee",
                        "cycles_samples": 64,
                        "source": "original",
                        "frame": 2,
                        "pose": "current",
                        "lighting_intensity": 0.04,
                        "background_color": [0.001, 0.001, 0.001],
                    },
                )
                preview = await _call(
                    client,
                    "blender_preview_creative",
                    {
                        "session_id": args.session_id,
                        "request": {"action": "save_copy", "path": str(staged)},
                    },
                )
                saved = await _call(
                    client,
                    "blender_apply_creative",
                    {
                        "session_id": args.session_id,
                        "preview_id": preview["preview_id"],
                        "confirmation": preview["preview_id"],
                    },
                )
                if saved.get("state") != "saved":
                    raise AcceptanceError(f"The typed copy save did not confirm success: {saved}")
                print(
                    json.dumps(
                        {
                            "final_configuration": configured,
                            "staged_save": saved,
                            "staged_file": str(staged),
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
            else:
                preview = await _call(
                    client,
                    "blender_preview_photo_studio",
                    {
                        "session_id": args.session_id,
                        "request": {"action": "configure"},
                    },
                )
                plan = preview.get("plan", {})
                if plan.get("source_file") != scene.get("file"):
                    raise AcceptanceError("The photo-studio preview resolved a different file.")
                if plan.get("scene") != "Tanya Editing":
                    raise AcceptanceError("The photo-studio preview resolved a different scene.")
                print(
                    json.dumps(
                        {
                            "read_only_studio_preview": plan,
                            "preview_id": preview.get("preview_id"),
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
            print(json.dumps({"suite_complete": args.suite, "render_count": len(results)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except Exception as failure:
        def flatten(exc):
            if isinstance(exc, BaseExceptionGroup):
                for nested in exc.exceptions:
                    yield from flatten(nested)
            else:
                yield exc

        messages = "; ".join(str(exc) for exc in flatten(failure))
        print(f"ACCEPTANCE FAILED: {messages}", file=sys.stderr, flush=True)
        raise SystemExit(1)
