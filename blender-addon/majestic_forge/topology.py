# SPDX-License-Identifier: MIT
"""Bounded, read-only source and evaluated mesh topology diagnostics."""

from __future__ import annotations

import heapq
import math
import threading
import time
import uuid
from array import array
from collections import Counter

from .automation import RecipeError
from .geometry_capacity import (
    DIAGNOSTIC_JOB_RETENTION_SECONDS,
    MAX_DIAGNOSTIC_MEMORY_MIB,
    MAX_DIAGNOSTIC_SECONDS,
    MAX_DUPLICATE_DETECTION_VERTICES,
    MAX_MESH_CORNERS,
    MAX_RETAINED_DIAGNOSTIC_JOBS,
    MAX_SOURCE_TRIANGLES,
    GeometryLimits,
    estimate_diagnostic_memory_mib,
)

LEGACY_TOPOLOGY_VERTICES = 100_000
LEGACY_TOPOLOGY_EDGES = 300_000
LEGACY_TOPOLOGY_FACES = 200_000
LEGACY_TOPOLOGY_CORNERS = 600_000
PROGRESS_INTERVAL = 16_384
SAMPLE_LIMIT = 32
MAX_MATERIAL_HISTOGRAM_SLOTS = 256
MAX_FACE_SIZE_HISTOGRAM_BINS = 64
MAX_DUPLICATE_FACE_SCAN = 250_000
MAX_DUPLICATE_FACE_CORNERS = 1_024
MAX_DUPLICATE_FACE_SCAN_CORNERS = 1_000_000
SLIVER_TRIANGLE_QUALITY = 0.02


class TopologyError(RecipeError):
    pass


class _Cancelled(Exception):
    pass


def _buffer(typecode: str, count: int) -> array:
    return array(typecode, [0]) * count


def _foreach_get(collection, attribute: str, typecode: str, count: int) -> array:
    result = _buffer(typecode, count)
    if count:
        collection.foreach_get(attribute, result)
    return result


def _checked_cancel(cancel_event, deadline: float | None, phase: str, done: int, total: int,
                    progress_callback) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise _Cancelled
    if deadline is not None and time.monotonic() > deadline:
        raise TopologyError("diagnostic_timeout", "Topology analysis exceeded its time budget.")
    if progress_callback is not None:
        progress_callback(phase, done, total)


def _check_geometry_limits(vertices: int, edges: int, faces: int, corners: int,
                           triangles: int, limits: GeometryLimits,
                           duplicate_detection: bool, max_corners: int = MAX_MESH_CORNERS) -> int:
    try:
        limits.check_counts(vertices=vertices, edges=edges, faces=faces)
    except ValueError as error:
        raise TopologyError("geometry_capacity_exceeded", str(error)) from None
    if corners > max_corners:
        raise TopologyError(
            "geometry_work_limit",
            f"Mesh has {corners} face corners; this diagnostic allows at most {max_corners}.",
        )
    if triangles > MAX_SOURCE_TRIANGLES:
        raise TopologyError(
            "geometry_capacity_exceeded",
            f"Source triangle count {triangles} exceeds {MAX_SOURCE_TRIANGLES}.",
        )
    if duplicate_detection and vertices > MAX_DUPLICATE_DETECTION_VERTICES:
        raise TopologyError(
            "duplicate_detection_limit",
            f"Optional duplicate detection is limited to {MAX_DUPLICATE_DETECTION_VERTICES} vertices.",
        )
    required = estimate_diagnostic_memory_mib(
        vertices=vertices,
        edges=edges,
        faces=faces,
        corners=corners,
        triangles=triangles,
        duplicate_detection=duplicate_detection,
    )
    if required > limits.memory_mib:
        raise TopologyError(
            "diagnostic_memory_limit",
            f"Estimated diagnostic working set {required} MiB exceeds the configured "
            f"{limits.memory_mib} MiB budget.",
        )
    return required


def _evaluated_counts(obj, limits: GeometryLimits) -> dict | None:
    import bpy

    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated_object = obj.evaluated_get(depsgraph)
    evaluated_mesh = getattr(evaluated_object, "data", None)
    if evaluated_mesh is None or getattr(evaluated_mesh, "bl_rna", None) is None:
        raise TopologyError("evaluated_mesh_unavailable", "Blender returned no evaluated mesh data.")
    if evaluated_mesh.bl_rna.identifier != "Mesh":
        raise TopologyError("evaluated_mesh_unavailable", "Evaluated object data is not a mesh.")
    vertices = len(evaluated_mesh.vertices)
    edges = len(evaluated_mesh.edges)
    faces = len(evaluated_mesh.polygons)
    corners = len(evaluated_mesh.loops)
    if corners > MAX_MESH_CORNERS:
        raise TopologyError("geometry_work_limit", "Evaluated mesh exceeds the face-corner work limit.")
    try:
        limits.check_counts(vertices=vertices, edges=edges, faces=faces)
    except ValueError as error:
        raise TopologyError("geometry_capacity_exceeded", f"Evaluated {error}") from None
    evaluated_mesh.calc_loop_triangles()
    triangles = len(evaluated_mesh.loop_triangles)
    if triangles > limits.evaluated_triangles:
        raise TopologyError(
            "geometry_capacity_exceeded",
            f"Evaluated triangle count {triangles} exceeds configured limit "
            f"{limits.evaluated_triangles}.",
        )
    return {
        "vertices": vertices,
        "edges": edges,
        "faces": faces,
        "triangles": triangles,
        "face_corners": corners,
        "includes_modifiers": True,
    }


def capture_mesh_snapshot(mesh, obj, limits: GeometryLimits, *, include_evaluated: bool = False,
                          include_duplicate_detection: bool = False,
                          max_corners: int = MAX_MESH_CORNERS) -> dict:
    """Copy Blender RNA data into compact buffers on Blender's main thread."""
    if mesh is None or getattr(mesh, "bl_rna", None) is None or mesh.bl_rna.identifier != "Mesh":
        raise TopologyError("mesh_not_found", "Source data is not a Blender mesh.")
    vertices = len(mesh.vertices)
    edges = len(mesh.edges)
    faces = len(mesh.polygons)
    corners = len(mesh.loops)
    mesh.calc_loop_triangles()
    triangles = len(mesh.loop_triangles)
    memory_mib = _check_geometry_limits(
        vertices, edges, faces, corners, triangles, limits,
        include_duplicate_detection, max_corners,
    )

    evaluated = _evaluated_counts(obj, limits) if include_evaluated else None
    if evaluated is not None:
        evaluated_memory_mib = estimate_diagnostic_memory_mib(
            vertices=evaluated["vertices"], edges=evaluated["edges"],
            faces=evaluated["faces"], corners=evaluated["face_corners"],
            triangles=evaluated["triangles"],
        )
        combined_memory_mib = memory_mib + max(0, evaluated_memory_mib - 128)
        if combined_memory_mib > limits.memory_mib:
            raise TopologyError(
                "diagnostic_memory_limit",
                f"Source plus evaluated geometry estimate {combined_memory_mib} MiB exceeds "
                f"the configured {limits.memory_mib} MiB budget.",
            )
        memory_mib = combined_memory_mib

    return {
        "name": obj.name,
        "source_mesh": mesh.name,
        "vertices": vertices,
        "edges": edges,
        "faces": faces,
        "corners": corners,
        "triangles": triangles,
        "evaluated": evaluated,
        "estimated_working_memory_mib": memory_mib,
        "vertex_coordinates": _foreach_get(mesh.vertices, "co", "f", vertices * 3),
        "edge_vertices": _foreach_get(mesh.edges, "vertices", "i", edges * 2),
        "loop_vertices": _foreach_get(mesh.loops, "vertex_index", "i", corners),
        "loop_edges": _foreach_get(mesh.loops, "edge_index", "i", corners),
        "polygon_starts": _foreach_get(mesh.polygons, "loop_start", "i", faces),
        "polygon_totals": _foreach_get(mesh.polygons, "loop_total", "i", faces),
        "polygon_areas": _foreach_get(mesh.polygons, "area", "f", faces),
        "polygon_normals": _foreach_get(mesh.polygons, "normal", "f", faces * 3),
        "polygon_materials": _foreach_get(mesh.polygons, "material_index", "i", faces),
        "polygon_smooth": _foreach_get(mesh.polygons, "use_smooth", "b", faces),
        "triangle_vertices": _foreach_get(mesh.loop_triangles, "vertices", "i", triangles * 3),
        "triangle_polygons": _foreach_get(mesh.loop_triangles, "polygon_index", "i", triangles),
        "object_matrix_determinant": float(obj.matrix_world.to_3x3().determinant()),
        "object_matrix_world": tuple(float(value) for row in obj.matrix_world for value in row),
        "material_slots": len(mesh.materials),
    }


def _find_root(parent: array, vertex: int) -> int:
    root = vertex
    while parent[root] >= 0:
        root = parent[root]
    while vertex != root:
        next_vertex = parent[vertex]
        parent[vertex] = root
        vertex = next_vertex
    return root


def _union(parent: array, first: int, second: int) -> None:
    first_root = _find_root(parent, first)
    second_root = _find_root(parent, second)
    if first_root == second_root:
        return
    if parent[first_root] > parent[second_root]:
        first_root, second_root = second_root, first_root
    parent[first_root] += parent[second_root]
    parent[second_root] = first_root


def _optional_duplicate_counts(snapshot: dict, cancel_event, deadline, progress_callback):
    if snapshot["vertices"] > MAX_DUPLICATE_DETECTION_VERTICES:
        return None, None, "skipped_vertex_safety_limit"
    coords = snapshot["vertex_coordinates"]
    quantized = {}
    for index in range(snapshot["vertices"]):
        if index % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "duplicate_detection", index,
                            snapshot["vertices"], progress_callback)
        offset = index * 3
        key = (round(coords[offset], 6), round(coords[offset + 1], 6), round(coords[offset + 2], 6))
        quantized[key] = quantized.get(key, 0) + 1
    duplicate_candidates = sum(count - 1 for count in quantized.values())
    unmatched = 0
    for index in range(snapshot["vertices"]):
        if index % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "symmetry_candidates", index,
                            snapshot["vertices"], progress_callback)
        offset = index * 3
        key = (-round(coords[offset], 6), round(coords[offset + 1], 6), round(coords[offset + 2], 6))
        if key not in quantized:
            unmatched += 1
    return duplicate_candidates, unmatched, "completed_candidate_scan"


def _scale_aware_near_duplicate_counts(snapshot: dict, tolerance: float, cancel_event,
                                       deadline, progress_callback):
    """Bounded spatial-hash candidate scan; pairs are reported, never welded."""
    vertex_count = snapshot["vertices"]
    if vertex_count > MAX_DUPLICATE_DETECTION_VERTICES:
        return None, [], "skipped_vertex_safety_limit"
    if any(not math.isfinite(value) for value in snapshot["vertex_coordinates"]):
        return None, [], "skipped_non_finite_coordinates"
    coords = snapshot["vertex_coordinates"]
    tolerance_squared = tolerance * tolerance
    cells: dict[tuple[int, int, int], list[int]] = {}
    pair_count = 0
    pair_checks = 0
    samples = []
    max_pair_checks = 2_000_000
    for vertex in range(vertex_count):
        if vertex % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "near_duplicate_vertices", vertex,
                            max(1, vertex_count), progress_callback)
        offset = vertex * 3
        point = (coords[offset], coords[offset + 1], coords[offset + 2])
        cell = tuple(math.floor(value / tolerance) for value in point)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for candidate in cells.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), ()):
                        pair_checks += 1
                        if pair_checks > max_pair_checks:
                            return pair_count, samples, "truncated_pair_check_limit"
                        candidate_offset = candidate * 3
                        distance_squared = sum(
                            (point[axis] - coords[candidate_offset + axis]) ** 2
                            for axis in range(3)
                        )
                        if distance_squared <= tolerance_squared:
                            pair_count += 1
                            if len(samples) < SAMPLE_LIMIT:
                                samples.append([candidate, vertex])
        cells.setdefault(cell, []).append(vertex)
    return pair_count, samples, "completed_scale_aware_candidate_scan"


def analyze_mesh_snapshot(snapshot: dict, *, include_duplicate_detection: bool = False,
                          cancel_event=None, deadline: float | None = None,
                          progress_callback=None) -> dict:
    """Analyze only immutable packed data; safe to run outside Blender's main thread."""
    vertex_count = snapshot["vertices"]
    edge_count = snapshot["edges"]
    face_count = snapshot["faces"]
    corner_count = snapshot["corners"]
    edge_vertices = snapshot["edge_vertices"]
    loop_vertices = snapshot["loop_vertices"]
    loop_edges = snapshot["loop_edges"]
    starts = snapshot["polygon_starts"]
    totals = snapshot["polygon_totals"]
    areas = snapshot["polygon_areas"]
    polygon_normals = snapshot.get("polygon_normals", array("f"))
    triangle_vertices = snapshot.get("triangle_vertices", array("i"))
    triangle_polygons = snapshot.get("triangle_polygons", array("i"))
    transform_determinant = snapshot.get("object_matrix_determinant", 1.0)

    coords = snapshot["vertex_coordinates"]
    non_finite_coordinates = 0
    non_finite_coordinate_samples = []
    coordinate_minimum = [math.inf, math.inf, math.inf]
    coordinate_maximum = [-math.inf, -math.inf, -math.inf]
    for index in range(0, len(coords), PROGRESS_INTERVAL):
        _checked_cancel(cancel_event, deadline, "validate_coordinates", index // 3,
                        max(1, vertex_count), progress_callback)
        for vertex in range(index // 3, min((index + PROGRESS_INTERVAL) // 3, vertex_count)):
            offset = vertex * 3
            if not all(math.isfinite(coords[offset + axis]) for axis in range(3)):
                non_finite_coordinates += 1
                if len(non_finite_coordinate_samples) < SAMPLE_LIMIT:
                    non_finite_coordinate_samples.append(vertex)
                continue
            for axis in range(3):
                coordinate_minimum[axis] = min(coordinate_minimum[axis], coords[offset + axis])
                coordinate_maximum[axis] = max(coordinate_maximum[axis], coords[offset + axis])
    coordinate_diagonal_squared = sum(
        (coordinate_maximum[axis] - coordinate_minimum[axis]) ** 2
        for axis in range(3)
        if math.isfinite(coordinate_minimum[axis])
    )
    zero_edge_length_squared = max(coordinate_diagonal_squared * 1e-24, 1e-30)
    face_area_tolerance = max(coordinate_diagonal_squared * 1e-12, 1e-30)
    non_planar_tolerance = max(math.sqrt(coordinate_diagonal_squared) * 1e-5, 1e-9)
    coordinate_origin = [
        (coordinate_minimum[axis] + coordinate_maximum[axis]) * 0.5
        if math.isfinite(coordinate_minimum[axis]) else 0.0
        for axis in range(3)
    ]
    volume_tolerance = max(coordinate_diagonal_squared ** 1.5 * 1e-12, 1e-30)

    parent = array("i", [-1]) * vertex_count
    degree = _buffer("B", vertex_count)
    boundary_parent = array("i", [-1]) * vertex_count
    boundary_degree = _buffer("B", vertex_count)
    boundary_closed = array("b", [1]) * vertex_count
    component_signed_volume = array("d", [0.0]) * vertex_count
    component_abs_volume = array("d", [0.0]) * vertex_count
    component_boundary_edges = array("I", [0]) * vertex_count
    component_non_manifold_edges = array("I", [0]) * vertex_count
    component_winding_conflicts = array("I", [0]) * vertex_count
    for edge_index in range(edge_count):
        if edge_index % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "components", edge_index,
                            max(1, edge_count), progress_callback)
        first = edge_vertices[edge_index * 2]
        second = edge_vertices[edge_index * 2 + 1]
        if not (0 <= first < vertex_count and 0 <= second < vertex_count):
            raise TopologyError("invalid_scene_data", "Mesh edge contains an out-of-range vertex index.")
        degree[first] = min(2, degree[first] + 1)
        degree[second] = min(2, degree[second] + 1)
        _union(parent, first, second)

    incidence = _buffer("B", edge_count)
    directions = _buffer("b", edge_count)
    seen_vertex = array("i", [0]) * vertex_count
    face_counts = array("i", [0]) * vertex_count
    face_sizes = Counter()
    face_size_overflow_faces = 0
    material_counts = Counter() if snapshot["material_slots"] <= MAX_MATERIAL_HISTOGRAM_SLOTS else None
    degenerate_samples = []
    non_manifold_samples = []
    boundary_samples = []
    wire_samples = []
    overconnected_samples = []
    winding_samples = []
    loose_vertex_samples = []
    zero_length_edge_samples = []
    invalid_normal_samples = []
    duplicate_face_samples = []
    sliver_triangle_samples = []
    sliver_face_candidates = set()
    degenerate_triangle_faces = set()
    non_planar_face_samples = []
    degenerate_triangle_samples = []
    duplicate_edge_samples = []
    boundary_edges = loose_edges = non_manifold_edges = 0
    overconnected_edges = inconsistent_winding = zero_length_edges = 0
    invalid_normal_faces = duplicate_faces = sliver_triangles = degenerate_triangles = 0
    non_planar_faces = 0
    duplicate_edges = 0
    duplicate_face_keys = {}
    duplicate_face_scan_complete = face_count <= MAX_DUPLICATE_FACE_SCAN
    duplicate_face_scan_count = min(face_count, MAX_DUPLICATE_FACE_SCAN)
    duplicate_face_scan_corners = 0
    duplicate_face_scanned_faces = 0
    duplicate_edge_keys = set()
    duplicate_edge_scan_complete = edge_count <= 100_000
    duplicate_edge_scan_count = min(edge_count, 100_000)
    loose_vertices = 0
    smooth_faces = 0
    surface_area_local = 0.0
    degenerate_faces = 0
    source_triangles = 0
    processed_corners = 0

    for face_index in range(face_count):
        if face_index % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "faces", face_index,
                            max(1, face_count), progress_callback)
        start = starts[face_index]
        count = totals[face_index]
        if count < 0 or start < 0 or start + count > corner_count:
            raise TopologyError("invalid_scene_data", "Mesh polygon has an invalid loop range.")
        if count in face_sizes or len(face_sizes) < MAX_FACE_SIZE_HISTOGRAM_BINS:
            face_sizes[count] += 1
        else:
            face_size_overflow_faces += 1
        source_triangles += max(0, count - 2)
        if source_triangles > MAX_SOURCE_TRIANGLES:
            raise TopologyError("geometry_capacity_exceeded", "Source triangles exceed 5,000,000.")
        if snapshot["polygon_smooth"][face_index]:
            smooth_faces += 1
        if math.isfinite(areas[face_index]) and areas[face_index] > 0.0:
            surface_area_local += float(areas[face_index])
        if material_counts is not None:
            material_counts[snapshot["polygon_materials"][face_index]] += 1
        normal_offset = face_index * 3
        if len(polygon_normals) >= normal_offset + 3:
            normal = polygon_normals[normal_offset:normal_offset + 3]
            normal_length_squared = sum(float(value) * float(value) for value in normal)
            if (not all(math.isfinite(value) for value in normal)
                    or not math.isfinite(normal_length_squared)
                    or normal_length_squared <= 1e-20):
                invalid_normal_faces += 1
                if len(invalid_normal_samples) < SAMPLE_LIMIT:
                    invalid_normal_samples.append(face_index)
        else:
            normal = ()
            normal_length_squared = 0.0
        normal_valid = (
            len(normal) == 3
            and all(math.isfinite(value) for value in normal)
            and math.isfinite(normal_length_squared)
            and normal_length_squared > 1e-20
        )
        repeated_vertex = False
        stamp = face_index + 1
        if count:
            first_vertex = loop_vertices[start]
            if not 0 <= first_vertex < vertex_count:
                raise TopologyError("invalid_scene_data", "Mesh loop contains an out-of-range vertex index.")
            face_counts[_find_root(parent, first_vertex)] += 1
        for offset in range(count):
            if processed_corners % PROGRESS_INTERVAL == 0:
                _checked_cancel(cancel_event, deadline, "face_corners", processed_corners,
                                max(1, corner_count), progress_callback)
            processed_corners += 1
            loop_index = start + offset
            vertex = loop_vertices[loop_index]
            next_vertex = loop_vertices[start + ((offset + 1) % count)] if count else vertex
            edge = loop_edges[loop_index]
            if not (0 <= vertex < vertex_count and 0 <= next_vertex < vertex_count):
                raise TopologyError("invalid_scene_data", "Mesh loop contains an out-of-range vertex index.")
            if not 0 <= edge < edge_count:
                raise TopologyError("invalid_scene_data", "Mesh loop contains an out-of-range edge index.")
            if seen_vertex[vertex] == stamp:
                repeated_vertex = True
            else:
                seen_vertex[vertex] = stamp
            incidence[edge] = min(3, incidence[edge] + 1)
            edge_first = edge_vertices[edge * 2]
            edge_second = edge_vertices[edge * 2 + 1]
            if vertex == edge_first and next_vertex == edge_second:
                directions[edge] = min(3, directions[edge] + 1)
            elif vertex == edge_second and next_vertex == edge_first:
                directions[edge] = max(-3, directions[edge] - 1)
        if count > 3 and normal_valid and count:
            normal_length = math.sqrt(normal_length_squared)
            anchor_offset = loop_vertices[start] * 3
            if all(math.isfinite(coords[anchor_offset + axis]) for axis in range(3)):
                max_plane_deviation = 0.0
                for corner in range(count):
                    vertex_offset = loop_vertices[start + corner] * 3
                    if not all(math.isfinite(coords[vertex_offset + axis]) for axis in range(3)):
                        continue
                    distance = abs(sum(
                        (coords[vertex_offset + axis] - coords[anchor_offset + axis])
                        * float(normal[axis]) / normal_length
                        for axis in range(3)
                    ))
                    max_plane_deviation = max(max_plane_deviation, distance)
                if max_plane_deviation > non_planar_tolerance:
                    non_planar_faces += 1
                    if len(non_planar_face_samples) < SAMPLE_LIMIT:
                        non_planar_face_samples.append(face_index)
        if (count < 3 or repeated_vertex or not math.isfinite(areas[face_index])
                or areas[face_index] <= face_area_tolerance):
            degenerate_faces += 1
            if len(degenerate_samples) < SAMPLE_LIMIT:
                degenerate_samples.append(face_index)
        if (face_index < duplicate_face_scan_count
                and count <= MAX_DUPLICATE_FACE_CORNERS
                and duplicate_face_scan_corners + count <= MAX_DUPLICATE_FACE_SCAN_CORNERS):
            duplicate_face_scan_corners += count
            duplicate_face_scanned_faces += 1
            key = tuple(sorted(loop_vertices[start:start + count]))
            if key in duplicate_face_keys:
                duplicate_faces += 1
                if len(duplicate_face_samples) < SAMPLE_LIMIT:
                    duplicate_face_samples.append(face_index)
            else:
                duplicate_face_keys[key] = face_index
        elif face_index < duplicate_face_scan_count:
            duplicate_face_scan_complete = False

    triangle_count = len(triangle_polygons)
    triangle_area_tolerance = max(coordinate_diagonal_squared * 1e-12, 1e-30)
    for triangle_index in range(triangle_count):
        if triangle_index % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "triangle_quality_and_orientation",
                            triangle_index, max(1, triangle_count), progress_callback)
        polygon_index = triangle_polygons[triangle_index]
        if not 0 <= polygon_index < face_count:
            raise TopologyError("invalid_scene_data", "Loop triangle references an invalid polygon.")
        vertex_ids = triangle_vertices[triangle_index * 3:triangle_index * 3 + 3]
        if len(vertex_ids) != 3 or any(not 0 <= vertex < vertex_count for vertex in vertex_ids):
            raise TopologyError("invalid_scene_data", "Loop triangle contains an invalid vertex index.")
        offsets = [vertex * 3 for vertex in vertex_ids]
        points = [
            tuple(float(coords[offset + axis]) for axis in range(3))
            for offset in offsets
        ]
        if not all(math.isfinite(value) for point in points for value in point):
            continue
        first, second, third = points
        ab = tuple(second[axis] - first[axis] for axis in range(3))
        ac = tuple(third[axis] - first[axis] for axis in range(3))
        bc = tuple(third[axis] - second[axis] for axis in range(3))
        cross = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        twice_area = math.sqrt(sum(value * value for value in cross))
        area = twice_area * 0.5
        edge_square_sum = sum(value * value for value in ab + ac + bc)
        quality = (2.0 * math.sqrt(3.0) * twice_area / edge_square_sum
                   if edge_square_sum > 0.0 else 0.0)
        if area <= triangle_area_tolerance:
            degenerate_triangles += 1
            degenerate_triangle_faces.add(polygon_index)
            if len(degenerate_triangle_samples) < SAMPLE_LIMIT:
                degenerate_triangle_samples.append(triangle_index)
        elif quality < SLIVER_TRIANGLE_QUALITY:
            sliver_triangles += 1
            sliver_face_candidates.add(polygon_index)
            if len(sliver_triangle_samples) < SAMPLE_LIMIT:
                sliver_triangle_samples.append(triangle_index)

        face_start = starts[polygon_index]
        if totals[polygon_index] > 0:
            root_vertex = loop_vertices[face_start]
            root = _find_root(parent, root_vertex)
            relative = [
                tuple(point[axis] - coordinate_origin[axis] for axis in range(3))
                for point in points
            ]
            a, b, c = relative
            cross_bc = (
                b[1] * c[2] - b[2] * c[1],
                b[2] * c[0] - b[0] * c[2],
                b[0] * c[1] - b[1] * c[0],
            )
            volume_term = sum(a[axis] * cross_bc[axis] for axis in range(3)) / 6.0
            component_signed_volume[root] += volume_term
            component_abs_volume[root] += abs(volume_term)

    for edge_index in range(edge_count):
        if edge_index % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "edge_integrity", edge_index,
                            max(1, edge_count), progress_callback)
        uses = incidence[edge_index]
        first = edge_vertices[edge_index * 2]
        second = edge_vertices[edge_index * 2 + 1]
        first_offset = first * 3
        second_offset = second * 3
        if all(math.isfinite(coords[first_offset + axis]) and math.isfinite(coords[second_offset + axis])
               for axis in range(3)):
            edge_length_squared = sum(
                (coords[first_offset + axis] - coords[second_offset + axis]) ** 2
                for axis in range(3)
            )
            if edge_length_squared <= zero_edge_length_squared:
                zero_length_edges += 1
                if len(zero_length_edge_samples) < SAMPLE_LIMIT:
                    zero_length_edge_samples.append(edge_index)
        if uses == 0:
            loose_edges += 1
            if len(wire_samples) < SAMPLE_LIMIT:
                wire_samples.append(edge_index)
        elif uses == 1:
            boundary_edges += 1
            boundary_degree[first] = min(3, boundary_degree[first] + 1)
            boundary_degree[second] = min(3, boundary_degree[second] + 1)
            _union(boundary_parent, first, second)
            if len(boundary_samples) < SAMPLE_LIMIT:
                boundary_samples.append(edge_index)
        if uses != 2:
            non_manifold_edges += 1
            if len(non_manifold_samples) < SAMPLE_LIMIT:
                non_manifold_samples.append(edge_index)
        if uses > 2:
            overconnected_edges += 1
            if len(overconnected_samples) < SAMPLE_LIMIT:
                overconnected_samples.append(edge_index)
        if uses == 2 and abs(directions[edge_index]) == 2:
            inconsistent_winding += 1
            if len(winding_samples) < SAMPLE_LIMIT:
                winding_samples.append(edge_index)
        root = _find_root(parent, first)
        if uses == 1:
            component_boundary_edges[root] += 1
        if uses != 2:
            component_non_manifold_edges[root] += 1
        if uses == 2 and abs(directions[edge_index]) == 2:
            component_winding_conflicts[root] += 1
        if edge_index < duplicate_edge_scan_count:
            key = (min(first, second), max(first, second))
            if key in duplicate_edge_keys:
                duplicate_edges += 1
                if len(duplicate_edge_samples) < SAMPLE_LIMIT:
                    duplicate_edge_samples.append(edge_index)
            else:
                duplicate_edge_keys.add(key)

    boundary_branch_vertices = 0
    for vertex in range(vertex_count):
        if boundary_degree[vertex] == 0:
            continue
        root = _find_root(boundary_parent, vertex)
        if boundary_degree[vertex] != 2:
            boundary_closed[root] = 0
        if boundary_degree[vertex] > 2:
            boundary_branch_vertices += 1
    boundary_loop_count = boundary_chain_component_count = 0
    boundary_loop_roots = []
    boundary_chain_roots = []
    boundary_branch_vertex_samples = []
    for vertex in range(vertex_count):
        if vertex % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "boundary_components", vertex,
                            max(1, vertex_count), progress_callback)
        if boundary_degree[vertex] > 0 and boundary_parent[vertex] < 0:
            if boundary_closed[vertex]:
                boundary_loop_count += 1
                if len(boundary_loop_roots) < SAMPLE_LIMIT:
                    boundary_loop_roots.append(vertex)
            else:
                boundary_chain_component_count += 1
                if len(boundary_chain_roots) < SAMPLE_LIMIT:
                    boundary_chain_roots.append(vertex)
    for vertex in range(vertex_count):
        if vertex % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "boundary_branches", vertex,
                            max(1, vertex_count), progress_callback)
        if boundary_degree[vertex] > 2 and len(boundary_branch_vertex_samples) < SAMPLE_LIMIT:
            boundary_branch_vertex_samples.append(vertex)

    roots = []
    component_count = 0
    for vertex in range(vertex_count):
        if vertex % PROGRESS_INTERVAL == 0:
            _checked_cancel(cancel_event, deadline, "component_summary", vertex,
                            max(1, vertex_count), progress_callback)
        if degree[vertex] == 0:
            loose_vertices += 1
            if len(loose_vertex_samples) < SAMPLE_LIMIT:
                loose_vertex_samples.append(vertex)
        if parent[vertex] < 0:
            component_count += 1
            item = (-parent[vertex], face_counts[vertex], vertex)
            if len(roots) < SAMPLE_LIMIT:
                heapq.heappush(roots, item)
            elif item > roots[0]:
                heapq.heapreplace(roots, item)
    largest_components = [
        {"vertices": size, "faces": faces, "root_vertex": root}
        for size, faces, root in sorted(roots, reverse=True)
    ]

    closed_manifold_components = 0
    closed_winding_conflict_components = 0
    closed_orientable_components = 0
    inward_orientation_components = 0
    outward_orientation_components = 0
    orientation_ambiguous_components = 0
    inward_component_samples = []
    ambiguous_component_samples = []
    closed_shell_volume = 0.0
    closed_shell_absolute_volume = 0.0
    determinant_valid = math.isfinite(transform_determinant) and abs(transform_determinant) > 1e-12
    for root in range(vertex_count):
        if parent[root] >= 0 or face_counts[root] == 0:
            continue
        if component_boundary_edges[root] == 0 and component_non_manifold_edges[root] == 0:
            closed_manifold_components += 1
            if component_winding_conflicts[root] != 0:
                closed_winding_conflict_components += 1
        if (component_boundary_edges[root] != 0 or component_non_manifold_edges[root] != 0
                or component_winding_conflicts[root] != 0):
            orientation_ambiguous_components += 1
            if len(ambiguous_component_samples) < SAMPLE_LIMIT:
                ambiguous_component_samples.append(root)
            continue
        closed_orientable_components += 1
        signed_volume = component_signed_volume[root]
        absolute_volume = component_abs_volume[root]
        world_volume = signed_volume * transform_determinant if determinant_valid else 0.0
        if (non_finite_coordinates or not determinant_valid
                or abs(signed_volume) <= volume_tolerance
                or absolute_volume <= volume_tolerance
                or abs(signed_volume) / max(absolute_volume, 1e-30) < 1e-8):
            orientation_ambiguous_components += 1
            if len(ambiguous_component_samples) < SAMPLE_LIMIT:
                ambiguous_component_samples.append(root)
        elif world_volume < 0.0:
            inward_orientation_components += 1
            closed_shell_volume += world_volume
            closed_shell_absolute_volume += abs(world_volume)
            if len(inward_component_samples) < SAMPLE_LIMIT:
                inward_component_samples.append(root)
        else:
            outward_orientation_components += 1
            closed_shell_volume += world_volume
            closed_shell_absolute_volume += abs(world_volume)

    if not determinant_valid:
        transform_orientation = "singular_or_invalid"
    elif transform_determinant < 0.0:
        transform_orientation = "negative_determinant_reverses_world_orientation"
    else:
        transform_orientation = "positive_determinant"

    if include_duplicate_detection and non_finite_coordinates == 0:
        duplicate_candidates, symmetry_unmatched, duplicate_status = _optional_duplicate_counts(
            snapshot, cancel_event, deadline, progress_callback
        )
        near_duplicate_tolerance = max(math.sqrt(coordinate_diagonal_squared) * 1e-6, 1e-9)
        near_duplicate_count, near_duplicate_samples, near_duplicate_status = (
            _scale_aware_near_duplicate_counts(
                snapshot, near_duplicate_tolerance, cancel_event, deadline, progress_callback
            )
        )
    elif include_duplicate_detection:
        duplicate_candidates, symmetry_unmatched, duplicate_status = (
            None, None, "skipped_non_finite_coordinates"
        )
        near_duplicate_tolerance = max(math.sqrt(coordinate_diagonal_squared) * 1e-6, 1e-9)
        near_duplicate_count, near_duplicate_samples, near_duplicate_status = (
            None, [], "skipped_non_finite_coordinates"
        )
    else:
        duplicate_candidates, symmetry_unmatched, duplicate_status = None, None, "not_requested"
        near_duplicate_tolerance = max(math.sqrt(coordinate_diagonal_squared) * 1e-6, 1e-9)
        near_duplicate_count, near_duplicate_samples, near_duplicate_status = (
            None, [], "not_requested"
        )

    _checked_cancel(cancel_event, deadline, "complete", 1, 1, progress_callback)
    return {
        "name": snapshot["name"],
        "source_mesh": snapshot["source_mesh"],
        "evaluated_modifiers_included": snapshot["evaluated"] is not None,
        "vertices": vertex_count,
        "edges": edge_count,
        "faces": face_count,
        "triangles": source_triangles,
        "evaluated_triangles": snapshot["evaluated"]["triangles"] if snapshot["evaluated"] else None,
        "evaluated_geometry": snapshot["evaluated"],
        "estimated_working_memory_mib": snapshot["estimated_working_memory_mib"],
        "face_sizes": dict(sorted(face_sizes.items())),
        "face_sizes_truncated": face_size_overflow_faces > 0,
        "face_size_overflow_faces": face_size_overflow_faces,
        "quad_faces": face_sizes[4],
        "boundary_edges": boundary_edges,
        "boundary_edge_sample": boundary_samples,
        "boundary_loop_count": boundary_loop_count,
        "boundary_loop_root_sample": boundary_loop_roots,
        "boundary_chain_component_count": boundary_chain_component_count,
        "boundary_chain_root_sample": boundary_chain_roots,
        "boundary_branch_vertices": boundary_branch_vertices,
        "boundary_branch_vertex_sample": boundary_branch_vertex_samples,
        "wire_edges": loose_edges,
        "loose_edges": loose_edges,
        "wire_edge_sample": wire_samples,
        "loose_vertices": loose_vertices,
        "loose_vertex_sample": loose_vertex_samples,
        "non_finite_coordinates": non_finite_coordinates,
        "non_finite_coordinate_sample": non_finite_coordinate_samples,
        "zero_length_edges": zero_length_edges,
        "zero_length_edge_sample": zero_length_edge_samples,
        "non_manifold_edges": non_manifold_edges,
        "non_manifold_edge_sample": non_manifold_samples,
        "overconnected_edges": overconnected_edges,
        "overconnected_edge_sample": overconnected_samples,
        "inconsistent_winding_edges": inconsistent_winding,
        "inconsistent_winding_edge_sample": winding_samples,
        "components": component_count,
        "disconnected_components": component_count,
        "largest_components": largest_components,
        "components_truncated": component_count > SAMPLE_LIMIT,
        "degenerate_faces": degenerate_faces,
        "degenerate_face_sample": degenerate_samples,
        "non_planar_faces": non_planar_faces,
        "non_planar_face_sample": non_planar_face_samples,
        "invalid_normal_faces": invalid_normal_faces,
        "invalid_normal_face_sample": invalid_normal_samples,
        "exact_duplicate_faces": duplicate_faces,
        "duplicate_face_sample": duplicate_face_samples,
        "duplicate_face_scan_status": (
            "completed" if duplicate_face_scan_complete else "partial_face_safety_limit"
        ),
        "duplicate_face_scan_count": duplicate_face_scan_count,
        "duplicate_face_scanned_faces": duplicate_face_scanned_faces,
        "duplicate_edges": duplicate_edges,
        "duplicate_edge_sample": duplicate_edge_samples,
        "duplicate_edge_scan_status": (
            "completed" if duplicate_edge_scan_complete else "partial_edge_safety_limit"
        ),
        "sliver_triangles": sliver_triangles,
        "sliver_triangle_sample": sliver_triangle_samples,
        "sliver_face_candidates": sorted(sliver_face_candidates)[:SAMPLE_LIMIT],
        "degenerate_triangles": degenerate_triangles,
        "degenerate_triangle_sample": sorted(degenerate_triangle_faces)[:SAMPLE_LIMIT],
        "sliver_triangle_quality_threshold": SLIVER_TRIANGLE_QUALITY,
        "object_matrix_determinant": transform_determinant,
        "transform_orientation": transform_orientation,
        "closed_manifold_components": closed_manifold_components,
        "closed_winding_conflict_components": closed_winding_conflict_components,
        "closed_orientable_components": closed_orientable_components,
        "outward_orientation_components": outward_orientation_components,
        "inward_orientation_components": inward_orientation_components,
        "orientation_ambiguous_components": orientation_ambiguous_components,
        "inward_component_sample_roots": inward_component_samples,
        "ambiguous_component_sample_roots": ambiguous_component_samples,
        "closed_shell_signed_volume_world": closed_shell_volume,
        "closed_shell_absolute_volume_world": closed_shell_absolute_volume,
        "orientation_volume_tolerance": volume_tolerance,
        "surface_area_local": surface_area_local,
        "non_planar_distance_tolerance": non_planar_tolerance,
        "euler_characteristic": vertex_count - edge_count + face_count,
        "watertight_topology_candidate": (
            boundary_edges == 0 and loose_edges == 0 and non_manifold_edges == 0
            and non_finite_coordinates == 0
        ),
        "coincident_vertex_candidates": duplicate_candidates,
        "duplicate_detection_status": duplicate_status,
        "near_duplicate_vertex_candidates": near_duplicate_count,
        "near_duplicate_vertex_sample_pairs": near_duplicate_samples,
        "near_duplicate_vertex_scan_status": near_duplicate_status,
        "near_duplicate_vertex_tolerance": near_duplicate_tolerance,
        "symmetry_x_unmatched_vertices": symmetry_unmatched,
        "coordinate_quantization": 1e-6 if include_duplicate_detection else None,
        "smooth_faces": smooth_faces,
        "material_slots": snapshot["material_slots"],
        "face_material_counts": dict(sorted(material_counts.items())) if material_counts is not None else None,
        "face_material_counts_truncated": material_counts is None,
        "animation_topology_verified": False,
        "limitations": (
            "Counts are topological candidates, not self-intersection, weld, anatomical edge-flow, "
            "or deformation-suitability certification. Duplicate and symmetry checks use 1e-6 "
            "coordinate quantization when requested."
        ),
    }


def mesh_topology_info(name):
    """Compatibility path retaining the original synchronous source-mesh ceiling."""
    import bpy

    if not isinstance(name, str) or not 1 <= len(name) <= 256:
        raise TopologyError("invalid_arguments", "Expected an exact mesh object name.")
    obj = bpy.context.scene.objects.get(name)
    if obj is None or obj.type != "MESH":
        raise TopologyError("mesh_not_found", "Mesh was not found in the active scene.")
    if obj.mode == "EDIT":
        raise TopologyError("invalid_context", "Inspect topology in Object mode.")
    legacy = GeometryLimits(
        vertices=LEGACY_TOPOLOGY_VERTICES,
        edges=LEGACY_TOPOLOGY_EDGES,
        faces=LEGACY_TOPOLOGY_FACES,
        evaluated_triangles=LEGACY_TOPOLOGY_FACES,
        memory_mib=MAX_DIAGNOSTIC_MEMORY_MIB,
        time_seconds=MAX_DIAGNOSTIC_SECONDS,
    )
    snapshot = capture_mesh_snapshot(
        obj.data, obj, legacy, include_duplicate_detection=True,
        max_corners=LEGACY_TOPOLOGY_CORNERS,
    )
    deadline = time.monotonic() + 10
    return analyze_mesh_snapshot(
        snapshot, include_duplicate_detection=True, deadline=deadline,
    )


class TopologyJobManager:
    """Main-thread Blender snapshot capture plus cancellable pure-data worker jobs."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.active_job_id: str | None = None
        self.lock = threading.RLock()

    def start(self, name: str, limits: GeometryLimits, *, include_evaluated: bool = False,
              include_duplicate_detection: bool = False) -> dict:
        import bpy

        if not isinstance(name, str) or not 1 <= len(name) <= 256:
            raise TopologyError("invalid_arguments", "Expected an exact mesh object name.")
        if type(include_evaluated) is not bool or type(include_duplicate_detection) is not bool:
            raise TopologyError("invalid_arguments", "Diagnostic options must be booleans.")
        with self.lock:
            self._expire()
            if self.active_job_id is not None:
                active = self.jobs.get(self.active_job_id)
                if active and active["status"] in {"queued", "capturing", "running", "cancelling"}:
                    raise TopologyError("diagnostic_busy", "A topology diagnostic is already active for this Blender session.")
            if len(self.jobs) >= MAX_RETAINED_DIAGNOSTIC_JOBS:
                raise TopologyError(
                    "diagnostic_retention_limit",
                    "Wait for retained terminal jobs to expire before starting another.",
                )
            scene = bpy.context.scene
            obj = scene.objects.get(name) if scene else None
            if obj is None or obj.type != "MESH":
                raise TopologyError("mesh_not_found", "Mesh was not found in the active scene.")
            if bpy.context.mode != "OBJECT" or obj.mode == "EDIT":
                raise TopologyError("invalid_context", "Topology diagnostics require Object mode.")
            job_id = uuid.uuid4().hex
            job = {
                "job_id": job_id,
                "name": name,
                "scene": scene,
                "scene_pointer": scene.as_pointer(),
                "object": obj,
                "object_pointer": obj.as_pointer(),
                "mesh": obj.data,
                "mesh_pointer": obj.data.as_pointer(),
                "limits": limits,
                "include_evaluated": include_evaluated,
                "include_duplicate_detection": include_duplicate_detection,
                "status": "queued",
                "phase": "queued",
                "progress": 0.0,
                "cancel_event": threading.Event(),
                "thread": None,
                "snapshot": None,
                "result": None,
                "error": None,
                "updated": time.monotonic(),
                "completed": None,
            }
            self.jobs[job_id] = job
            self.active_job_id = job_id
            return {"job_id": job_id, "status": "queued", "progress": 0.0}

    def tick(self) -> None:
        with self.lock:
            self._expire()
            if self.active_job_id is None:
                return
            job = self.jobs.get(self.active_job_id)
            if job is None:
                self.active_job_id = None
                return
            if job["status"] == "queued":
                if job["cancel_event"].is_set():
                    self._finish(job, "cancelled")
                    return
                job["status"] = "capturing"
                job["phase"] = "capturing_mesh_snapshot"
                job["updated"] = time.monotonic()
                try:
                    if job["scene"].as_pointer() != job["scene_pointer"] or job["object"].as_pointer() != job["object_pointer"]:
                        raise TopologyError("stale_diagnostic", "The active Blender scene changed before capture.")
                    if job["object"].data.as_pointer() != job["mesh_pointer"]:
                        raise TopologyError("stale_diagnostic", "The mesh datablock changed before capture.")
                    if job["object"].mode == "EDIT":
                        raise TopologyError("invalid_context", "Topology diagnostics require Object mode.")
                    snapshot = capture_mesh_snapshot(
                        job["mesh"], job["object"], job["limits"],
                        include_evaluated=job["include_evaluated"],
                        include_duplicate_detection=job["include_duplicate_detection"],
                    )
                    job["snapshot"] = snapshot
                    job["phase"] = "analyzing"
                    job["status"] = "running"
                    job["updated"] = time.monotonic()
                    deadline = time.monotonic() + job["limits"].time_seconds
                    def progress(phase, done, total):
                        with self.lock:
                            if job["status"] in {"running", "cancelling"}:
                                job["phase"] = phase
                                job["progress"] = min(0.99, done / max(1, total))
                                job["updated"] = time.monotonic()
                    def work():
                        try:
                            result = analyze_mesh_snapshot(
                                snapshot,
                                include_duplicate_detection=job["include_duplicate_detection"],
                                cancel_event=job["cancel_event"],
                                deadline=deadline,
                                progress_callback=progress,
                            )
                        except _Cancelled:
                            job["error"] = None
                            job["status"] = "cancelled"
                        except TopologyError as error:
                            job["error"] = {"code": error.code, "message": str(error)[:256]}
                            job["status"] = "failed"
                        except Exception:
                            job["error"] = {"code": "diagnostic_failed", "message": "Topology analysis failed."}
                            job["status"] = "failed"
                        else:
                            if job["cancel_event"].is_set():
                                job["status"] = "cancelled"
                            else:
                                job["result"] = result
                                job["status"] = "completed"
                        finally:
                            job["snapshot"] = None
                            job["completed"] = time.monotonic()
                            job["updated"] = time.monotonic()
                            job["phase"] = job["status"]
                    thread = threading.Thread(target=work, name="ForgeMCP-Topology", daemon=True)
                    job["thread"] = thread
                    thread.start()
                except TopologyError as error:
                    job["error"] = {"code": error.code, "message": str(error)[:256]}
                    self._finish(job, "failed")
                except Exception:
                    job["error"] = {"code": "snapshot_failed", "message": "Could not capture a bounded mesh snapshot."}
                    self._finish(job, "failed")
            elif job["status"] == "cancelling":
                thread = job.get("thread")
                if thread is None or not thread.is_alive():
                    self._finish(job, "cancelled")
            elif job["status"] in {"completed", "failed", "cancelled"}:
                if self.active_job_id == job["job_id"]:
                    self.active_job_id = None

    def status(self, job_id: str) -> dict:
        if not isinstance(job_id, str) or len(job_id) != 32:
            raise TopologyError("invalid_arguments", "Expected a topology diagnostic job ID.")
        with self.lock:
            self._expire()
            job = self.jobs.get(job_id)
            if job is None:
                raise TopologyError("diagnostic_not_found", "Topology diagnostic job was not found or expired.")
            result = {
                "job_id": job_id,
                "name": job["name"],
                "status": job["status"],
                "phase": job["phase"],
                "progress": round(job["progress"], 4),
            }
            if job["result"] is not None:
                result["result"] = job["result"]
            if job["error"] is not None:
                result["error"] = job["error"]
            return result

    def cancel(self, job_id: str, confirmation: str) -> dict:
        if not isinstance(job_id, str) or len(job_id) != 32 or confirmation != job_id:
            raise TopologyError("confirmation_required", "Cancellation confirmation must equal the inspected job ID.")
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise TopologyError("diagnostic_not_found", "Topology diagnostic job was not found or expired.")
            if job["status"] in {"completed", "failed", "cancelled"}:
                return {"job_id": job_id, "status": job["status"], "cancelled": False}
            job["cancel_event"].set()
            if job["status"] == "queued":
                self._finish(job, "cancelled")
            else:
                job["status"] = "cancelling"
                job["phase"] = "cancellation_requested"
                job["updated"] = time.monotonic()
            return {"job_id": job_id, "status": job["status"], "cancelled": job["status"] == "cancelled"}

    def close(self) -> None:
        with self.lock:
            threads = []
            for job in self.jobs.values():
                if job["status"] in {"queued", "capturing", "running", "cancelling"}:
                    job["cancel_event"].set()
                    thread = job.get("thread")
                    if thread is not None:
                        threads.append(thread)
            self.active_job_id = None
        for thread in threads:
            thread.join(timeout=1.0)

    def _finish(self, job: dict, status: str) -> None:
        job["status"] = status
        job["phase"] = status
        job["progress"] = 1.0 if status in {"completed", "cancelled"} else job["progress"]
        job["snapshot"] = None
        job["completed"] = time.monotonic()
        job["updated"] = time.monotonic()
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

