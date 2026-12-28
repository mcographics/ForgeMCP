"""Exercise one-object Origin to Geometry through real Blender and Forge MCP."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def run(args):
    work = Path(tempfile.mkdtemp(prefix=f"forge-origin-{args.mode}-", dir=ROOT / "Saved"))
    env = {
        **os.environ,
        "FORGE_PROJECT_ROOT": str(ROOT),
        "FORGE_ORIGIN_TEST_ROOT": str(work),
        "FORGE_BLENDER_SESSION_DIR": str(work / "sessions"),
        "FORGE_UNREAL_SESSION_DIR": str(work / "unreal"),
        "BLENDER_USER_CONFIG": str(work / "config"),
        "BLENDER_USER_SCRIPTS": str(work / "scripts"),
        "BLENDER_USER_EXTENSIONS": str(work / "extensions"),
    }
    if args.mode == "scratch":
        env["FORGE_ORIGIN_FIXTURE"] = "1"
    else:
        source = Path(args.troy_copy).resolve()
        if not source.is_file() or source.suffix.lower() != ".blend":
            raise FileNotFoundError("Use an existing disposable Troy .blend copy.")
        env["FORGE_ORIGIN_OPEN_FILE"] = str(source)
    log_path = work / "blender.log"
    log = log_path.open("wb")
    process = subprocess.Popen(
        [args.blender, "--background", "--factory-startup", "--python-exit-code", "1",
         "--python", str(ROOT / "scripts" / "origin_bridge_probe.py")],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    log.close()
    report = {"mode": args.mode, "work": str(work), "checks": []}
    try:
        deadline = time.monotonic() + (240 if args.mode == "scratch" else 900)
        while not (work / "bridge-ready").exists():
            if process.poll() is not None:
                raise RuntimeError(f"Blender exited during startup; inspect {log_path}")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Blender startup timed out; inspect {log_path}")
            await asyncio.sleep(0.2)

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "server.main"],
            cwd=str(ROOT),
            env=env,
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                needed = {
                    "forge_list_sessions", "blender_scene_info", "blender_inspect_object",
                    "blender_list_objects",
                    "blender_inspect_mesh_geometry", "blender_preview_origin_to_geometry",
                    "blender_apply_origin_to_geometry",
                }
                assert needed <= names, sorted(needed - names)
                report["checks"].append("typed origin preview/apply tools discovered over stdio MCP")

                async def invoke(tool, payload, expect_error=None):
                    response = await client.call_tool(tool, payload)
                    structured = response.structuredContent
                    if expect_error:
                        text = "\n".join(block.text for block in response.content if hasattr(block, "text"))
                        encoded = json.dumps(structured or {}) + text
                        assert expect_error in encoded and (
                            response.isError or (structured and not structured.get("ok"))
                        ), (tool, expect_error, encoded)
                        return structured or {"error_text": text}
                    assert not response.isError, (tool, structured, response.content)
                    assert structured and structured.get("ok"), structured
                    return structured["data"]

                sessions = await invoke("forge_list_sessions", {})
                blender_sessions = [s for s in sessions["sessions"] if s["connected"] and s["kind"] == "blender"]
                assert len(blender_sessions) == 1, blender_sessions
                session_id = blender_sessions[0]["session_id"]
                common = {"session_id": session_id}
                scene = await invoke("blender_scene_info", common)
                assert scene["mode"] == "OBJECT", scene
                if args.mode == "batch":
                    assert Path(scene["file"]).resolve() == Path(args.troy_copy).resolve(), (
                        "The explicit disposable Troy copy is not the loaded file.", scene["file"]
                    )
                catalog = await invoke("blender_list_objects", {**common, "limit": 32})
                assert catalog["total"] >= scene["object_count"] and catalog["objects"]
                assert "origin_preview" in blender_sessions[0]["health"]["capabilities"]
                report["session_id"] = session_id
                report["blender_version"] = blender_sessions[0]["health"]["blender_version"]
                report["checks"].append("explicit connected Blender session and Object Mode verified")
                report["checks"].append("bounded object hierarchy catalog read back through Forge")

                if args.mode == "troy" and args.target == "__inventory__":
                    roots = await invoke("blender_list_objects", {
                        **common, "roots_only": True, "object_type": "EMPTY", "limit": 256,
                    })
                    report["empty_root_groups"] = roots["objects"]
                    report["empty_root_count"] = roots["total"]
                    all_objects = []
                    total_objects = None
                    for offset in range(0, scene["object_count"], 256):
                        page = await invoke("blender_list_objects", {
                            **common, "offset": offset, "limit": 256,
                        })
                        total_objects = page["total"]
                        all_objects.extend(page["objects"])
                    grouped = {}
                    for item in all_objects:
                        group = grouped.setdefault(item["root"], {
                            "name": item["root"], "object_count": 0, "mesh_count": 0,
                            "vertices": 0, "faces": 0, "types": {},
                            "bounds_min": [float("inf")] * 3,
                            "bounds_max": [float("-inf")] * 3,
                        })
                        group["object_count"] += 1
                        group["types"][item["type"]] = group["types"].get(item["type"], 0) + 1
                        if item["mesh_counts"]:
                            group["mesh_count"] += 1
                            group["vertices"] += item["mesh_counts"]["vertices"]
                            group["faces"] += item["mesh_counts"]["faces"]
                            bounds = item["bounds_world"]
                            for axis in range(3):
                                group["bounds_min"][axis] = min(group["bounds_min"][axis], bounds["min"][axis])
                                group["bounds_max"][axis] = max(group["bounds_max"][axis], bounds["max"][axis])
                    report["catalog_object_total"] = total_objects
                    report["assembly_root_summaries"] = sorted(
                        grouped.values(), key=lambda group: (group["mesh_count"], group["vertices"]), reverse=True
                    )[:40]
                    report["ship_name_matches"] = {}
                    for term in ("troy", "ship", "star", "hull", "capital"):
                        found = await invoke("blender_list_objects", {
                            **common, "name_contains": term, "object_type": "MESH", "limit": 64,
                        })
                        report["ship_name_matches"][term] = [obj["name"] for obj in found["objects"]]

                async def geometry(name):
                    return await invoke("blender_inspect_mesh_geometry", {
                        **common, "name": name, "vertex_start": 0, "vertex_count": 128,
                        "face_start": 0, "face_count": 128,
                    })

                async def object_info(name):
                    return await invoke("blender_inspect_object", {**common, "name": name})

                async def apply_one(name):
                    preview = await invoke("blender_preview_origin_to_geometry", {
                        **common, "request": {"name": name},
                    })
                    assert preview["target"] == name and preview["operation"] == "object.origin_set"
                    return await invoke("blender_apply_origin_to_geometry", {
                        **common, "preview_id": preview["preview_id"],
                        "confirmation": preview["preview_id"],
                    })

                async def creative_apply(request):
                    preview = await invoke("blender_preview_creative", {
                        **common, "request": request,
                    })
                    return await invoke("blender_apply_creative", {
                        **common, "preview_id": preview["preview_id"],
                        "confirmation": preview["preview_id"],
                    })

                async def one_origin_attempt(name):
                    response = await client.call_tool(
                        "blender_preview_origin_to_geometry",
                        {**common, "request": {"name": name}},
                    )
                    preview_result = response.structuredContent or {}
                    if not preview_result.get("ok"):
                        error = preview_result.get("error", {})
                        return None, {
                            "code": error.get("code", "preview_failed"),
                            "reason": error.get("message", "Origin preview was rejected."),
                        }
                    preview = preview_result["data"]
                    if preview.get("origin_is_centered"):
                        return None, {
                            "code": "already_centered",
                            "reason": "The mesh geometry center is already at the object origin.",
                        }
                    applied = await invoke("blender_apply_origin_to_geometry", {
                        **common, "preview_id": preview["preview_id"],
                        "confirmation": preview["preview_id"],
                    })
                    assert (
                        applied.get("state") == "applied_and_verified"
                        and applied.get("name") == name
                        and applied.get("origin_centered_on_mesh") is True
                        and applied.get("visible_geometry_preserved") is True
                        and applied.get("child_world_transforms_preserved") is True
                        and applied.get("parenting_preserved") is True
                        and applied.get("selection_restored") is True
                    ), (name, applied)
                    return applied, None

                if args.mode == "scratch":
                    a_before = await geometry("OriginTarget_A")
                    b_before = await geometry("OriginUntouched_B")
                    b_info_before = await object_info("OriginUntouched_B")
                    result_a = await apply_one("OriginTarget_A")
                    a_after = await geometry("OriginTarget_A")
                    b_after = await geometry("OriginUntouched_B")
                    b_info_after = await object_info("OriginUntouched_B")
                    assert result_a["visible_geometry_preserved"] and result_a["maximum_world_vertex_shift"] <= 1e-5, result_a
                    assert result_a["origin_centered_on_mesh"] and result_a["selection_restored"], result_a
                    assert result_a["child_world_transforms_preserved"] and result_a["parenting_preserved"], result_a
                    assert a_before["vertices"] != a_after["vertices"], "target's local coordinates should be recentered"
                    assert b_before["vertices"] == b_after["vertices"], "unselected mesh geometry changed"
                    assert b_info_before["location"] == b_info_after["location"]
                    report["target_a"] = result_a
                    report["checks"].append("mesh A centered; world vertices and child placement preserved; previous multi-selection restored")

                    result_b = await apply_one("OriginUntouched_B")
                    assert result_b["visible_geometry_preserved"] and result_b["origin_centered_on_mesh"]
                    report["target_b"] = result_b
                    report["checks"].append("mesh B changed in its own separate one-target call")

                    command = await invoke("blender_inspect_command", {
                        **common, "identifier": "object.origin_set",
                    })
                    assert command["execution"] == "origin_to_geometry"
                    sphere = await creative_apply({
                        "action": "create_object", "name": "OriginOperatorSphere",
                        "type": "mesh.primitive_uv_sphere_add",
                        "parameters": {"segments": 16, "ring_count": 8, "radius": 1.0},
                    })
                    assert sphere["state"] == "completed"
                    sphere_info = await object_info("OriginOperatorSphere")
                    assert sphere_info["type"] == "MESH" and sphere_info["mesh"]["vertices"] > 50
                    await creative_apply({
                        "action": "mesh_operator",
                        "target": {"kind": "object", "name": "OriginUntouched_B"},
                        "type": "mesh.subdivide", "parameters": {"number_cuts": 1},
                    })
                    subdivided = await object_info("OriginUntouched_B")
                    assert subdivided["mesh"]["faces"] > 6
                    report["checks"].append("tested create and mesh operators remain executable only through typed preview/apply")

                    await invoke("blender_preview_origin_to_geometry", {
                        **common, "request": {"name": "OriginAnimated_C"},
                    }, expect_error="manual_review_required")
                    await invoke("blender_preview_origin_to_geometry", {
                        **common, "request": {"name": "Turret_Hinge_A"},
                    }, expect_error="manual_review_required")
                    report["checks"].append("animated and hinge-named parts rejected with explicit manual-review reasons")
                elif args.mode == "batch":
                    if Path(args.output_copy).exists():
                        raise FileExistsError("The final output copy already exists; choose a new path.")
                    mesh_names = []
                    for offset in range(0, scene["object_count"], 256):
                        page = await invoke("blender_list_objects", {
                            **common, "object_type": "MESH", "offset": offset, "limit": 256,
                        })
                        mesh_names.extend(item["name"] for item in page["objects"])
                    report["source_copy"] = args.troy_copy
                    report["target_count"] = len(mesh_names)
                    report["applied"] = []
                    report["skipped"] = []
                    report["failed"] = []
                    for index, name in enumerate(mesh_names, start=1):
                        try:
                            result, skipped = await one_origin_attempt(name)
                        except Exception as error:
                            report["failed"].append({
                                "name": name,
                                "reason": f"{type(error).__name__}: {error}",
                            })
                            report["halted_on"] = name
                            break
                        if skipped:
                            report["skipped"].append({"name": name, **skipped})
                        else:
                            report["applied"].append({
                                "name": name,
                                "maximum_world_vertex_shift": result["maximum_world_vertex_shift"],
                                "descendant_count": result["descendant_count"],
                            })
                        if index % 25 == 0 or index == len(mesh_names):
                            print(json.dumps({
                                "progress": index,
                                "total": len(mesh_names),
                                "applied": len(report["applied"]),
                                "skipped": len(report["skipped"]),
                                "failed": len(report["failed"]),
                                "current": name,
                            }), flush=True)
                    saved = await creative_apply({
                        "action": "save_copy", "path": args.output_copy,
                    })
                    assert saved.get("state") == "saved" and saved.get("path") == args.output_copy, saved
                    report["output_copy"] = saved
                    report["passed"] = not report["failed"]
                    report["checks"].append("each eligible mesh used an individual preview/apply call; risky parts were recorded as skips")
                    report["checks"].append("final result saved as a new .blend copy; source working copy was not overwritten")
                    if report["failed"]:
                        raise RuntimeError("A part failed verification; verified progress was saved to the new output copy and processing stopped.")
                elif args.mode == "verify":
                    info = await object_info(args.target)
                    preview = await invoke("blender_preview_origin_to_geometry", {
                        **common, "request": {"name": args.target},
                    })
                    assert preview["origin_is_centered"] is True, preview
                    report["target"] = args.target
                    report["target_info"] = info
                    report["target_preview"] = preview
                    report["checks"].append("saved copy reopened in isolated Blender and target origin preview reports centered")
                else:
                    target_before = await object_info(args.target)
                    result = await apply_one(args.target)
                    target_after = await object_info(args.target)
                    assert result["visible_geometry_preserved"] and result["origin_centered_on_mesh"], result
                    assert result["selection_restored"] and result["parenting_preserved"], result
                    report["target"] = args.target
                    report["target_before"] = target_before
                    report["target_after"] = target_after
                    report["result"] = result
                    report["checks"].append("one target in disposable Troy copy changed and verified through Forge")
                if args.mode != "batch":
                    report["passed"] = True
    except Exception as error:
        report["passed"] = False
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        (work / "stop").write_text("stop", encoding="ascii")
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=20)
        (work / "acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", required=True)
    parser.add_argument("--mode", choices=("scratch", "troy", "batch", "verify"), required=True)
    parser.add_argument("--troy-copy", default="")
    parser.add_argument("--output-copy", default="")
    parser.add_argument("--target", default="polySurface4092")
    asyncio.run(run(parser.parse_args()))
