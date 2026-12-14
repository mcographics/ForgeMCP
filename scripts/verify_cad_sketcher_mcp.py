"""Real stdio MCP -> authenticated scratch Blender -> installed CAD Sketcher."""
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


def rectangle():
    return {"action": "create", "sketch_name": "SmokeRectangle", "plane": "XY",
            "points": [{"name": "A", "co": [0.0, 0.0], "fixed": True},
                       {"name": "B", "co": [4.0, 0.0]}, {"name": "C", "co": [4.0, 2.0]},
                       {"name": "D", "co": [0.0, 2.0]}],
            "lines": [{"name": n, "start": a, "end": b} for n, a, b in
                      [("AB", "A", "B"), ("BC", "B", "C"), ("CD", "C", "D"), ("DA", "D", "A")]],
            "constraints": [
                {"name": "BottomH", "kind": "horizontal", "first": "AB"},
                {"name": "TopH", "kind": "horizontal", "first": "CD"},
                {"name": "RightV", "kind": "vertical", "first": "BC"},
                {"name": "LeftV", "kind": "vertical", "first": "DA"},
                {"name": "Width", "kind": "distance", "first": "A", "second": "B", "value": 4.0},
                {"name": "Height", "kind": "distance", "first": "B", "second": "C", "value": 2.0}]}


async def main():
    work = Path(tempfile.mkdtemp(prefix="cad-mcp-", dir=ROOT / "Saved"))
    env = {**os.environ, "FORGE_PROJECT_ROOT": str(ROOT), "FORGE_CAD_TEST_ROOT": str(work),
           "FORGE_BLENDER_SESSION_DIR": str(work / "sessions"),
           "FORGE_UNREAL_SESSION_DIR": str(work / "unreal")}
    with (work / "bridge.log").open("wb") as log:
        process = subprocess.Popen([sys.argv[1], "--background", "--factory-startup",
                                    "--disable-autoexec", "--python-exit-code", "1", "--python",
                                    str(ROOT / "scripts/cad_sketcher_bridge_probe.py")], env=env,
                                   stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    evidence = {"work": str(work), "checks": []}
    try:
        deadline = time.monotonic() + 45
        while not (work / "bridge-ready").exists():
            assert process.poll() is None, (work / "bridge.log").read_text(errors="replace")[-5000:]
            assert time.monotonic() < deadline, "Scratch bridge startup timeout"
            await asyncio.sleep(.1)
        params = StdioServerParameters(command=sys.executable, args=["-m", "server.main"], cwd=str(ROOT), env=env)
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                names = {t.name for t in (await client.list_tools()).tools}
                assert {"blender_preview_cad_sketch", "blender_apply_cad_sketch", "blender_inspect_cad_sketch"} <= names
                session = f"blender-{process.pid}"

                async def call(name, args):
                    response = await client.call_tool(name, {**args, "session_id": session})
                    assert not response.isError, response
                    data = response.structuredContent
                    assert data and data.get("ok"), data
                    return data["data"]

                async def apply(request):
                    preview = await call("blender_preview_cad_sketch", {"request": request})
                    identifier = preview["preview_id"]
                    return await call("blender_apply_cad_sketch", {"preview_id": identifier, "confirmation": identifier})

                info = await call("blender_scene_info", {})
                assert info["blender_version"] == "5.2.4 LTS"
                evidence["checks"].append("Blender 5.2.4 LTS authenticated through MCP")
                first = (await apply(rectangle()))["result"]
                assert first["solver_state"] == "OKAY" and first["degrees_of_freedom"] == 0, first
                evidence["before"] = first
                evidence["checks"].append("4 x 2 m rectangle fully constrained, solver OKAY, zero DOF")
                upper = rectangle()
                upper["sketch_name"] = "UpperRectangle"
                upper["origin"] = [0.0, 0.0, 1.0]
                await apply(upper)
                loft = await call("blender_preview_cad_loft", {"request": {
                    "mesh_name": "RectangleBody", "sections": [
                        {"sketch_name": "SmokeRectangle", "points": ["A", "B", "C", "D"]},
                        {"sketch_name": "UpperRectangle", "points": ["A", "B", "C", "D"]}]}})
                await call("blender_apply_cad_sketch", {"preview_id": loft["preview_id"], "confirmation": loft["preview_id"]})
                changed = (await apply({"action": "set_dimension", "sketch_name": "SmokeRectangle",
                                        "dimension_name": "Width", "value": 6.0}))["result"]
                assert changed["solver_state"] == "OKAY" and changed["degrees_of_freedom"] == 0
                readback = await call("blender_inspect_cad_sketch", {"sketch_name": "SmokeRectangle"})
                points = {p["name"]: p["positions"][0] for p in readback["geometry"] if p["name"] in {"A", "B", "C", "D"}}
                assert abs(points["B"][0] - 6) < 1e-5 and abs(points["C"][0] - 6) < 1e-5, points
                assert abs(points["C"][1] - 2) < 1e-5
                evidence["after"] = readback
                evidence["checks"].append("Width changed through MCP to 6 m; solved vertices and height read back correctly")
                mesh = await call("blender_inspect_mesh_geometry", {"name": "RectangleBody"})
                evidence["derived_mesh"] = mesh
                assert any(abs(v["position"][0]-6.0)<1e-5 for v in mesh["vertices"]), mesh
                evidence["checks"].append("Source-linked loft mesh refreshed after dimension change")
                stale = await call("blender_preview_cad_sketch", {"request": {"action": "solve", "sketch_name": "SmokeRectangle"}})
                await apply({"action": "set_dimension", "sketch_name": "SmokeRectangle", "dimension_name": "Width", "value": 5.0})
                rejected = await client.call_tool("blender_apply_cad_sketch", {"session_id": session,
                    "preview_id": stale["preview_id"], "confirmation": stale["preview_id"]})
                assert rejected.structuredContent and not rejected.structuredContent["ok"], rejected
                evidence["checks"].append("Stale preview rejected after sketch geometry changed")
                bad = rectangle()
                bad["sketch_name"] = "ContradictoryRectangle"
                bad["constraints"].append({"name": "ConflictingWidth", "kind": "distance", "first": "A", "second": "B", "value": 3.0})
                bad_plan = await call("blender_preview_cad_sketch", {"request": bad})
                rejected = await client.call_tool("blender_apply_cad_sketch", {"session_id": session,
                    "preview_id": bad_plan["preview_id"], "confirmation": bad_plan["preview_id"]})
                assert rejected.structuredContent and not rejected.structuredContent["ok"], rejected
                state = await call("blender_scene_info", {})
                assert not any(o["name"].startswith("ContradictoryRectangle") for o in state["objects"]), state
                evidence["checks"].append("Contradictory sketch rejected and new sketch/plane objects rolled back")
                await apply({"action": "set_dimension", "sketch_name": "SmokeRectangle", "dimension_name": "Width", "value": 6.0})
        evidence["status"] = "PASS"
    finally:
        (work / "stop").write_text("stop")
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.terminate()
        (work / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
