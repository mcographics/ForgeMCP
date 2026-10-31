"""Headless Blender fixtures and capacity benchmark; never writes a .blend file."""

from __future__ import annotations

import argparse
import array
import ctypes
import json
import os
import sys
import time
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ADDON_ROOT = ROOT / "blender-addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from majestic_forge.automation import mesh_face_vertices_info, mesh_geometry_info  # noqa: E402
from majestic_forge.geometry_capacity import GeometryLimits  # noqa: E402
from majestic_forge.topology import TopologyJobManager  # noqa: E402


def parse_args():
    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", choices=("fixtures", "pages", "vertices", "edges", "faces", "triangles", "cancel"), default="fixtures")
    parser.add_argument("--elements", type=int, default=100_000)
    parser.add_argument("--memory-mib", type=int, default=1024)
    parser.add_argument("--time-seconds", type=int, default=1200)
    parser.add_argument("--duplicate-detection", action="store_true")
    return parser.parse_args(arguments)


def peak_working_set_bytes():
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t),
            ]
        counters = PROCESS_MEMORY_COUNTERS_EX()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
            ctypes.c_ulong,
        )
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        process = kernel32.GetCurrentProcess()
        if not psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
            return None
        return int(counters.PeakWorkingSetSize)
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value * (1024 if sys.platform != "darwin" else 1))
    except (ImportError, AttributeError):
        return None


def add_object(mesh, name):
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def build_fixture(case: str, count: int):
    mesh = bpy.data.meshes.new(f"ForgeGeometry_{case}")
    if case == "vertices":
        mesh.vertices.add(count)
    elif case == "edges":
        mesh.vertices.add(count)
        mesh.edges.add(count)
        indices = np.arange(count, dtype=np.int32)
        endpoints = np.empty((count, 2), dtype=np.int32)
        endpoints[:, 0] = indices
        endpoints[:, 1] = (indices + 1) % max(1, count)
        mesh.edges.foreach_set("vertices", endpoints.ravel())
        del endpoints, indices
    elif case in {"faces", "triangles", "cancel"}:
        # Every face shares one triangle. This creates the requested face/triangle
        # count with three vertices and three edges, stressing compact loop processing
        # and overconnected-edge detection without a large Python object graph.
        mesh.vertices.add(3)
        mesh.edges.add(3)
        mesh.loops.add(count * 3)
        mesh.polygons.add(count)
        mesh.edges.foreach_set("vertices", array.array("i", [0, 1, 1, 2, 2, 0]))
        loop_values = np.empty(count * 3, dtype=np.int32)
        loop_values[0::3] = 0
        loop_values[1::3] = 1
        loop_values[2::3] = 2
        mesh.loops.foreach_set("vertex_index", loop_values)
        mesh.loops.foreach_set("edge_index", loop_values)
        starts = np.arange(count, dtype=np.int32) * 3
        mesh.polygons.foreach_set("loop_start", starts)
        mesh.polygons.foreach_set("loop_total", array.array("i", [3]) * count)
        del loop_values, starts
    else:
        raise ValueError(f"Unknown fixture case: {case}")
    mesh.update(calc_edges=False)
    obj = add_object(mesh, f"ForgeGeometry_{case}")
    bpy.context.view_layer.update()
    return obj


def run_job(obj, args, include_evaluated=False, cancel=False):
    limits = GeometryLimits(
        vertices=5_000_000,
        edges=5_000_000,
        faces=5_000_000,
        evaluated_triangles=5_000_000,
        memory_mib=args.memory_mib,
        time_seconds=args.time_seconds,
    )
    manager = TopologyJobManager()
    started = time.perf_counter()
    queued = manager.start(
        obj.name,
        limits,
        include_evaluated=include_evaluated,
        include_duplicate_detection=args.duplicate_detection,
    )
    manager.tick()
    captured_at = time.perf_counter()
    if cancel:
        manager.cancel(queued["job_id"], queued["job_id"])
    result = None
    while time.perf_counter() - started < args.time_seconds + 30:
        manager.tick()
        state = manager.status(queued["job_id"])
        if state["status"] in {"completed", "failed", "cancelled"}:
            result = state
            break
        time.sleep(0.02)
    if result is None:
        manager.cancel(queued["job_id"], queued["job_id"])
        manager.close()
        raise RuntimeError("Diagnostic job did not reach a terminal state within its watchdog.")
    elapsed = time.perf_counter() - started
    manager.close()
    return queued, result, {
        "snapshot_capture_seconds": round(captured_at - started, 4),
        "total_seconds": round(elapsed, 4),
    }


def run_small_fixtures(args):
    cases = [
        ("LooseAndBoundary", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (3, 0, 0), (9, 9, 9)],
         [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5)], [[0, 1, 2, 3]]),
        ("Disconnected", [(0, 0, 0), (1, 0, 0), (0, 1, 0), (5, 0, 0), (6, 0, 0), (5, 1, 0)],
         [(0, 1), (1, 2), (2, 0), (3, 4), (4, 5), (5, 3)], [[0, 1, 2], [3, 4, 5]]),
        ("NonManifold", [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1)],
         [(0, 1), (1, 2), (2, 0), (1, 3), (3, 0), (1, 4), (4, 0)],
         [[0, 1, 2], [1, 0, 3], [0, 1, 4]]),
        ("Degenerate", [(0, 0, 0), (1, 0, 0), (0, 1, 0)],
         [(0, 1), (1, 2), (2, 0)], [[0, 1, 0]]),
    ]
    results = []
    for name, vertices, edges, faces in cases:
        mesh = bpy.data.meshes.new(f"ForgeFixture_{name}")
        mesh.from_pydata(vertices, edges, faces)
        mesh.update()
        obj = add_object(mesh, f"ForgeFixture_{name}")
        _, state, timings = run_job(obj, args, include_evaluated=True)
        if state["status"] != "completed":
            raise AssertionError(f"{name} failed: {state}")
        result = state["result"]
        if name == "LooseAndBoundary" and (result["loose_vertices"] != 1 or result["boundary_edges"] != 4):
            raise AssertionError(f"Loose/boundary fixture failed: {result}")
        if name == "Disconnected" and result["components"] != 2:
            raise AssertionError(f"Disconnected component fixture failed: {result}")
        if name == "NonManifold" and result["overconnected_edges"] != 1:
            raise AssertionError(f"Non-manifold fixture failed: {result}")
        if name == "Degenerate" and result["degenerate_faces"] != 1:
            raise AssertionError(f"Degenerate face fixture failed: {result}")
        results.append({"fixture": name, "status": state["status"], "result": result, "timings": timings})
    return results


def run_page_fixture(count):
    mesh = bpy.data.meshes.new("ForgeGeometry_HighValencePage")
    mesh.vertices.add(count)
    mesh.edges.add(count)
    mesh.loops.add(count)
    mesh.polygons.add(1)
    indices = np.arange(count, dtype=np.int32)
    coordinates = np.zeros((count, 3), dtype=np.float32)
    coordinates[:, 0] = np.cos(indices.astype(np.float32) * (2.0 * np.pi / count))
    coordinates[:, 1] = np.sin(indices.astype(np.float32) * (2.0 * np.pi / count))
    endpoints = np.empty((count, 2), dtype=np.int32)
    endpoints[:, 0] = indices
    endpoints[:, 1] = (indices + 1) % count
    mesh.vertices.foreach_set("co", coordinates.ravel())
    mesh.edges.foreach_set("vertices", endpoints.ravel())
    mesh.loops.foreach_set("vertex_index", indices)
    mesh.loops.foreach_set("edge_index", indices)
    mesh.polygons.foreach_set("loop_start", array.array("i", [0]))
    mesh.polygons.foreach_set("loop_total", array.array("i", [count]))
    mesh.update(calc_edges=False)
    obj = add_object(mesh, "ForgeGeometry_HighValencePage")
    summary = mesh_geometry_info(obj.name, face_count=1)
    encoded = json.dumps(summary, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(encoded) > 900_000:
        raise AssertionError(f"Raw page exceeded the response budget: {len(encoded)} bytes")
    face = summary["faces"][0]
    if not face["vertices_truncated"] or len(face["vertices"]) != min(count, 32_768):
        raise AssertionError("High-valence face was not bounded and marked truncated.")
    offsets = list(range(0, count, 256))
    returned = []
    for offset in offsets:
        page = mesh_face_vertices_info(obj.name, 0, offset, min(256, count - offset))
        page_bytes = len(json.dumps(page, separators=(",", ":"), allow_nan=False).encode("utf-8"))
        if page_bytes > 900_000 or len(page["vertices"]) > 256:
            raise AssertionError("Nested face-corner page exceeded its response budget.")
        returned.extend(page["vertices"])
    if len(returned) != count or returned != list(range(count)):
        raise AssertionError("Nested corner pagination did not reconstruct the face order.")
    return {"face_corners": count, "summary_page_bytes": len(encoded), "corner_pages": len(offsets),
            "max_corner_page_items": 256, "response_limit_bytes": 900_000}


def main():
    args = parse_args()
    if not 1 <= args.elements <= 5_000_000:
        raise SystemExit("--elements must be from 1 to 5,000,000")
    memory_before = peak_working_set_bytes()
    started = time.perf_counter()
    if args.case == "fixtures":
        results = run_small_fixtures(args)
        build_seconds = 0.0
    elif args.case == "pages":
        if args.elements < 3:
            raise SystemExit("--elements must be at least 3 for the paginated face fixture")
        results = [run_page_fixture(args.elements)]
        build_seconds = 0.0
    else:
        obj = build_fixture(args.case, args.elements)
        build_seconds = time.perf_counter() - started
        use_evaluated = args.case == "triangles"
        queued, state, timings = run_job(
            obj, args, include_evaluated=use_evaluated, cancel=args.case == "cancel"
        )
        results = [{"job": queued, "status": state["status"], "result": state.get("result"),
                    "error": state.get("error"), "timings": timings}]
        if args.case != "cancel" and state["status"] != "completed":
            raise SystemExit(f"Stress diagnostic failed: {state}")
        if args.case == "cancel" and state["status"] != "cancelled":
            raise SystemExit(f"Cancellation failed: {state}")
        expected = {
            "vertices": "vertices", "edges": "edges", "faces": "faces",
            "triangles": "evaluated_triangles",
        }.get(args.case)
        if expected and state["status"] == "completed":
            actual = state["result"][expected]
            if actual != args.elements:
                raise SystemExit(f"Expected {expected}={args.elements}, received {actual}")
    memory_after = peak_working_set_bytes()
    summary = {
        "blender_version": bpy.app.version_string,
        "case": args.case,
        "requested_elements": args.elements,
        "memory_budget_mib": args.memory_mib,
        "build_seconds": round(build_seconds, 4),
        "total_seconds": round(time.perf_counter() - started, 4),
        "peak_working_set_before_bytes": memory_before,
        "peak_working_set_after_bytes": memory_after,
        "peak_working_set_delta_bytes": max(0, memory_after - memory_before) if memory_before and memory_after else None,
        "results": results,
        "saved_blend": False,
    }
    print(json.dumps(summary, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
