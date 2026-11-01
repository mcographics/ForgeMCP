"""Isolated Blender 5.2+ runtime smoke for the conservative mesh repair path.

Run with:
  blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
    --python scripts/verify_blender_mesh_repair.py
"""

import sys
import time
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender-addon"))

from majestic_forge import ui_mesh_repair  # noqa: E402
from majestic_forge.geometry_capacity import GeometryLimits  # noqa: E402
from majestic_forge.mesh_repair import MeshRepairJobManager  # noqa: E402


def create_mesh(name, *, weighted=False):
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    mesh.from_pydata(
        [
            (0, 0, 0), (1, 0, 0), (2, 0, 0),  # collinear degenerate triangle
            (0, 1, 0), (1, 1, 0), (0, 2, 0),  # valid triangle
            (0, 0, 0),  # isolated vertex coincident with vertex zero
        ],
        [],
        [(0, 1, 2), (3, 4, 5)],
    )
    material = bpy.data.materials.new(f"{name}Material")
    mesh.materials.append(material)
    for polygon in mesh.polygons:
        polygon.material_index = 0
    uv_layer = mesh.uv_layers.new(name="RepairFixtureUV")
    for loop_index, loop in enumerate(uv_layer.data):
        loop.uv = (loop_index / 10.0, loop_index / 20.0)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if weighted:
        group = obj.vertex_groups.new(name="PreservedWeights")
        group.add([3], 1.0, "REPLACE")
    return obj


def create_box(name, *, inward=False, negative_scale=False, inconsistent_face=False):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    if inward:
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
    if inconsistent_face:
        bm.faces.ensure_lookup_table()
        bmesh.ops.reverse_faces(bm, faces=[bm.faces[0]])
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    bm.to_mesh(mesh)
    bm.free()
    material = bpy.data.materials.new(f"{name}Material")
    mesh.materials.append(material)
    uv_layer = mesh.uv_layers.new(name="OrientationFixtureUV")
    for loop in mesh.loops:
        uv_layer.data[loop.index].uv = (loop.index / 100.0, loop.vertex_index / 10.0)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if negative_scale:
        obj.scale.x = -1.0
        bpy.context.view_layer.update()
    return obj


def run_job(manager, name, *, mode="repair", timeout=30.0):
    started = manager.start(name, GeometryLimits(), mode=mode)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        manager.tick()
        status = manager.status(started["job_id"])
        if status["status"] in {"completed", "failed", "cancelled"}:
            # Keep the integration fixture within the production retention cap;
            # each returned report is asserted before its retained job is released.
            manager.jobs.pop(started["job_id"], None)
            if manager.last_job_id == started["job_id"]:
                manager.last_job_id = None
            return status
        time.sleep(0.01)
    raise AssertionError(f"repair job timed out: {manager.status(started['job_id'])}")


def main():
    if bpy.app.version < (5, 2, 0):
        raise AssertionError(f"Expected Blender 5.2+, got {bpy.app.version_string}")
    for cls in ui_mesh_repair.CLASSES:
        bpy.utils.register_class(cls)
    assert all(cls.is_registered for cls in ui_mesh_repair.CLASSES)
    manager = MeshRepairJobManager()
    source = create_mesh("RepairFixture")
    source_counts = (len(source.data.vertices), len(source.data.edges), len(source.data.polygons))
    source_valid_face_uvs = [
        tuple(source.data.uv_layers[0].data[index].uv)
        for index in source.data.polygons[1].loop_indices
    ]
    result = run_job(manager, source.name)
    assert result["status"] == "completed", result
    report = result["result"]
    assert report["status"] == "REVIEW REQUIRED", report
    candidate = bpy.data.objects.get("RepairFixture_REPAIRED")
    assert candidate is not None
    assert candidate.data is not source.data
    assert candidate.data.materials[0] is source.data.materials[0]
    assert (len(source.data.vertices), len(source.data.edges), len(source.data.polygons)) == source_counts
    assert report["operations"]["removed_degenerate_faces"] == 1
    assert report["operations"]["removed_isolated_vertices"] == 1, report
    assert report["before"]["coincident_vertex_candidates"] == 1
    assert len(candidate.data.polygons) == 1
    assert len(candidate.data.vertices) == 3
    candidate_uvs = [
        tuple(candidate.data.uv_layers[0].data[index].uv)
        for index in candidate.data.polygons[0].loop_indices
    ]
    assert candidate_uvs == source_valid_face_uvs
    assert report["surface_deviation"]["status"] == "NOT_RUN"

    weighted = create_mesh("WeightedFixture", weighted=True)
    armature_data = bpy.data.armatures.new("RepairFixtureArmatureData")
    armature = bpy.data.objects.new("RepairFixtureArmature", armature_data)
    bpy.context.scene.collection.objects.link(armature)
    modifier = weighted.modifiers.new("Skinning", "ARMATURE")
    modifier.object = armature
    weighted_counts = (len(weighted.data.vertices), len(weighted.data.edges), len(weighted.data.polygons))
    weighted_result = run_job(manager, weighted.name)
    assert weighted_result["status"] == "completed", weighted_result
    weighted_candidate = bpy.data.objects.get("WeightedFixture_REPAIRED")
    assert weighted_candidate is not None
    assert len(weighted_candidate.vertex_groups) == 1
    assert weighted_candidate.modifiers[0].object is armature
    assert (len(weighted_candidate.data.vertices), len(weighted_candidate.data.edges), len(weighted_candidate.data.polygons)) == weighted_counts
    assert weighted_result["result"]["operations"]["skipped"] == [
        {"operation": "topology_cleanup", "reason": "vertex_groups_present"}
    ]

    outward = create_box("OutwardOrientationFixture")
    outward_result = run_job(manager, outward.name, mode="analyze")
    assert outward_result["status"] == "completed", outward_result
    outward_report = outward_result["result"]
    assert outward_report["analysis_only"] is True
    assert outward_report["verification_results"]["source_modified"] is False
    assert outward_report["diagnostic_results"]["outward_orientation_components"] == 1
    assert outward_report["diagnostic_results"]["inward_orientation_components"] == 0
    assert outward_report["diagnostic_results"]["watertight_topology_candidate"] is True
    assert outward_report["verification_results"]["self_intersections"] == "NOT_RUN"
    assert bpy.data.objects.get("OutwardOrientationFixture_REPAIRED") is None

    inward = create_box("InwardOrientationFixture", inward=True)
    inward_report = run_job(manager, inward.name, mode="analyze")["result"]["diagnostic_results"]
    assert inward_report["inward_orientation_components"] == 1, inward_report
    assert inward_report["outward_orientation_components"] == 0, inward_report
    inward_normals = [tuple(poly.normal) for poly in inward.data.polygons]
    inward_repair = run_job(manager, inward.name)["result"]
    assert inward_repair["operations"]["reoriented_faces"] == 0
    assert inward_repair["operations"]["skipped"][-1] == {
        "operation": "closed_shell_orientation",
        "reason": "consistently_inward_shell_requires_review",
    }
    assert [tuple(poly.normal) for poly in inward.data.polygons] == inward_normals
    assert inward_repair["after"]["inward_orientation_components"] == 1

    inconsistent_closed = create_box(
        "InconsistentClosedWindingFixture", inconsistent_face=True
    )
    winding_analysis = run_job(manager, inconsistent_closed.name, mode="analyze")["result"]
    assert winding_analysis["diagnostic_results"]["inconsistent_winding_edges"] > 0
    assert winding_analysis["verification_results"]["closed_shell_vertex_fan_gate"] == "COMPLETED"
    winding_plan = next(
        item for item in winding_analysis["proposed_repairs"]
        if item["issue_category"] == "inconsistent_winding"
    )
    assert winding_plan["automatic_repair_permitted"] is True, winding_plan
    source_winding = [tuple(poly.normal) for poly in inconsistent_closed.data.polygons]
    source_winding_uvs = sorted(
        tuple(uv.uv) for uv in inconsistent_closed.data.uv_layers[0].data
    )
    winding_repair = run_job(manager, inconsistent_closed.name)["result"]
    assert winding_repair["operations"]["reoriented_faces"] == 6
    assert winding_repair["after"]["inconsistent_winding_edges"] == 0
    assert winding_repair["after"]["closed_winding_conflict_components"] == 0
    assert winding_repair["after"]["outward_orientation_components"] == 1
    assert [tuple(poly.normal) for poly in inconsistent_closed.data.polygons] == source_winding
    winding_candidate = bpy.data.objects.get("InconsistentClosedWindingFixture_REPAIRED")
    assert winding_candidate is not None
    assert winding_candidate.data.materials[0] is inconsistent_closed.data.materials[0]
    assert sorted(tuple(uv.uv) for uv in winding_candidate.data.uv_layers[0].data) == source_winding_uvs

    negative_winding = create_box(
        "NegativeTransformWindingFixture", negative_scale=True, inconsistent_face=True
    )
    negative_winding_repair = run_job(manager, negative_winding.name)["result"]
    assert negative_winding_repair["operations"]["reoriented_faces"] == 6
    assert negative_winding_repair["after"]["outward_orientation_components"] == 1
    assert negative_winding_repair["diagnostic_check_status"]["self_intersections"] == "NOT_RUN"

    negative_transform = create_box("NegativeTransformFixture", negative_scale=True)
    negative_report = run_job(manager, negative_transform.name, mode="analyze")["result"]["diagnostic_results"]
    assert negative_report["transform_orientation"] == "negative_determinant_reverses_world_orientation"
    assert negative_report["inward_orientation_components"] == 1
    negative_repair = run_job(manager, negative_transform.name)["result"]
    assert negative_repair["operations"]["reoriented_faces"] == 0
    assert negative_repair["after"]["inward_orientation_components"] == 1

    inconsistent_mesh = bpy.data.meshes.new("InconsistentWindingMesh")
    inconsistent_mesh.from_pydata(
        [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (2, 1, 0)],
        [], [(0, 1, 2, 3), (1, 2, 5, 4)],
    )
    inconsistent = bpy.data.objects.new("InconsistentWindingFixture", inconsistent_mesh)
    bpy.context.scene.collection.objects.link(inconsistent)
    winding_report = run_job(manager, inconsistent.name, mode="analyze")["result"]["diagnostic_results"]
    assert winding_report["inconsistent_winding_edges"] == 1, winding_report
    assert winding_report["orientation_ambiguous_components"] == 1

    duplicate_mesh = bpy.data.meshes.new("DuplicateFacesMesh")
    duplicate_mesh.from_pydata(
        [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2), (0, 1, 2)],
    )
    duplicate = bpy.data.objects.new("DuplicateFacesFixture", duplicate_mesh)
    bpy.context.scene.collection.objects.link(duplicate)
    duplicate_report = run_job(manager, duplicate.name, mode="analyze")["result"]["diagnostic_results"]
    assert duplicate_report["exact_duplicate_faces"] == 1, duplicate_report

    sliver_mesh = bpy.data.meshes.new("SliverTriangleMesh")
    sliver_mesh.from_pydata(
        [(0, 0, 0), (1, 0, 0), (2, 0.000001, 0)], [], [(0, 1, 2)],
    )
    sliver = bpy.data.objects.new("SliverTriangleFixture", sliver_mesh)
    bpy.context.scene.collection.objects.link(sliver)
    sliver_report = run_job(manager, sliver.name, mode="analyze")["result"]["diagnostic_results"]
    assert sliver_report["sliver_triangles"] == 1, sliver_report

    open_mesh = bpy.data.meshes.new("IntentionalOpenMesh")
    open_mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    open_surface = bpy.data.objects.new("IntentionalOpenFixture", open_mesh)
    bpy.context.scene.collection.objects.link(open_surface)
    open_report = run_job(manager, open_surface.name, mode="analyze")["result"]["diagnostic_results"]
    assert open_report["boundary_edges"] == 4
    assert open_report["inward_orientation_components"] == 0
    assert open_report["orientation_ambiguous_components"] == 1

    weighted_analysis = run_job(manager, weighted.name, mode="analyze")["result"]
    assert weighted_analysis["asset_dependencies"]["vertex_group_count"] == 1
    assert weighted_analysis["asset_dependencies"]["armature_modifiers"][0]["armature_object"] == armature.name
    assert weighted_analysis["skipped_repairs"]

    invalid_mesh = bpy.data.meshes.new("InvalidCoordinateMesh")
    invalid_mesh.from_pydata([(float("nan"), 0, 0)], [], [])
    invalid_object = bpy.data.objects.new("InvalidCoordinateFixture", invalid_mesh)
    bpy.context.scene.collection.objects.link(invalid_object)
    invalid_result = run_job(manager, invalid_object.name)
    assert invalid_result["status"] == "completed", invalid_result
    invalid_report = invalid_result["result"]
    assert invalid_report["before"]["non_finite_coordinates"] == 1
    assert invalid_report["operations"]["skipped"] == [
        {"operation": "topology_cleanup", "reason": "non_finite_coordinates_present"}
    ]

    queued = manager.start(source.name, GeometryLimits())
    manager.cancel(queued["job_id"], queued["job_id"])
    manager.tick()
    assert manager.status(queued["job_id"])["status"] == "cancelled"

    mid_analysis_source = create_mesh("CancelDuringAnalysisFixture")
    mid_analysis = manager.start(mid_analysis_source.name, GeometryLimits())
    manager.tick()
    manager.cancel(mid_analysis["job_id"], mid_analysis["job_id"])
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        manager.tick()
        mid_status = manager.status(mid_analysis["job_id"])
        if mid_status["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.01)
    assert manager.status(mid_analysis["job_id"])["status"] == "cancelled"
    assert bpy.data.objects.get("CancelDuringAnalysisFixture_REPAIRED") is None

    memory_source = create_mesh("MemoryPreflightFixture")
    memory_job = manager.start(memory_source.name, GeometryLimits(memory_mib=256))
    manager.tick()
    memory_status = manager.status(memory_job["job_id"])
    assert memory_status["status"] == "failed"
    assert memory_status["error"]["code"] == "repair_memory_limit"
    assert bpy.data.objects.get("MemoryPreflightFixture_REPAIRED") is None
    manager.close()
    assert bpy.data.objects.get("RepairFixture_REPAIRED") is not None
    for cls in reversed(ui_mesh_repair.CLASSES):
        bpy.utils.unregister_class(cls)
    print("BLENDER_MESH_REPAIR_RUNTIME=PASS")


main()
