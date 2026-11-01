"""Pure contract tests for the conservative Blender mesh-repair report policy."""

import importlib.util
import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "blender-addon" / "majestic_forge"


def _load_mesh_repair():
    package_name = "mesh_repair_contract_fixture"
    package = types.ModuleType(package_name)
    package.__path__ = [str(ADDON)]
    sys.modules[package_name] = package

    capacity = types.ModuleType(f"{package_name}.geometry_capacity")

    @dataclass
    class GeometryLimits:
        memory_mib: int = 1024
        time_seconds: int = 1200

    capacity.GeometryLimits = GeometryLimits
    capacity.estimate_diagnostic_memory_mib = lambda **kwargs: 10
    sys.modules[capacity.__name__] = capacity

    topology = types.ModuleType(f"{package_name}.topology")

    class TopologyError(ValueError):
        def __init__(self, code, message):
            super().__init__(message)
            self.code = code

    class Cancelled(Exception):
        pass

    topology.DIAGNOSTIC_JOB_RETENTION_SECONDS = 600
    topology.MAX_RETAINED_DIAGNOSTIC_JOBS = 16
    topology.MAX_MESH_CORNERS = 15_000_000
    topology.MAX_SOURCE_TRIANGLES = 5_000_000
    topology.MAX_DUPLICATE_DETECTION_VERTICES = 100_000
    topology.TopologyError = TopologyError
    topology._Cancelled = Cancelled
    topology.analyze_mesh_snapshot = lambda *args, **kwargs: None
    topology.capture_mesh_snapshot = lambda *args, **kwargs: None
    sys.modules[topology.__name__] = topology

    module_name = f"{package_name}.mesh_repair"
    spec = importlib.util.spec_from_file_location(module_name, ADDON / "mesh_repair.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


repair = _load_mesh_repair()


def _report(**overrides):
    values = {
        "name": "Fixture",
        "source_mesh": "FixtureMesh",
        "vertices": 4,
        "edges": 3,
        "faces": 1,
        "triangles": 1,
        "boundary_edges": 0,
        "boundary_loop_count": 0,
        "boundary_chain_component_count": 0,
        "boundary_branch_vertices": 0,
        "loose_edges": 0,
        "loose_vertices": 0,
        "zero_length_edges": 0,
        "non_finite_coordinates": 0,
        "non_manifold_edges": 0,
        "overconnected_edges": 0,
        "inconsistent_winding_edges": 0,
        "degenerate_faces": 0,
        "disconnected_components": 1,
        "coincident_vertex_candidates": None,
        "duplicate_detection_status": "not_requested",
    }
    values.update(overrides)
    return values


def test_repair_memory_estimate_increases_with_mesh_size():
    small = repair.estimate_repair_memory_mib(vertices=10, edges=12, faces=4, corners=12)
    large = repair.estimate_repair_memory_mib(
        vertices=100_000, edges=200_000, faces=100_000, corners=300_000
    )
    assert small > 10
    assert large > small


def test_open_boundaries_are_review_findings_not_automatic_repairs():
    issues = repair._make_issues(_report(boundary_edges=12))
    assert len(issues) == 1
    assert issues[0]["category"] == "open_boundaries"
    assert issues[0]["severity"] == "review"
    assert "intentional" in issues[0]["recommended_action"]
    json.dumps(issues)


def test_new_candidate_findings_have_confidence_risk_and_element_indices():
    issues = repair._make_issues(_report(
        exact_duplicate_faces=2,
        duplicate_face_sample=[7, 9],
        near_duplicate_vertex_candidates=1,
        near_duplicate_vertex_sample_pairs=[[2, 8]],
    ))
    by_category = {issue["category"]: issue for issue in issues}
    duplicate = by_category["exact_duplicate_faces"]
    assert duplicate["classification"] == "ambiguous"
    assert duplicate["element_type"] == "face"
    assert duplicate["element_indices"] == [7, 9]
    assert duplicate["automatic_repair_permitted"] is False
    nearby = by_category["near_duplicate_vertices"]
    assert nearby["classification"] == "ambiguous"
    assert nearby["element_indices"] == [2, 8]
    assert nearby["expected_risks"]
    json.dumps(issues)


def test_analyze_only_report_declares_unrun_checks_and_no_geometry_changes():
    dependencies = {
        "modifiers": [],
        "vertex_group_count": 0,
        "shape_keys": {"present": False},
        "animation": {"present": False},
    }
    job = {
        "name": "Fixture",
        "before": _report(),
        "asset_dependencies": dependencies,
        "blender_version": "5.2.3 LTS",
        "forgemcp_version": "0.2.49-alpha.1",
    }
    result = repair._build_analysis_result(job)
    assert result["analysis_only"] is True
    assert result["verification_results"]["source_modified"] is False
    assert result["verification_results"]["self_intersections"] == "NOT_RUN"
    assert result["verification_results"]["animation_deformation"] == "NOT_RUN"
    json.dumps(result)


def test_supported_cleanup_can_only_report_review_required_with_unverified_checks():
    job = {
        "name": "Fixture",
        "candidate": SimpleNamespace(name="Fixture_REPAIRED"),
        "blender_version": "5.2.3 LTS",
            "forgemcp_version": "0.2.49-alpha.1",
        "before": _report(),
        "operations": {"removed_degenerate_faces": 0, "removed_isolated_vertices": 0},
        "started": 100.0,
        "estimated_memory_mib": 32,
    }
    result = repair._build_result(job, _report())
    assert result["accepted"] is True
    assert result["status"] == "REVIEW REQUIRED"
    assert result["self_intersection_check"]["status"] == "NOT_RUN"
    assert result["surface_deviation"]["status"] == "NOT_RUN"
    json.dumps(result)


def test_candidate_is_rejected_if_post_repair_topology_regresses():
    job = {
        "name": "Fixture",
        "candidate": SimpleNamespace(name="Fixture_REPAIRED"),
        "blender_version": "5.2.3 LTS",
            "forgemcp_version": "0.2.49-alpha.1",
        "before": _report(),
        "operations": {"removed_degenerate_faces": 1, "removed_isolated_vertices": 0},
        "started": 100.0,
        "estimated_memory_mib": 32,
    }
    result = repair._build_result(job, _report(boundary_edges=1))
    assert result["accepted"] is False
    assert result["status"] == "FAILED"
    assert result["rollback"] == "candidate_removed"
    assert "boundary_edges" in result["reason"]


def test_repair_commands_are_allowlisted_and_exposed_as_typed_tools():
    allowlist = (ROOT / "server" / "core" / "connections.py").read_text(encoding="utf-8")
    tools = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
    addon = (ADDON / "__init__.py").read_text(encoding="utf-8")
    for command in ("mesh_auto_repair_start", "mesh_auto_repair_status", "mesh_auto_repair_cancel"):
        assert command in allowlist
        assert command in addon
    for command in ("mesh_diagnostics_start", "mesh_diagnostics_status", "mesh_diagnostics_cancel"):
        assert command in allowlist
        assert command in addon
    for tool in (
        "blender_mesh_auto_repair",
        "blender_mesh_auto_repair_status",
        "blender_cancel_mesh_auto_repair",
        "blender_analyze_mesh",
        "blender_mesh_analysis_status",
        "blender_cancel_mesh_analysis",
    ):
        assert f"async def {tool}(" in tools


def test_mcp_server_discovers_repair_start_status_and_cancel_tools():
    import asyncio

    from server.main import mcp

    tools = asyncio.run(mcp.list_tools())
    names = {tool.name for tool in tools}
    assert {
        "blender_mesh_auto_repair",
        "blender_mesh_auto_repair_status",
        "blender_cancel_mesh_auto_repair",
        "blender_analyze_mesh",
        "blender_mesh_analysis_status",
        "blender_cancel_mesh_analysis",
    } <= names
