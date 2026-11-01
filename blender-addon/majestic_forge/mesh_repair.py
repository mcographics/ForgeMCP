# SPDX-License-Identifier: MIT
"""Conservative, recoverable Blender mesh repair jobs.

The source object is never edited. Only an independent candidate copy is changed.
Topology cleanup and closed-shell reorientation are narrowly gated to static,
unrigged meshes whose geometry passes conservative preconditions.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
import uuid
from datetime import datetime, timezone

from .geometry_capacity import GeometryLimits, estimate_diagnostic_memory_mib
from .topology import (
    DIAGNOSTIC_JOB_RETENTION_SECONDS,
    MAX_DUPLICATE_DETECTION_VERTICES,
    MAX_MESH_CORNERS,
    MAX_RETAINED_DIAGNOSTIC_JOBS,
    MAX_SOURCE_TRIANGLES,
    TopologyError,
    _Cancelled,
    analyze_mesh_snapshot,
    capture_mesh_snapshot,
)

MAX_ACTIVE_REPAIR_JOBS = 1
REPAIR_LIMITATION_TEXT = (
    "This implementation does not validate self-intersections, duplicate or internal surfaces, "
    "hole intent, surface deviation, silhouette, animation deformation, or weight transfer. "
    "Those checks require visual or domain-specific review."
)
_DEGRADATION_KEYS = (
    "boundary_edges",
    "loose_edges",
    "non_manifold_edges",
    "overconnected_edges",
    "inconsistent_winding_edges",
    "zero_length_edges",
    "non_finite_coordinates",
    "boundary_loop_count",
    "boundary_chain_component_count",
    "boundary_branch_vertices",
    "disconnected_components",
    "invalid_normal_faces",
    "non_planar_faces",
    "exact_duplicate_faces",
    "duplicate_edges",
    "sliver_triangles",
    "degenerate_triangles",
    "inward_orientation_components",
    "closed_winding_conflict_components",
)


class MeshRepairError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def estimate_repair_memory_mib(
    *, vertices: int, edges: int, faces: int, corners: int, triangles: int = 0,
    duplicate_detection: bool = False,
) -> int:
    """Estimate snapshot, independent mesh copy, and temporary BMesh memory."""
    diagnostic = estimate_diagnostic_memory_mib(
        vertices=vertices, edges=edges, faces=faces, corners=corners,
        triangles=triangles, duplicate_detection=duplicate_detection,
    )
    mesh_copy = 36 * vertices + 24 * edges + 56 * faces + 16 * corners + 12 * triangles
    bmesh_working = 144 * vertices + 144 * edges + 192 * faces + 48 * corners
    safety = 128 * 1024 * 1024
    transient_mib = (mesh_copy + bmesh_working + safety + 1024 * 1024 - 1) // (1024 * 1024)
    return diagnostic + transient_mib


def _snapshot_fingerprint(snapshot: dict) -> str:
    digest = hashlib.sha256()
    for field in (
        "vertex_coordinates",
        "edge_vertices",
        "loop_vertices",
        "loop_edges",
        "polygon_starts",
        "polygon_totals",
        "polygon_areas",
        "polygon_normals",
        "polygon_materials",
        "polygon_smooth",
        "triangle_vertices",
        "triangle_polygons",
    ):
        values = snapshot[field]
        digest.update(memoryview(values).cast("B"))
    digest.update(repr(snapshot.get("object_matrix_world", ())).encode("ascii"))
    return digest.hexdigest()


def _snapshot_for(obj, limits: GeometryLimits) -> dict:
    return capture_mesh_snapshot(obj.data, obj, limits)


def _preflight_repair_memory(obj, limits: GeometryLimits) -> int:
    mesh = obj.data
    vertices = len(mesh.vertices)
    edges = len(mesh.edges)
    faces = len(mesh.polygons)
    corners = len(mesh.loops)
    try:
        limits.check_counts(vertices=vertices, edges=edges, faces=faces)
    except ValueError as error:
        raise MeshRepairError("geometry_capacity_exceeded", str(error)) from None
    if corners > MAX_MESH_CORNERS:
        raise MeshRepairError("geometry_capacity_exceeded", "Face corners exceed the 15,000,000 element safety limit.")
    mesh.calc_loop_triangles()
    triangles = len(mesh.loop_triangles)
    if triangles > MAX_SOURCE_TRIANGLES:
        raise MeshRepairError("geometry_capacity_exceeded", "Source triangles exceed the 5,000,000 repair safety limit.")
    estimated = estimate_repair_memory_mib(
        vertices=vertices, edges=edges, faces=faces, corners=corners, triangles=triangles,
        duplicate_detection=vertices <= MAX_DUPLICATE_DETECTION_VERTICES,
    )
    if estimated > limits.memory_mib:
        raise MeshRepairError(
            "repair_memory_limit",
            f"Estimated peak {estimated} MiB exceeds configured budget {limits.memory_mib} MiB.",
        )
    return estimated


def _asset_dependencies(obj) -> dict:
    """Capture compact Blender relationship and deformation metadata on the main thread."""
    mesh = obj.data
    animation = getattr(obj, "animation_data", None)
    modifiers = [
        {
            "name": modifier.name,
            "type": modifier.type,
            "enabled_in_viewport": bool(getattr(modifier, "show_viewport", True)),
            "enabled_in_render": bool(getattr(modifier, "show_render", True)),
            "armature_object": getattr(getattr(modifier, "object", None), "name", None),
        }
        for modifier in obj.modifiers
    ]
    shape_keys = getattr(mesh, "shape_keys", None)
    attributes = getattr(mesh, "attributes", ())
    return {
        "armature_modifiers": [item for item in modifiers if item["type"] == "ARMATURE"],
        "vertex_group_count": len(obj.vertex_groups),
        "vertex_group_names": [group.name for group in list(obj.vertex_groups)[:256]],
        "vertex_group_names_truncated": len(obj.vertex_groups) > 256,
        "shape_keys": {
            "present": shape_keys is not None,
            "names": [key.name for key in list(shape_keys.key_blocks)[:256]] if shape_keys else [],
            "names_truncated": bool(shape_keys and len(shape_keys.key_blocks) > 256),
        },
        "animation": {
            "present": animation is not None,
            "action": getattr(getattr(animation, "action", None), "name", None),
            "driver_count": len(animation.drivers) if animation else 0,
        },
        "modifiers": modifiers,
        "geometry_nodes_modifiers": [item["name"] for item in modifiers if item["type"] == "NODES"],
        "uv_layers": [layer.name for layer in mesh.uv_layers],
        "material_slots": [slot.name if slot else None for slot in mesh.materials],
        "custom_normals_present": bool(getattr(mesh, "has_custom_normals", False)),
        "attributes": [
            {
                "name": attribute.name,
                "domain": attribute.domain,
                "data_type": attribute.data_type,
                "length": len(attribute.data),
            }
            for attribute in list(attributes)[:256]
        ],
        "attributes_truncated": len(attributes) > 256,
        "parent_object": getattr(obj.parent, "name", None),
        "parent_type": obj.parent_type,
        "object_constraints": [
            {"name": constraint.name, "type": constraint.type}
            for constraint in list(obj.constraints)[:128]
        ],
        "object_constraints_truncated": len(obj.constraints) > 128,
    }


def _static_mesh_reason(obj) -> str | None:
    if getattr(obj.data, "shape_keys", None) is not None:
        return "shape_keys_present"
    if len(getattr(obj, "vertex_groups", ())) > 0:
        return "vertex_groups_present"
    if len(getattr(obj, "modifiers", ())) > 0:
        return "modifiers_present"
    animation = getattr(obj, "animation_data", None)
    if animation is not None:
        return "animation_data_present"
    return None


def _remove_candidate(candidate) -> None:
    import bpy

    if candidate is None or candidate.name not in bpy.data.objects:
        return
    mesh = candidate.data if candidate.type == "MESH" else None
    bpy.data.objects.remove(candidate, do_unlink=True)
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _make_candidate(source, scene):
    import bpy

    candidate_name = f"{source.name}_REPAIRED"
    if bpy.data.objects.get(candidate_name) is not None:
        raise MeshRepairError(
            "repair_copy_exists",
            f"A protected candidate named {candidate_name!r} already exists; it was not replaced.",
        )
    candidate = source.copy()
    try:
        candidate.data = source.data.copy()
        candidate.name = candidate_name
        candidate.data.name = f"{source.data.name}_REPAIRED"
        collections = list(source.users_collection) or [scene.collection]
        for collection in collections:
            collection.objects.link(candidate)
    except Exception:
        _remove_candidate(candidate)
        raise
    return candidate


def _cleanup_candidate(candidate) -> dict:
    import bmesh

    bm = bmesh.new()
    try:
        bm.from_mesh(candidate.data)
        bm.verts.ensure_lookup_table()
        bm.verts.index_update()
        original_wire_edges = {
            tuple(sorted((edge.verts[0].index, edge.verts[1].index)))
            for edge in bm.edges if not edge.link_faces
        }
        if bm.verts:
            minimum = [math.inf, math.inf, math.inf]
            maximum = [-math.inf, -math.inf, -math.inf]
            for vertex in bm.verts:
                for axis in range(3):
                    value = float(vertex.co[axis])
                    minimum[axis] = min(minimum[axis], value)
                    maximum[axis] = max(maximum[axis], value)
            diagonal_squared = sum(
                (maximum[axis] - minimum[axis]) ** 2 for axis in range(3)
            )
        else:
            diagonal_squared = 0.0
        area_tolerance = max(diagonal_squared * 1e-12, 1e-30)
        degenerate = [
            face for face in bm.faces
            if len(face.verts) < 3 or not math.isfinite(face.calc_area())
            or face.calc_area() <= area_tolerance
        ]
        if degenerate:
            bmesh.ops.delete(bm, geom=degenerate, context="FACES_ONLY")
        orphaned = [
            edge for edge in bm.edges
            if not edge.link_faces
            and tuple(sorted((edge.verts[0].index, edge.verts[1].index))) not in original_wire_edges
        ]
        if orphaned:
            bmesh.ops.delete(bm, geom=orphaned, context="EDGES")
        isolated = [vertex for vertex in bm.verts if not vertex.link_edges]
        if isolated:
            bmesh.ops.delete(bm, geom=isolated, context="VERTS")
        bm.to_mesh(candidate.data)
        candidate.data.update()
        return {
            "removed_degenerate_faces": len(degenerate),
            "removed_orphaned_edges": len(orphaned),
            "removed_isolated_vertices": len(isolated),
            "area_tolerance": area_tolerance,
        }
    finally:
        bm.free()


def _closed_shell_orientation_reason(
    report: dict,
    obj=None,
    asset_dependencies: dict | None = None,
) -> str | None:
    """Return a reason when topology evidence is insufficient for shell reorientation."""
    if not (report.get("inconsistent_winding_edges", 0)
            or report.get("inward_orientation_components", 0)):
        return "no_closed_shell_orientation_issue"
    if not report.get("inconsistent_winding_edges", 0):
        return "consistently_inward_shell_requires_review"
    if report.get("non_finite_coordinates", 0):
        return "non_finite_coordinates_present"
    if report.get("components") != 1 or report.get("closed_manifold_components") != 1:
        return "requires_one_closed_manifold_component"
    if (report.get("boundary_edges", 0) or report.get("non_manifold_edges", 0)
            or report.get("loose_edges", 0) or report.get("loose_vertices", 0)):
        return "boundary_or_loose_geometry_present"
    if (report.get("degenerate_faces", 0) or report.get("zero_length_edges", 0)
            or report.get("invalid_normal_faces", 0)):
        return "degenerate_or_invalid_geometry_present"
    if report.get("exact_duplicate_faces", 0):
        return "duplicate_faces_require_review"
    if report.get("duplicate_face_scan_status") != "completed":
        return "duplicate_face_scan_incomplete"
    if report.get("duplicate_edges", 0):
        return "duplicate_edges_require_review"
    if report.get("duplicate_edge_scan_status") != "completed":
        return "duplicate_edge_scan_incomplete"
    if report.get("near_duplicate_vertex_candidates", 0):
        return "near_duplicate_vertices_require_review"
    if report.get("near_duplicate_vertex_scan_status") != "completed_scale_aware_candidate_scan":
        return "near_duplicate_vertex_scan_incomplete"
    if asset_dependencies and asset_dependencies.get("custom_normals_present"):
        return "custom_normals_require_review"
    determinant = report.get("object_matrix_determinant")
    if not isinstance(determinant, (int, float)) or not math.isfinite(determinant) or abs(determinant) <= 1e-12:
        return "singular_or_invalid_object_transform"
    if obj is not None:
        import bmesh

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            if any(vertex.link_faces and not vertex.is_manifold for vertex in bm.verts):
                return "non_manifold_vertex_fan_detected"
        finally:
            bm.free()
    return None


def _reorient_closed_shell(candidate, determinant: float) -> dict:
    """Recalculate one verified closed shell and orient it outward in world space."""
    import bmesh

    bm = bmesh.new()
    try:
        bm.from_mesh(candidate.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        if not bm.faces:
            return {"reoriented_faces": 0, "reason": "candidate_has_no_faces"}
        if any(not vertex.is_manifold for vertex in bm.verts if vertex.link_faces):
            return {"reoriented_faces": 0, "reason": "non_manifold_vertex_fan"}
        if any(not edge.is_manifold for edge in bm.edges if edge.link_faces):
            return {"reoriented_faces": 0, "reason": "non_manifold_edge_detected"}
        face_count = len(bm.faces)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        if determinant < 0.0:
            bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
        bm.to_mesh(candidate.data)
        candidate.data.update()
        return {
            "reoriented_faces": face_count,
            "method": "bmesh_recalc_face_normals",
            "world_orientation": "outward",
            "object_matrix_determinant": determinant,
        }
    finally:
        bm.free()


def _make_issues(
    report: dict,
    *,
    automatic_repair_permitted: bool = False,
    orientation_repair_permitted: bool = False,
) -> list[dict]:
    issues = []
    findings = (
        ("degenerate_faces", "degenerate_geometry", "high", 0.99, "degenerate_face_sample",
         "Degenerate polygons are detected from polygon area and loop validity."),
        ("loose_vertices", "isolated_vertices", "medium", 0.99, "loose_vertex_sample",
         "Unreferenced vertices are safe to remove only on the static working copy."),
        ("boundary_edges", "open_boundaries", "review", 0.72, "boundary_edge_sample",
         "May be intentional openings, mechanical seams, or missing surface geometry."),
        ("loose_edges", "wire_edges", "review", 0.95, "wire_edge_sample",
         "Wire edges are reported and preserved because they may be intentional guides."),
        ("overconnected_edges", "non_manifold_connections", "high", 0.95, "overconnected_edge_sample",
         "Edges used by more than two faces need region-level inspection."),
        ("inconsistent_winding_edges", "inconsistent_winding", "high", 0.85,
         "inconsistent_winding_edge_sample", "Adjacent faces use the shared edge in the same direction."),
        ("zero_length_edges", "zero_length_edges", "high", 0.99,
         "zero_length_edge_sample", "Edge length is below a scale-relative tolerance; it is preserved for review."),
        ("non_finite_coordinates", "invalid_coordinates", "critical", 1.0,
         "non_finite_coordinate_sample", "Non-finite coordinates cannot be reconstructed safely and block topology cleanup."),
        ("invalid_normal_faces", "invalid_normals", "high", 0.99,
         "invalid_normal_face_sample", "Review invalid face normals; recompute only after surface orientation is understood."),
        ("exact_duplicate_faces", "exact_duplicate_faces", "review", 0.65,
         "duplicate_face_sample", "Exact duplicate vertex sets are candidates; inspect double-sided and internal-surface intent."),
        ("duplicate_edges", "duplicate_edges", "high", 0.95,
         "duplicate_edge_sample", "Duplicate endpoint pairs are topology defects; removal remains review-only."),
        ("sliver_triangles", "sliver_triangles", "review", 0.75,
         "sliver_face_candidates", "Low-quality tessellated triangles can be expected on n-gons; inspect the source faces."),
        ("degenerate_triangles", "degenerate_triangles", "high", 0.99,
         "degenerate_triangle_sample", "Review zero-area tessellation triangles and their source polygons."),
        ("non_planar_faces", "non_planar_faces", "review", 0.65,
         "non_planar_face_sample", "Non-planarity may be intentional on a polygon; inspect its tessellation and shading."),
        ("inward_orientation_components", "inward_closed_components", "review", 0.75,
         "inward_component_sample_roots", "Closed orientable components have inward world-space winding; nested shells may be intentional."),
        ("orientation_ambiguous_components", "ambiguous_component_orientation", "review", 0.6,
         "ambiguous_component_sample_roots", "Open, non-manifold, conflicting, singular, or near-zero-volume components have no reliable inside/outside classification."),
        ("near_duplicate_vertex_candidates", "near_duplicate_vertices", "review", 0.5,
         "near_duplicate_vertex_sample_pairs", "Scale-relative nearby vertex pairs are candidates only; automatic welding is disabled."),
    )
    for key, category, severity, confidence, sample_key, recommendation in findings:
        count = report.get(key, 0)
        if count:
            issues.append({
                "category": category,
                "severity": severity,
                "confidence": confidence,
                "count": count,
                "region": report.get("name", "mesh"),
                "sample_indices": report.get(sample_key, []),
                "recommended_action": recommendation,
            })
    if report.get("disconnected_components", 0) > 1:
        issues.append({
            "category": "disconnected_components",
            "severity": "review",
            "confidence": 0.55,
            "count": report["disconnected_components"],
            "region": report.get("name", "mesh"),
            "sample_indices": [
                item["root_vertex"] for item in report.get("largest_components", [])
            ],
            "recommended_action": "Review component intent; disconnected mechanical parts may be intentional.",
        })
    if report.get("boundary_loop_count", 0):
        issues.append({
            "category": "boundary_loops",
            "severity": "review",
            "confidence": 0.8,
            "count": report["boundary_loop_count"],
            "region": report.get("name", "mesh"),
            "sample_indices": report.get("boundary_loop_root_sample", []),
            "recommended_action": "Inspect each closed boundary loop; openings may be intentional.",
        })
    if report.get("boundary_chain_component_count", 0):
        issues.append({
            "category": "open_boundary_chains",
            "severity": "review",
            "confidence": 0.7,
            "count": report["boundary_chain_component_count"],
            "region": report.get("name", "mesh"),
            "sample_indices": report.get("boundary_chain_root_sample", []),
            "recommended_action": "Review connected boundary chains; no automatic bridge or fill is attempted.",
        })
    if report.get("boundary_branch_vertices", 0):
        issues.append({
            "category": "boundary_branch_vertices",
            "severity": "high",
            "confidence": 0.95,
            "count": report["boundary_branch_vertices"],
            "region": report.get("name", "mesh"),
            "sample_indices": report.get("boundary_branch_vertex_sample", []),
            "recommended_action": "Inspect boundary junctions with more than two incident boundary edges.",
        })
    if report.get("coincident_vertex_candidates"):
        issues.append({
            "category": "coincident_vertex_candidates",
            "severity": "review",
            "confidence": 0.3,
            "count": report["coincident_vertex_candidates"],
            "region": report.get("name", "mesh"),
            "recommended_action": "Inspect candidate pairs; automatic welding is disabled.",
        })
    element_types = {
        "degenerate_geometry": "face",
        "isolated_vertices": "vertex",
        "open_boundaries": "edge",
        "wire_edges": "edge",
        "non_manifold_connections": "edge",
        "inconsistent_winding": "edge",
        "zero_length_edges": "edge",
        "invalid_coordinates": "vertex",
        "invalid_normals": "face",
        "exact_duplicate_faces": "face",
        "duplicate_edges": "edge",
        "sliver_triangles": "face",
        "degenerate_triangles": "triangle",
        "inward_closed_components": "component_root_vertex",
        "ambiguous_component_orientation": "component_root_vertex",
        "disconnected_components": "component_root_vertex",
        "boundary_loops": "component_root_vertex",
        "open_boundary_chains": "component_root_vertex",
        "boundary_branch_vertices": "vertex",
        "coincident_vertex_candidates": "vertex",
        "near_duplicate_vertices": "vertex",
    }
    automatically_supported = {"degenerate_geometry", "isolated_vertices"}
    if orientation_repair_permitted:
        automatically_supported.update({"inconsistent_winding", "inward_closed_components"})
    for issue in issues:
        category = issue["category"]
        issue["affected_object"] = report.get("name", "mesh")
        issue["element_type"] = element_types.get(category, "unknown")
        if category == "near_duplicate_vertices":
            issue["element_indices"] = sorted({
                index for pair in issue.get("sample_indices", []) for index in pair
            })
        else:
            issue["element_indices"] = list(issue.get("sample_indices", []))
        issue["component_id"] = None
        issue["classification"] = (
            "confirmed_defect" if issue["confidence"] >= 0.95 and issue["severity"] in {"high", "critical"}
            else "likely_defect" if issue["confidence"] >= 0.8 and issue["severity"] == "high"
            else "ambiguous"
        )
        issue["proposed_repair"] = issue["recommended_action"]
        issue["expected_risks"] = (
            "Topology edits may affect UVs, material boundaries, modifier results, or deformation."
            if category in automatically_supported
            else "Changing this geometry may remove intentional mechanical or internal structure."
        )
        issue["automatic_repair_permitted"] = (
            automatic_repair_permitted and category in automatically_supported
        )
    return issues


def _counts(report: dict) -> dict:
    return {
        "vertices": report.get("vertices", 0),
        "edges": report.get("edges", 0),
        "faces": report.get("faces", 0),
        "triangles": report.get("triangles", 0),
        "boundary_edges": report.get("boundary_edges", 0),
        "boundary_loop_count": report.get("boundary_loop_count", 0),
        "boundary_chain_component_count": report.get("boundary_chain_component_count", 0),
        "boundary_branch_vertices": report.get("boundary_branch_vertices", 0),
        "loose_edges": report.get("loose_edges", 0),
        "loose_vertices": report.get("loose_vertices", 0),
        "zero_length_edges": report.get("zero_length_edges", 0),
        "non_finite_coordinates": report.get("non_finite_coordinates", 0),
        "non_manifold_edges": report.get("non_manifold_edges", 0),
        "coincident_vertex_candidates": report.get("coincident_vertex_candidates"),
        "near_duplicate_vertex_candidates": report.get("near_duplicate_vertex_candidates"),
        "overconnected_edges": report.get("overconnected_edges", 0),
        "inconsistent_winding_edges": report.get("inconsistent_winding_edges", 0),
        "degenerate_faces": report.get("degenerate_faces", 0),
        "non_planar_faces": report.get("non_planar_faces", 0),
        "invalid_normal_faces": report.get("invalid_normal_faces", 0),
        "exact_duplicate_faces": report.get("exact_duplicate_faces", 0),
        "duplicate_edges": report.get("duplicate_edges", 0),
        "sliver_triangles": report.get("sliver_triangles", 0),
        "degenerate_triangles": report.get("degenerate_triangles", 0),
        "inward_orientation_components": report.get("inward_orientation_components", 0),
        "outward_orientation_components": report.get("outward_orientation_components", 0),
        "orientation_ambiguous_components": report.get("orientation_ambiguous_components", 0),
        "closed_winding_conflict_components": report.get("closed_winding_conflict_components", 0),
        "closed_manifold_components": report.get("closed_manifold_components", 0),
        "disconnected_components": report.get("disconnected_components", 0),
    }


def _build_result(job: dict, after: dict) -> dict:
    before = job["before"]
    before_counts = _counts(before)
    after_counts = _counts(after)
    operations = dict(job["operations"])
    operations["geometry_removed"] = {
        key: max(0, before_counts[key] - after_counts[key])
        for key in ("vertices", "edges", "faces", "triangles")
    }
    operations["geometry_added"] = {key: 0 for key in ("vertices", "edges", "faces", "triangles")}
    operations["geometry_welded"] = 0
    operations["geometry_reconstructed"] = 0
    degraded = [key for key in _DEGRADATION_KEYS if after_counts[key] > before_counts[key]]
    if after_counts["triangles"] > before_counts["triangles"]:
        degraded.append("triangles")
    if degraded:
        return {
            "status": "FAILED",
            "outcome": "FAILED",
            "accepted": False,
            "rollback": "candidate_removed",
            "reason": "Post-repair validation found a regression in: " + ", ".join(degraded),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "source_object": job["name"],
            "forgemcp_version": job["forgemcp_version"],
            "blender_version": job["blender_version"],
            "asset_dependencies": job.get("asset_dependencies", {}),
            "before": before_counts,
            "after": after_counts,
            "operations": operations,
            "unresolved_issues": _make_issues(after),
            "diagnostic_results": {"before": before, "after": after},
            "source_modified": False,
            "limitations": [REPAIR_LIMITATION_TEXT],
        }
    if operations.get("reoriented_faces"):
        orientation_failed = (
            after_counts["inconsistent_winding_edges"] > 0
            or after_counts["closed_winding_conflict_components"] > 0
            or after_counts["inward_orientation_components"] > 0
            or after.get("outward_orientation_components") != 1
        )
        if orientation_failed:
            return {
                "status": "FAILED",
                "outcome": "FAILED",
                "accepted": False,
                "rollback": "candidate_removed",
                "reason": "Post-repair validation did not confirm one consistently wound outward shell.",
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "source_object": job["name"],
                "forgemcp_version": job["forgemcp_version"],
                "blender_version": job["blender_version"],
                "asset_dependencies": job.get("asset_dependencies", {}),
                "before": before_counts,
                "after": after_counts,
                "operations": operations,
                "unresolved_issues": _make_issues(after),
                "diagnostic_results": {"before": before, "after": after},
                "source_modified": False,
                "limitations": [REPAIR_LIMITATION_TEXT],
            }
    cleanup_safe = not any(
        skipped.get("operation") == "topology_cleanup"
        for skipped in job["operations"].get("skipped", [])
    )
    before_issues = _make_issues(
        before,
        automatic_repair_permitted=cleanup_safe,
        orientation_repair_permitted=job.get("orientation_repair_permitted", False),
    )
    unresolved_issues = _make_issues(after)
    unresolved_checks = [
        "coincident_or_overlapping_surfaces",
        "internal_surface_intent",
        "self_intersections",
        "hole_reconstruction_intent",
        "t_junctions_and_unwelded_seams",
        "surface_deviation_and_silhouette",
        "rigged_deformation_across_animation_frames",
    ]
    if after["duplicate_detection_status"] != "completed_candidate_scan":
        unresolved_checks.append("coincident_vertex_candidate_scan")
    if after.get("near_duplicate_vertex_scan_status") not in {
        "completed_scale_aware_candidate_scan", "not_requested"
    }:
        unresolved_checks.append("near_duplicate_vertex_scan_incomplete")
    if after.get("duplicate_face_scan_status") != "completed":
        unresolved_checks.append("duplicate_face_scan_incomplete")
    if after.get("duplicate_edge_scan_status") != "completed":
        unresolved_checks.append("duplicate_edge_scan_incomplete")
    geometry_removed = sum(operations["geometry_removed"].values())
    repair_performed = bool(geometry_removed or operations.get("reoriented_faces", 0))
    unresolved_findings = bool(unresolved_issues or unresolved_checks)
    outcome = (
        "PARTIALLY_REPAIRED" if repair_performed and unresolved_findings
        else "REPAIRED" if repair_performed
        else "REVIEW_REQUIRED" if unresolved_findings
        else "NO_REPAIR_NEEDED"
    )
    proposed_repairs = [
        {
            "issue_category": issue["category"],
            "action": issue["proposed_repair"],
            "automatic_repair_permitted": issue["automatic_repair_permitted"],
            "risk": issue["expected_risks"],
        }
        for issue in before_issues
    ]
    return {
        "status": "REVIEW REQUIRED",
        "outcome": outcome,
        "accepted": True,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source_object": job["name"],
        "working_copy": job["candidate"].name,
        "blender_version": job["blender_version"],
        "forgemcp_version": job["forgemcp_version"],
        "asset_dependencies": job.get("asset_dependencies", {}),
        "before": before_counts,
        "after": after_counts,
        "before_issues": before_issues,
        "unresolved_issues": unresolved_issues,
        "proposed_repairs": proposed_repairs,
        "executed_repairs": dict(job["operations"]),
        "source_modified": False,
        "diagnostic_results": {"before": before, "after": after},
        "operations": operations,
        "rigging_animation_validation": {
            "status": "NOT_RUN",
            "reason": "Representative deformation frames, weight transfer, and skinning quality were not evaluated.",
        },
        "surface_deviation": {"status": "NOT_RUN"},
        "self_intersection_check": {"status": "NOT_RUN"},
        "diagnostic_check_status": {
            "source_topology": "COMPLETED",
            "self_intersections": "NOT_RUN",
            "overlapping_surfaces": "NOT_RUN",
            "internal_surface_intent": "NOT_RUN",
            "t_junctions_and_unwelded_seams": "NOT_RUN",
            "hole_reconstruction_intent": "NOT_RUN",
            "surface_deviation": "NOT_RUN",
            "animation_deformation": "NOT_RUN",
            "closed_shell_vertex_fan_gate": (
                "COMPLETED" if job.get("orientation_repair_permitted")
                or any(
                    skipped.get("reason") == "non_manifold_vertex_fan_detected"
                    for skipped in job["operations"].get("skipped", [])
                ) else "NOT_RUN"
            ),
        },
        "unresolved_checks": unresolved_checks,
        "duplicate_detection_status": after["duplicate_detection_status"],
        "execution_seconds": round(time.monotonic() - job["started"], 3),
        "estimated_peak_memory_mib": job["estimated_memory_mib"],
        "limitations": [REPAIR_LIMITATION_TEXT],
        "summary": (
            f"Created {job['candidate'].name} as an independent copy. "
            f"Removed {job['operations']['removed_degenerate_faces']} degenerate faces and "
            f"{job['operations']['removed_isolated_vertices']} isolated vertices and "
            f"reoriented {job['operations'].get('reoriented_faces', 0)} shell faces where safe. "
            "Review unresolved geometry and deformation before using the candidate."
        ),
    }


def _build_analysis_result(job: dict) -> dict:
    report = job["before"]
    cleanup_reason = "static mesh with no deformation dependencies"
    if job["asset_dependencies"]["modifiers"] or job["asset_dependencies"]["vertex_group_count"]:
        cleanup_reason = "mesh has modifiers or vertex groups; topology edits are held for review"
    if job["asset_dependencies"]["shape_keys"]["present"] or job["asset_dependencies"]["animation"]["present"]:
        cleanup_reason = "mesh has shape keys or animation data; topology edits are held for review"
    cleanup_permitted = cleanup_reason == "static mesh with no deformation dependencies"
    orientation_reason = _closed_shell_orientation_reason(
        report, job.get("object"), job["asset_dependencies"]
    )
    orientation_permitted = cleanup_permitted and orientation_reason is None
    issues = _make_issues(
        report,
        automatic_repair_permitted=cleanup_permitted,
        orientation_repair_permitted=orientation_permitted,
    )
    final_status = "REVIEW_REQUIRED" if issues else "NO_REPAIR_NEEDED"
    unresolved_checks = [
        "coincident_or_overlapping_surfaces",
        "internal_surface_intent",
        "self_intersections",
        "hole_reconstruction_intent",
        "t_junctions_and_unwelded_seams",
        "surface_deviation_and_silhouette",
        "animation_deformation_across_representative_frames",
    ]
    if report.get("duplicate_detection_status") != "completed_candidate_scan":
        unresolved_checks.append("coincident_vertex_candidate_scan")
    if report.get("near_duplicate_vertex_scan_status") != "completed_scale_aware_candidate_scan":
        unresolved_checks.append("near_duplicate_vertex_scan_incomplete")
    if report.get("duplicate_face_scan_status") != "completed":
        unresolved_checks.append("duplicate_face_scan_incomplete")
    if report.get("duplicate_edge_scan_status") != "completed":
        unresolved_checks.append("duplicate_edge_scan_incomplete")
    if unresolved_checks:
        final_status = "REVIEW_REQUIRED"
    classification_counts = {
        classification: sum(issue["classification"] == classification for issue in issues)
        for classification in ("confirmed_defect", "likely_defect", "ambiguous")
    }
    classification_counts["valid_geometry_within_completed_checks"] = int(not issues)
    repair_plan = []
    for issue in issues:
        permitted = issue["automatic_repair_permitted"]
        repair_plan.append({
            "issue_category": issue["category"],
            "action": issue["proposed_repair"],
            "automatic_repair_permitted": permitted,
            "risk": issue["expected_risks"],
            "classification": issue["classification"],
        })
    return {
        "status": final_status,
        "source_object": job["name"],
        "blender_version": job["blender_version"],
        "forgemcp_version": job["forgemcp_version"],
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "analysis_only": True,
        "mesh_statistics": _counts(report),
        "asset_dependencies": job["asset_dependencies"],
        "diagnostic_results": report,
        "classification_summary": classification_counts,
        "confirmed_defects": [issue for issue in issues if issue["classification"] == "confirmed_defect"],
        "ambiguous_findings": [issue for issue in issues if issue["classification"] == "ambiguous"],
        "proposed_repairs": repair_plan,
        "orientation_repair_gate": {
            "automatic_repair_permitted": orientation_permitted,
            "reason": (
                orientation_reason
                if orientation_reason is not None
                else cleanup_reason
                if not cleanup_permitted
                else "one closed manifold component and static asset dependencies verified"
            ),
        },
        "executed_repairs": [],
        "skipped_repairs": [
            {"reason": cleanup_reason, "operation": "topology_cleanup"}
        ] if cleanup_reason != "static mesh with no deformation dependencies" else [],
        "verification_results": {
            "source_modified": False,
            "source_topology": "COMPLETED",
            "closed_shell_vertex_fan_gate": (
                "COMPLETED" if orientation_reason is None
                or orientation_reason == "non_manifold_vertex_fan_detected"
                else "NOT_RUN"
            ),
            "self_intersections": "NOT_RUN",
            "overlapping_surfaces": "NOT_RUN",
            "internal_surface_intent": "NOT_RUN",
            "t_junctions_and_unwelded_seams": "NOT_RUN",
            "hole_reconstruction_intent": "NOT_RUN",
            "surface_deviation": "NOT_RUN",
            "animation_deformation": "NOT_RUN",
            "topology_diagnostics": "COMPLETED",
        },
        "remaining_defects": issues,
        "unresolved_checks": unresolved_checks,
        "summary": (
            f"Analysis completed for {job['name']}: {len(issues)} known issue categories found. "
            "No geometry was changed; unsupported geometric and deformation checks remain NOT_RUN."
        ),
        "limitations": [REPAIR_LIMITATION_TEXT],
    }


class MeshRepairJobManager:
    """Main-thread Blender copy/repair stages plus worker-thread topology analysis."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.active_job_id: str | None = None
        self.last_job_id: str | None = None
        self.lock = threading.RLock()

    def start(self, name: str, limits: GeometryLimits, *, mode: str = "repair") -> dict:
        import bpy

        if not isinstance(name, str) or not 1 <= len(name) <= 256:
            raise MeshRepairError("invalid_arguments", "Expected an exact mesh object name.")
        if mode not in {"analyze", "repair"}:
            raise MeshRepairError("invalid_arguments", "Mode must be 'analyze' or 'repair'.")
        with self.lock:
            self._expire()
            if self.active_job_id is not None:
                active = self.jobs.get(self.active_job_id)
                if active and active["status"] in {"queued", "running", "cancelling"}:
                    raise MeshRepairError("repair_busy", "A mesh repair job is already active for this Blender session.")
            if len(self.jobs) >= MAX_RETAINED_DIAGNOSTIC_JOBS:
                raise MeshRepairError("repair_retention_limit", "Wait for retained repair jobs to expire before starting another.")
            scene = bpy.context.scene
            obj = scene.objects.get(name) if scene else None
            if obj is None or obj.type != "MESH":
                raise MeshRepairError("mesh_not_found", "Mesh was not found in the active scene.")
            if bpy.context.mode != "OBJECT" or obj.mode == "EDIT":
                raise MeshRepairError("invalid_context", "Mesh repair requires Object mode.")
            job_id = uuid.uuid4().hex
            from . import ADDON_VERSION

            job = {
                "job_id": job_id,
                "name": name,
                "scene": scene,
                "scene_pointer": scene.as_pointer(),
                "object": obj,
                "object_pointer": obj.as_pointer(),
                "mesh_pointer": obj.data.as_pointer(),
                "mode": mode,
                "limits": limits,
                "asset_dependencies": _asset_dependencies(obj),
                "status": "queued",
                "phase": "queued",
                "progress": 0.0,
                "cancel_event": threading.Event(),
                "thread": None,
                "worker_done": threading.Event(),
                "worker_result": None,
                "worker_error": None,
                "worker_role": None,
                "source_fingerprint": None,
                "duplicate_scan_enabled": False,
                "before": None,
                "candidate": None,
                "operations": {
                    "removed_degenerate_faces": 0,
                    "removed_orphaned_edges": 0,
                    "removed_isolated_vertices": 0,
                    "reoriented_faces": 0,
                    "skipped": [],
                },
                "orientation_repair_permitted": False,
                "estimated_memory_mib": None,
                "blender_version": bpy.app.version_string,
                "forgemcp_version": ADDON_VERSION,
                "started": time.monotonic(),
                "updated": time.monotonic(),
                "completed": None,
                "result": None,
                "error": None,
            }
            self.jobs[job_id] = job
            self.active_job_id = job_id
            self.last_job_id = job_id
            return {"job_id": job_id, "name": name, "mode": mode, "status": "queued", "progress": 0.0}

    def tick(self) -> None:
        with self.lock:
            self._expire()
            job = self.jobs.get(self.active_job_id) if self.active_job_id else None
        if job is None:
            return
        if job["cancel_event"].is_set():
            thread = job.get("thread")
            if thread is not None and thread.is_alive():
                return
            _remove_candidate(job.get("candidate"))
            job["candidate"] = None
            self._finish(job, "cancelled")
            return
        try:
            if job["phase"] == "queued":
                self._check_source(job)
                job["status"] = "running"
                job["phase"] = "capturing_source_diagnostics"
                if job["mode"] == "repair":
                    job["estimated_memory_mib"] = _preflight_repair_memory(
                        job["object"], job["limits"]
                    )
                job["duplicate_scan_enabled"] = (
                    len(job["object"].data.vertices) <= MAX_DUPLICATE_DETECTION_VERTICES
                )
                snapshot = _snapshot_for(job["object"], job["limits"])
                job["estimated_memory_mib"] = max(
                    job["estimated_memory_mib"] or 0,
                    snapshot["estimated_working_memory_mib"],
                )
                job["source_fingerprint"] = _snapshot_fingerprint(snapshot)
                self._analyze(
                    job, snapshot, "before", 0.0, 0.42,
                    include_duplicate_detection=job["duplicate_scan_enabled"],
                )
                job["phase"] = "analyzing_before"
            elif job["phase"] == "analyzing_before" and job["worker_done"].is_set():
                self._take_analysis(job, "before")
                if job["cancel_event"].is_set():
                    return
                if job["mode"] == "analyze":
                    self._check_source(job)
                    current_snapshot = _snapshot_for(job["object"], job["limits"])
                    fingerprint = _snapshot_fingerprint(current_snapshot)
                    del current_snapshot
                    if fingerprint != job["source_fingerprint"]:
                        raise MeshRepairError(
                            "source_changed",
                            "Source mesh or object transform changed during analysis; report was discarded.",
                        )
                    job["result"] = _build_analysis_result(job)
                    self._finish(job, "completed")
                    return
                job["phase"] = "repairing_working_copy"
                job["progress"] = 0.45
            elif job["phase"] == "repairing_working_copy":
                self._check_source(job)
                source_snapshot = _snapshot_for(job["object"], job["limits"])
                fingerprint = _snapshot_fingerprint(source_snapshot)
                del source_snapshot
                if fingerprint != job["source_fingerprint"]:
                    raise MeshRepairError("source_changed", "Source mesh changed during analysis; no candidate was created.")
                job["candidate"] = _make_candidate(job["object"], job["scene"])
                skip_reason = (
                    "non_finite_coordinates_present"
                    if job["before"]["non_finite_coordinates"]
                    else _static_mesh_reason(job["object"])
                )
                if skip_reason:
                    job["operations"]["skipped"].append({
                        "operation": "topology_cleanup",
                        "reason": skip_reason,
                    })
                else:
                    job["operations"].update(_cleanup_candidate(job["candidate"]))
                    orientation_reason = _closed_shell_orientation_reason(
                        job["before"], job["object"], job["asset_dependencies"]
                    )
                    job["orientation_repair_permitted"] = orientation_reason is None
                    if orientation_reason is None:
                        orientation = _reorient_closed_shell(
                            job["candidate"], job["before"]["object_matrix_determinant"]
                        )
                        if orientation.get("reason"):
                            job["operations"]["skipped"].append({
                                "operation": "closed_shell_orientation",
                                "reason": orientation["reason"],
                            })
                            job["orientation_repair_permitted"] = False
                        else:
                            job["operations"].update(orientation)
                    elif orientation_reason != "no_closed_shell_orientation_issue":
                        job["operations"]["skipped"].append({
                            "operation": "closed_shell_orientation",
                            "reason": orientation_reason,
                        })
                if job["cancel_event"].is_set():
                    _remove_candidate(job["candidate"])
                    job["candidate"] = None
                    self._finish(job, "cancelled")
                    return
                snapshot = _snapshot_for(job["candidate"], job["limits"])
                self._analyze(
                    job, snapshot, "after", 0.55, 0.43,
                    include_duplicate_detection=job["duplicate_scan_enabled"],
                )
                job["phase"] = "validating_candidate"
                job["progress"] = 0.55
            elif job["phase"] == "validating_candidate" and job["worker_done"].is_set():
                after = self._take_analysis(job, "after")
                if job["cancel_event"].is_set():
                    _remove_candidate(job["candidate"])
                    job["candidate"] = None
                    self._finish(job, "cancelled")
                    return
                result = _build_result(job, after)
                if not result.get("accepted"):
                    _remove_candidate(job["candidate"])
                    job["candidate"] = None
                job["result"] = result
                self._finish(job, "completed" if result.get("accepted") else "failed")
        except MeshRepairError as error:
            self._fail(job, error.code, str(error))
        except TopologyError as error:
            self._fail(job, error.code, str(error))
        except Exception:
            self._fail(job, "repair_failed", "Mesh repair stage failed; the source object was not modified.")

    def _check_source(self, job: dict) -> None:
        scene = job["scene"]
        obj = job["object"]
        if scene.as_pointer() != job["scene_pointer"] or obj.as_pointer() != job["object_pointer"]:
            raise MeshRepairError("stale_source", "The Blender scene or source object changed before repair.")
        if obj.data.as_pointer() != job["mesh_pointer"]:
            raise MeshRepairError("stale_source", "The source mesh datablock changed before repair.")
        if obj.mode == "EDIT":
            raise MeshRepairError("invalid_context", "Mesh repair requires Object mode.")

    def _analyze(
        self, job: dict, snapshot: dict, role: str, offset: float, span: float,
        *, include_duplicate_detection: bool,
    ) -> None:
        job["worker_done"].clear()
        job["worker_result"] = None
        job["worker_error"] = None
        job["worker_role"] = role
        deadline = job["started"] + job["limits"].time_seconds

        def progress(phase, done, total):
            with self.lock:
                if job["status"] in {"running", "cancelling"}:
                    job["phase_detail"] = phase
                    job["progress"] = min(0.98, offset + span * done / max(1, total))
                    job["updated"] = time.monotonic()

        def work():
            try:
                job["worker_result"] = analyze_mesh_snapshot(
                    snapshot, cancel_event=job["cancel_event"], deadline=deadline,
                    progress_callback=progress,
                    include_duplicate_detection=include_duplicate_detection,
                )
            except (_Cancelled,):
                job["worker_error"] = {"code": "cancelled", "message": "Cancellation requested."}
            except TopologyError as error:
                job["worker_error"] = {"code": error.code, "message": str(error)[:256]}
            except Exception:
                job["worker_error"] = {"code": "analysis_failed", "message": "Topology analysis failed."}
            finally:
                job["worker_done"].set()
                job["updated"] = time.monotonic()

        thread = threading.Thread(target=work, name="ForgeMCP-MeshRepairAnalysis", daemon=True)
        job["thread"] = thread
        thread.start()

    def _take_analysis(self, job: dict, role: str):
        thread = job.get("thread")
        if thread is not None:
            thread.join(timeout=0)
        error = job.get("worker_error")
        if error:
            if error["code"] == "cancelled" or job["cancel_event"].is_set():
                self._finish(job, "cancelled")
                return None
            raise MeshRepairError(error["code"], error["message"])
        report = job.get("worker_result")
        if report is None or job.get("worker_role") != role:
            raise MeshRepairError("analysis_missing", "Mesh analysis did not return a complete report.")
        if not job.get("duplicate_scan_enabled", False):
            report["duplicate_detection_status"] = "skipped_vertex_safety_limit"
            report["near_duplicate_vertex_scan_status"] = "skipped_vertex_safety_limit"
        job[role] = report
        job["worker_result"] = None
        job["worker_error"] = None
        job["updated"] = time.monotonic()
        return report

    def status(self, job_id: str) -> dict:
        if not isinstance(job_id, str) or len(job_id) != 32:
            raise MeshRepairError("invalid_arguments", "Expected a mesh repair job ID.")
        with self.lock:
            self._expire()
            job = self.jobs.get(job_id)
            if job is None:
                raise MeshRepairError("repair_not_found", "Mesh repair job was not found or expired.")
            result = {
                "job_id": job_id,
                "source_object": job["name"],
                "status": job["status"],
                "mode": job["mode"],
                "phase": job["phase"],
                "progress": round(job["progress"], 4),
            }
            if job.get("phase_detail"):
                result["phase_detail"] = job["phase_detail"]
            if job["result"] is not None:
                result["result"] = job["result"]
            if job["error"] is not None:
                result["error"] = job["error"]
            return result

    def cancel(self, job_id: str, confirmation: str) -> dict:
        if not isinstance(job_id, str) or len(job_id) != 32 or confirmation != job_id:
            raise MeshRepairError("confirmation_required", "Cancellation confirmation must equal the inspected job ID.")
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise MeshRepairError("repair_not_found", "Mesh repair job was not found or expired.")
            if job["status"] in {"completed", "failed", "cancelled"}:
                return {"job_id": job_id, "status": job["status"], "cancelled": False}
            job["cancel_event"].set()
            job["status"] = "cancelling"
            job["phase"] = "cancellation_requested"
            job["updated"] = time.monotonic()
            return {"job_id": job_id, "status": job["status"], "cancelled": True}

    def close(self) -> None:
        with self.lock:
            jobs = list(self.jobs.values())
            self.active_job_id = None
        for job in jobs:
            if job["status"] not in {"completed", "failed", "cancelled"}:
                job["cancel_event"].set()
                thread = job.get("thread")
                if thread is not None:
                    thread.join(timeout=1.0)
                _remove_candidate(job.get("candidate"))
                job["candidate"] = None

    def _fail(self, job: dict, code: str, message: str) -> None:
        _remove_candidate(job.get("candidate"))
        job["candidate"] = None
        job["error"] = {"code": code, "message": message[:512]}
        self._finish(job, "failed")

    def _finish(self, job: dict, status: str) -> None:
        job["status"] = status
        job["phase"] = status
        if status in {"completed", "cancelled"}:
            job["progress"] = 1.0
        job["completed"] = time.monotonic()
        job["updated"] = time.monotonic()
        job["scene"] = None
        job["object"] = None
        job["candidate"] = None
        with self.lock:
            if self.active_job_id == job["job_id"]:
                self.active_job_id = None

    def _expire(self) -> None:
        now = time.monotonic()
        expired = [
            job_id for job_id, job in self.jobs.items()
            if job["status"] in {"completed", "failed", "cancelled"}
            and job["completed"] is not None
            and now - job["completed"] > DIAGNOSTIC_JOB_RETENTION_SECONDS
        ]
        for job_id in expired:
            self.jobs.pop(job_id, None)
