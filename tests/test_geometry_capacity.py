import importlib.util
import sys
import threading
import time
import types
from array import array
from pathlib import Path

import pytest

ADDON_PACKAGE = Path(__file__).resolve().parents[1] / "blender-addon" / "majestic_forge"


def _load_blender_modules():
    package = sys.modules.get("majestic_forge")
    if package is None:
        package = types.ModuleType("majestic_forge")
        package.__path__ = [str(ADDON_PACKAGE)]
        sys.modules["majestic_forge"] = package
    automation = types.ModuleType("majestic_forge.automation")

    class RecipeError(ValueError):
        def __init__(self, code, message):
            super().__init__(message)
            self.code = code

    automation.RecipeError = RecipeError
    sys.modules["majestic_forge.automation"] = automation
    for name in ("geometry_capacity", "topology"):
        module_name = f"majestic_forge.{name}"
        spec = importlib.util.spec_from_file_location(module_name, ADDON_PACKAGE / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    return sys.modules["majestic_forge.geometry_capacity"], sys.modules["majestic_forge.topology"]


capacity, topology = _load_blender_modules()


@pytest.mark.parametrize("category", ["vertices", "edges", "faces", "evaluated_triangles"])
def test_each_geometry_category_accepts_five_million_independently(category):
    values = {name: 1 for name in ("vertices", "edges", "faces", "evaluated_triangles")}
    values[category] = capacity.MAX_GEOMETRY_ELEMENTS
    limits = capacity.GeometryLimits(**values)
    limits.check_counts(vertices=values["vertices"], edges=values["edges"], faces=values["faces"])
    assert limits.category_limit(category) == 5_000_000


@pytest.mark.parametrize("field", ["vertices", "edges", "faces", "evaluated_triangles"])
def test_hard_capacity_rejects_values_above_five_million(field):
    values = {name: 1 for name in ("vertices", "edges", "faces", "evaluated_triangles")}
    values[field] = 5_000_001
    with pytest.raises(ValueError, match="capacity must be"):
        capacity.GeometryLimits(**values)


def test_default_limits_and_full_geometry_estimate_fit_the_default_memory_budget():
    limits = capacity.GeometryLimits()
    assert limits.vertices == limits.edges == limits.faces == limits.evaluated_triangles == 5_000_000
    estimate = capacity.estimate_diagnostic_memory_mib(
        vertices=5_000_000, edges=5_000_000, faces=5_000_000, corners=15_000_000
    )
    assert estimate <= limits.memory_mib


def _snapshot():
    # A quad component, a wire edge, one isolated vertex, and a repeated-index
    # degenerate triangle that overconnects edge zero.
    coordinates = array("f", [
        0, 0, 0,  1, 0, 0,  1, 1, 0,  0, 1, 0,
        2, 0, 0,  3, 0, 0,  0, 0, 0,
    ])
    return {
        "name": "Fixture",
        "source_mesh": "FixtureMesh",
        "vertices": 7,
        "edges": 5,
        "faces": 2,
        "corners": 7,
        "triangles": 3,
        "evaluated": None,
        "estimated_working_memory_mib": 1,
        "vertex_coordinates": coordinates,
        "edge_vertices": array("i", [0, 1, 1, 2, 2, 3, 3, 0, 4, 5]),
        "loop_vertices": array("i", [0, 1, 2, 3, 0, 1, 0]),
        "loop_edges": array("i", [0, 1, 2, 3, 0, 0, 0]),
        "polygon_starts": array("i", [0, 4]),
        "polygon_totals": array("i", [4, 3]),
        "polygon_areas": array("f", [1.0, 0.0]),
        "polygon_materials": array("i", [0, 0]),
        "polygon_smooth": array("b", [0, 0]),
        "material_slots": 0,
    }


def test_topology_report_counts_required_integrity_conditions_compactly():
    report = topology.analyze_mesh_snapshot(_snapshot())
    assert report["boundary_edges"] == 3
    assert report["boundary_edge_sample"] == [1, 2, 3]
    assert report["boundary_loop_count"] == 0
    assert report["boundary_chain_component_count"] == 1
    assert report["loose_edges"] == report["wire_edges"] == 1
    assert report["wire_edge_sample"] == [4]
    assert report["loose_vertices"] == 1
    assert report["loose_vertex_sample"] == [6]
    assert report["overconnected_edges"] == 1
    assert report["overconnected_edge_sample"] == [0]
    assert report["non_manifold_edges"] == 5
    assert report["degenerate_faces"] == 1
    assert report["degenerate_face_sample"] == [1]
    assert report["disconnected_components"] == 3
    assert report["largest_components"][0] == {"vertices": 4, "faces": 2, "root_vertex": 0}
    assert report["coincident_vertex_candidates"] is None
    assert report["duplicate_detection_status"] == "not_requested"
    assert len(report["largest_components"]) <= 32


def test_duplicate_candidate_scan_is_opt_in_and_reports_quantized_candidates():
    report = topology.analyze_mesh_snapshot(_snapshot(), include_duplicate_detection=True)
    assert report["coincident_vertex_candidates"] == 1
    assert report["duplicate_detection_status"] == "completed_candidate_scan"
    assert report["coordinate_quantization"] == 1e-6


def test_topology_reports_scale_relative_zero_length_edges():
    snapshot = _snapshot()
    snapshot["vertex_coordinates"][15] = 2.0
    report = topology.analyze_mesh_snapshot(snapshot)
    assert report["zero_length_edges"] == 1
    assert report["zero_length_edge_sample"] == [4]


def test_non_finite_coordinates_are_reported_and_skip_duplicate_candidates():
    snapshot = _snapshot()
    snapshot["vertex_coordinates"][0] = float("nan")
    report = topology.analyze_mesh_snapshot(snapshot, include_duplicate_detection=True)
    assert report["non_finite_coordinates"] == 1
    assert report["non_finite_coordinate_sample"] == [0]
    assert report["duplicate_detection_status"] == "skipped_non_finite_coordinates"


def test_boundary_edges_are_grouped_as_a_closed_loop_without_claiming_a_hole():
    snapshot = _snapshot()
    snapshot["faces"] = 1
    snapshot["corners"] = 4
    snapshot["triangles"] = 2
    snapshot["loop_vertices"] = array("i", [0, 1, 2, 3])
    snapshot["loop_edges"] = array("i", [0, 1, 2, 3])
    snapshot["polygon_starts"] = array("i", [0])
    snapshot["polygon_totals"] = array("i", [4])
    snapshot["polygon_areas"] = array("f", [1.0])
    snapshot["polygon_materials"] = array("i", [0])
    snapshot["polygon_smooth"] = array("b", [0])
    report = topology.analyze_mesh_snapshot(snapshot)
    assert report["boundary_edges"] == 4
    assert report["boundary_loop_count"] == 1
    assert report["boundary_chain_component_count"] == 0
    assert len(report["boundary_loop_root_sample"]) == 1


def test_face_size_histogram_has_a_hard_result_size_bound():
    counts = list(range(65))
    corners = sum(counts)
    snapshot = {
        "name": "ValenceFixture",
        "source_mesh": "ValenceFixtureMesh",
        "vertices": 1,
        "edges": 1,
        "faces": len(counts),
        "corners": corners,
        "triangles": sum(max(0, count - 2) for count in counts),
        "evaluated": None,
        "estimated_working_memory_mib": 1,
        "vertex_coordinates": array("f", [0, 0, 0]),
        "edge_vertices": array("i", [0, 0]),
        "loop_vertices": array("i", [0]) * corners,
        "loop_edges": array("i", [0]) * corners,
        "polygon_starts": array("i", [sum(counts[:i]) for i in range(len(counts))]),
        "polygon_totals": array("i", counts),
        "polygon_areas": array("f", [0]) * len(counts),
        "polygon_materials": array("i", [0]) * len(counts),
        "polygon_smooth": array("b", [0]) * len(counts),
        "material_slots": 0,
    }
    report = topology.analyze_mesh_snapshot(snapshot)
    assert len(report["face_sizes"]) == topology.MAX_FACE_SIZE_HISTOGRAM_BINS
    assert report["face_sizes_truncated"] is True
    assert report["face_size_overflow_faces"] == 1


def test_topology_analysis_observes_cancellation_and_deadline():
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(topology._Cancelled):
        topology.analyze_mesh_snapshot(_snapshot(), cancel_event=cancel)
    with pytest.raises(topology.TopologyError, match="time budget") as error:
        topology.analyze_mesh_snapshot(_snapshot(), deadline=time.monotonic() - 1)
    assert error.value.code == "diagnostic_timeout"
