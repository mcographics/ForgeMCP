from pathlib import Path

import pytest
from pydantic import ValidationError

from server.core.blueprint_tests import (
    BlueprintTestPreviewId,
    BlueprintTestPreviewRequest,
    BlueprintTestRunId,
)

ROOT = Path(__file__).resolve().parents[1]


def test_test_runner_request_models_are_closed_and_allowlisted():
    assert BlueprintTestPreviewRequest(test_id="large_graph_inspection").test_id == "large_graph_inspection"
    assert BlueprintTestPreviewRequest(test_id="scoped_patch_journal").test_id == "scoped_patch_journal"
    with pytest.raises(ValidationError):
        BlueprintTestPreviewRequest(test_id="Engine.AllTests")
    with pytest.raises(ValidationError):
        BlueprintTestPreviewRequest(test_id="large_graph_inspection", command="quit")
    with pytest.raises(ValidationError):
        BlueprintTestPreviewId(preview_id="not-a-guid", confirmation="not-a-guid")
    assert BlueprintTestPreviewId(
        preview_id="A1B2C3D4E5F60718293A4B5C6D7E8F90",
        confirmation="A1B2C3D4E5F60718293A4B5C6D7E8F90",
    ).preview_id == "A1B2C3D4E5F60718293A4B5C6D7E8F90"
    with pytest.raises(ValidationError):
        BlueprintTestPreviewId(preview_id="a" * 32, confirmation="b" * 32)
    with pytest.raises(ValidationError):
        BlueprintTestRunId(run_id="not-a-guid")
    assert BlueprintTestRunId(run_id="A1B2C3D4E5F60718293A4B5C6D7E8F90").run_id == (
        "A1B2C3D4E5F60718293A4B5C6D7E8F90"
    )


@pytest.mark.asyncio
async def test_blueprint_test_tools_are_exposed_through_the_normal_mcp_server():
    from server.main import mcp

    names = {tool.name for tool in await mcp.list_tools()}
    assert {
        "unreal_preview_blueprint_test",
        "unreal_start_blueprint_test",
        "unreal_blueprint_test_status",
    } <= names


def test_native_test_bridge_routes_only_the_two_approved_blueprint_tests():
    native = (
        ROOT / "Plugins/Forge/Source/MajesticForge/Private/ForgeBlueprintTests.cpp"
    ).read_text(encoding="utf-8")
    module = (
        ROOT / "Plugins/Forge/Source/MajesticForge/Private/MajesticForgeModule.cpp"
    ).read_text(encoding="utf-8")
    connections = (ROOT / "server/core/connections.py").read_text(encoding="utf-8")
    server = (ROOT / "server/main.py").read_text(encoding="utf-8")

    assert 'TEXT("ForgeMCP.BlueprintInspection.LargeGraphPaginationAndTrace")' in native
    assert 'TEXT("ForgeMCP.BlueprintPatches.ScopedPrimitiveJournal")' in native
    assert 'TEXT("FForgeBlueprintLargeInspectionTest")' in native
    assert 'TEXT("FForgeScopedBlueprintPatchTest")' in native
    assert 'ContainsTest(Test->RegistryName)' in native
    assert "IsApprovedDevProject(CurrentProjectFile)" in native
    assert 'TEXT("ForgeMCPDev")' in native
    assert 'StartTestByName(Test->RegistryName, 0, Test->DisplayName)' in native
    assert "FAutomationTestFramework::Get().GetCurrentTest()" in native
    assert 'TEXT("console_execution_available"), false' in native
    for command in (
        "blueprint_test_preview",
        "blueprint_test_start",
        "blueprint_test_status",
    ):
        assert f'"{command}"' in module
        assert f'"{command}"' in connections
    isolated_allowlist = server[
        server.index("ISOLATED_TOOL_ALLOWLIST = frozenset({"):
        server.index("ISOLATED_LANDSCAPE_TOOL_ALLOWLIST = frozenset({")
    ]
    assert "unreal_start_blueprint_test" not in isolated_allowlist
