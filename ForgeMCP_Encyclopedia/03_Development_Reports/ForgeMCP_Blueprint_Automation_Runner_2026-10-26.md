---
title: Blueprint Automation test runner implementation
created: 2026-10-26
timezone: America/Toronto
status: Partial - native build and runtime activation pending
---

# Blueprint Automation test runner implementation

Date: October 26, 2026. Project: ForgeMCP / ForgeMCPDev. Engine: Unreal Engine 5.6.1. Priority: P0.

## Session and build identity

The existing ForgeMCPDev session was checked before implementation. ForgeMCP reported session `unreal-30776`, PID 30776, UE `5.6.1-44394996+++UE5+Release-5.6`, project file `G:/Unreal Engine Projects/ForgeMCP/ForgeMCPDev.uproject`, active level `/Game/Levels/TestArea.TestArea`, PIE stopped, and native adapter `0.2.17-alpha.1`. The loaded module path is `G:\Unreal Engine Projects\ForgeMCP\Plugins\Forge\Binaries\Win64\UnrealEditor-MajesticForge.dll`, SHA-256 `C6C71E9BF4568747AEC408E17A8FA3DC43EF66CFA15398978812400D68FCA6DA`.

The source descriptor still says `0.2.17-alpha.1`; that is the current source tree label, not a build identity for these edits. The loaded binary predates this runner. No native build or Editor restart occurred.

## Problem addressed

The two needed native tests already existed:

- `ForgeMCP.BlueprintInspection.LargeGraphPaginationAndTrace` creates a transient 1,001-node Blueprint fixture.
- `ForgeMCP.BlueprintPatches.ScopedPrimitiveJournal` creates a unique disposable package below `/Game/ForgeMCPTests/BlueprintPatches`, compiles and patches it, then verifies restoration against semantic state and saved bytes.

The normal MCP catalog had no supported Automation Framework runner. Existing `editor_test_*` commands cover separate UDS helper compilation and Phase6C PIE operations. They do not run Blueprint Automation tests. The new interface closes the command-path gap without exposing a general test name, console, Python, or arbitrary native command route.

## Implementation

The new native `FForgeBlueprintTests` handler allows only the two test IDs above and requires the project-local `ForgeMCPDev` project. It refuses preview or start during PIE, when another Unreal test is active, or when the named Automation test is unavailable. A one-use preview captures the test, project and Editor world; start requires `confirmation == preview_id` and rechecks those identities. Tests run through `FAutomationTestFramework` on the Editor game thread, with latent/network work advanced by the module ticker and a 900-second cap. Results include test name, project, pass/fail state, duration, warning/error totals and bounded event messages. A JSON record is written to `Saved/ForgeMCP/BlueprintTests/<run_id>.json`.

The Python MCP layer exposes preview, start and status tools with strict Pydantic schemas. The mutating start tool has mutation annotations and matching-preview validation. The native command allowlist and dispatch, health capabilities, module tick, and `AutomationTest` build dependency are wired. The isolated-host MCP profile does not expose the test-start tool.

## Files changed

- `Plugins/Forge/Source/MajesticForge/Private/ForgeBlueprintTests.h` (new)
- `Plugins/Forge/Source/MajesticForge/Private/ForgeBlueprintTests.cpp` (new)
- `Plugins/Forge/Source/MajesticForge/Private/MajesticForgeModule.cpp`
- `Plugins/Forge/Source/MajesticForge/MajesticForge.Build.cs`
- `server/core/blueprint_tests.py` (new)
- `server/core/connections.py`
- `server/main.py`
- `tests/test_blueprint_test_runner_contract.py` (new)
- `tests/test_mcp_stdio.py`
- This report.

## Verification

| Gate | Result | Evidence |
| --- | --- | --- |
| Actual project/session identity | PASS | Live `forge_list_sessions`, `unreal_project_info`, and `unreal_blueprint_capabilities` for `unreal-30776`. |
| Python schema and tool contract | PASS | `pytest tests -q`: 571 passed in 22.05 seconds. Includes stdio discovery, strict test IDs, exact confirmation, native command allowlist and isolated-host exposure checks. |
| Python lint | PASS | Ruff on changed Python files: all checks passed. |
| Patch formatting | PASS | `git diff --check` passed. |
| Native compile/link | NOT RUN | The current Editor has the destination plugin DLL loaded. Replacing it while loaded is unsafe. |
| New MCP tools in the running Editor | BLOCKED | The loaded binary predates the source changes; no claims of live native dispatch are made yet. |
| Native Blueprint test execution | BLOCKED | Requires compiling the new module and activating it in the existing ForgeMCPDev Editor. No test was run by this source-only handler. |
| Niagara/Cascade/template authoring or persistence | NOT IMPLEMENTED by this change | Those remain separate Blueprint authoring acceptance gates. |

The full Python suite initially caught its expected-tool catalog and mutation-annotation lists needing updates for the new start tool. Those contract fixtures were updated; the final full run passed.

## Files and project state

Only the source/test changes listed above and dated Encyclopedia reports were written. No ForgeMCPDev Content, Viper project, production plugin binary, Engine file, or Editor setting was modified. No Editor was launched, restarted, closed, or terminated. Working-tree status before documentation: implementation changes were uncommitted source changes on top of commit `1d82e781`.

## Required activation procedure

The following one-time procedure is prepared but not executed because the project instructions require explicit authorization before reactivating a newly compiled native module:

1. Recheck `unreal-30776` identity, PIE state, and a complete loaded dirty-package inventory. If project Content is dirty, stop and ask for owner disposition; do not save or discard it.
2. With the owner authorization, close the current ForgeMCPDev Editor normally through its existing window. Wait for PID 30776 to exit; do not force terminate it. Record pre-build plugin binary hashes and preserve a recoverable copy.
3. Build the existing `ForgeMCPDevEditor Win64 Development` target using the installed official UE 5.6.1 toolchain and existing project path. The earlier successful native build used conservative UBT flags and `-DisablePlugin=Cargo`; use the recorded build workflow, capture the complete log, and verify final target exit status and module hash.
4. Reopen only ForgeMCPDev in the existing Editor workflow, on the same TestArea level. Confirm UE/project/PID/PIE identity, plugin load path/version/hash, tool catalog and Blueprint capability response. Do not launch a second Editor.
5. Run each named test using MCP preview → one-use start → status polling. Preserve each JSON evidence file and the Editor automation log. Confirm disposable fixture cleanup/state, dirty Content and package hashes before proceeding to the broader authoring work.

Authorization is pending only for the orderly close, rebuild that replaces the loaded plugin binary, and reopen required by steps 2–4. The source implementation and Python verification are complete; native build, tool activation, and both native tests remain open. Do not deploy this development change to another project.

## Next work

After native activation and test acceptance, continue with reusable graph node creation/removal, component-template and inherited override support, typed Niagara and supported Cascade authoring, explicit Blueprint save, independent disk-backed reload, and runtime tests on disposable fixtures. Keep the Viper production project out of scope.
