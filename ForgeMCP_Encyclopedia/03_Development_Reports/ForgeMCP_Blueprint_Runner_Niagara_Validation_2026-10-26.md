---
title: Blueprint Runner and Niagara Template Validation
created: 2026-10-26
timezone: America/Toronto
status: Partial - runner lifecycle and Niagara authoring gates remain open
---

# Blueprint Runner and Niagara Template Validation

Date: October 26, 2026 (America/Toronto). Project: ForgeMCP / ForgeMCPDev. Engine: Unreal Engine 5.6.1. Scope: native Blueprint runner acceptance and reusable Niagara component-template readiness. No Viper production asset was inspected or modified.

## A. Authenticated session and environment

| Gate | Result | Evidence |
| --- | --- | --- |
| Active ForgeMCP session identity | PASS | `forge_list_sessions` returned connected `unreal-30936`, PID 30936, adapter `0.2.17-alpha.1`, Engine `5.6.1-44394996+++UE5+Release-5.6`. |
| Project and Editor context | PASS | A request to `unreal_project_info` on that same explicit session returned `ForgeMCPDev`, `G:/Unreal Engine Projects/ForgeMCP/ForgeMCPDev.uproject`, `/Game/Levels/TestArea.TestArea`, PIE off. |
| Existing Editor responsiveness | PASS | The authenticated session answered project, capability, dirty-package and Editor-log requests. Windows process 30936 exists at `G:/Program Files/EpicGames/UE_5.6/Engine/Binaries/Win64/UnrealEditor.exe`. |
| Fab workaround | PASS | The process command line contains `-DisablePlugins=Fab`. `ForgeMCPDev.uproject` still has Fab enabled. No permanent project or Engine configuration was changed. |
| Dirty loaded package gate | PASS | Read-only inventory inspected 1,290 loaded packages and found only `/Script/SlateCore` dirty, classified as an engine script package. No dirty project Content package was observed. This inventory covers loaded packages only. |
| Existing fixtures and evidence | PASS | Two persistent disposable journal fixtures are present under `/Game/ForgeMCPTests/BlueprintPatches`; four runner JSON records are present under `Saved/ForgeMCP/BlueprintTests`. The large-graph test constructs its own transient 1,001-node fixture and does not save it. |
| Current caller tool exposure | BLOCKED | The live adapter health lists `blueprint_test_preview`, `blueprint_test_start`, and `blueprint_test_status`, but those names are absent from the current connected ForgeMCP tool catalog. Native capability metadata is not proof that those commands are exposed to the current client. |

## B. Automation runner findings

The first large-graph run, `7585378E401ADAA0B65B9A905F1BE4AA` (local result file time 13:48:42), ended `failed` after 1.2617 seconds. It recorded zero assertion errors, zero warnings and no events. Its runner error was `Unreal Automation Framework left test mode before the run completed.` The failure is at the runner/framework lifecycle check in `FForgeBlueprintTests::Tick()`, not a recorded graph pagination assertion. The available JSON and log evidence do not identify the code path that ended automation mode; the initiator remains unresolved.

The same large-graph test later produced `F7FE2B8E443E3A3551C3E38300C48097` (14:39:21): native result `passed`, duration 12.2348 seconds, zero errors and zero warnings. This is affirmative evidence that the native fixture and graph assertions can pass. However, the MCP `blueprint_test_start` call timed out with `Native request unavailable: unreal blueprint_test_start timeout` / `Editor did not respond before the deadline.` The caller did not receive the `run_id`, so it could not observe completion through the intended status command. The JSON result was written by the native runner after the caller timed out.

Official UE 5.6.1 source inspection explains the response behavior: `FAutomationTestFramework::StartTestByName()` calls `InternalStartTest()`, which directly invokes `CurrentTest->RunTest(Parameters)` before returning. The 12.23-second native runtime therefore blocks the MCP start handler long enough for its caller to time out. This is a confirmed synchronous orchestration/response-handling defect. It does not establish the cause of the earlier automation-mode exit, and no timeout increase or automatic retry was made.

One test-selection mistake occurred during this validation: a `runpy.run_path()` result dictionary was edited in an attempt to select only the scoped journal test, but that did not modify the loaded module globals. The runner consequently executed the large-graph test. Its result is the explicit `F7FE...` native PASS above, while the start-call timeout is retained as a failure of end-to-end observation. No production asset or source file was changed by this mistake. The following scoped test was selected through a correctly imported module namespace.

The scoped journal run, `BC0BC0154E2C6674C6C34588B868042B` (14:41:44), completed through preview/start/status and recorded `passed`, duration 4.1574 seconds, zero errors and zero warnings. Its events identify the unique persistent disposable fixture and the exercised compiler-failure and injected rollback/refusal paths. The earlier journal run `056C387E46A07BA9F79AA7A1486A3E4C` also passed. These are scoped-journal regression results; they do not verify a generic Blueprint save/reload API.

### Runner acceptance gates

| Gate | Result | Evidence / limit |
| --- | --- | --- |
| Large-graph native inspection and pagination | PASS | Run `F7FE...`: explicit native PASS with zero errors/warnings. The test covers 1,001 unique nodes, page traversal, filters, traces, stale cursors and invalid identities. |
| Original runner-mode failure | FAIL | Run `7585378...` failed at the runner lifetime check. Its trigger is unresolved. |
| Start request and observable result lifecycle | BLOCKED | `StartTestByName()` executes the test body synchronously. The 12.23-second run exceeded the MCP response deadline, losing the caller's run handle despite a native result file. |
| Scoped primitive journal regression | PASS | Run `BC0...` completed through the intended MCP preview/start/status path; zero errors and warnings. |
| Runner code correction for asynchronous/bounded execution | NOT EXECUTED | No source changes or native build were made in this validation. A bounded latent execution design and framework end-event instrumentation need implementation and acceptance before claiming the orchestration defect is fixed. |

## C. Niagara component-template capability

Current `unreal_blueprint_capabilities` reports `component_template_mutation` as `PARTIAL`, limited to SCS mobility and static-mesh material slots. It reports `Blueprint_component_Niagara_system_assignment` as `UNSUPPORTED` (`Not implemented.`). `Blueprint_asset_save_reload` is also `UNSUPPORTED`.

No Niagara disposable fixture test was run. Discovery of Niagara templates, stable component references, Niagara System assignment preview/apply, negative authorization/asset tests, preservation checks, and save/reload readback are all **BLOCKED** by the missing native capability and the current client tool exposure gap. The existing editor capabilities do not expose a verified template assignment route. No Niagara System was assigned or assumed, and no ViperBP component was read or edited.

### Niagara and persistence gates

| Gate | Result | Evidence / limit |
| --- | --- | --- |
| Niagara component discovery and current System readback | BLOCKED | No reusable template-level Niagara inspection capability was accepted in this session. |
| Scoped Niagara System assignment preview/apply | BLOCKED | Adapter capability explicitly says unsupported. |
| Niagara negative tests and unrelated-property preservation | NOT EXECUTED | No Niagara test fixture or mutation interface is available. |
| Generic Blueprint asset save and independent reload | BLOCKED | Capability explicitly says unsupported. Persistent journal fixture bytes are not proof of a general save/reload state machine. |
| PIE runtime behavior | NOT EXECUTED | There is no verified Niagara template edit to exercise; PIE remained stopped. |

## D. Regression and source-control state

The Python suite and source checks were run before the native automation runs, with no code changes made afterward during this validation:

| Check | Result |
| --- | --- |
| `.venv\\Scripts\\python.exe -m pytest tests -q` | PASS — 571 passed in 62.02 seconds. |
| `.venv\\Scripts\\python.exe -m ruff check server tests` | PASS. |
| `git diff --check` before report/index edits | PASS. |
| `git diff --check` after report/index edits | PASS (checked before finalizing this record). |
| New native compile/link | NOT EXECUTED. |
| Niagara template, save/reload and PIE automation | NOT EXECUTED. |

Pre-existing working-tree changes observed at task preflight (these were present before this report or index update):

- Modified: `Plugins/Forge/Source/MajesticForge/MajesticForge.Build.cs`
- Modified: `Plugins/Forge/Source/MajesticForge/Private/MajesticForgeModule.cpp`
- Modified: `server/core/connections.py`
- Modified: `server/main.py`
- Modified: `tests/test_mcp_stdio.py`
- Untracked: `Plugins/Forge/Source/MajesticForge/Private/ForgeBlueprintTests.cpp`
- Untracked: `Plugins/Forge/Source/MajesticForge/Private/ForgeBlueprintTests.h`
- Untracked: `server/core/blueprint_tests.py`
- Untracked: `tests/test_blueprint_test_runner_contract.py`
- Untracked pre-existing reports: `ForgeMCP_Blueprint_Authoring_Audit_2026-10-26.md`, `ForgeMCP_Blueprint_Automation_Runner_2026-10-26.md`, and `ForgeMCP_Editor_Crash_Triage_2026-10-26.md`.

No ForgeMCP C++ or Python source was changed in this validation. This new report and a dated entry in `00_Master_Index/Latest_Development_Updates.md` are the only local documentation edits. No files were deleted; no commit or push was made.

Trello synchronization: **PASS** — added the validation outcome and next actions as a comment to the existing `Blueprint infrastructure — remaining gates before ViperBP` card (`https://trello.com/c/FxLn5ozK`).

## E. ViperBP production readiness

| Gate | Result |
| --- | --- |
| Fresh Viper Editor/session and asset identity | NOT EXECUTED |
| Bounded ViperBP graph/component inspection | NOT EXECUTED |
| Niagara acceleration/deceleration/boost preview | BLOCKED |
| ViperBP production asset modification | NOT EXECUTED — prohibited by this task. |
| ViperBP readiness for approved production editing | BLOCKED |

No fresh Viper asset findings are claimed. ViperBP remains untouched. Production readiness is **BLOCKED** until the runner lifecycle and client exposure are corrected, reusable Niagara template editing passes disposable fixture gates, and generic Blueprint save/reload is independently verified.

## F. Recommended next action

1. Repair the test-start lifecycle so the MCP start handler returns an observable `run_id` promptly and bounded latent batches advance the large test on the Editor game thread. Add explicit automation end-state ownership/diagnostics so an unexpected `GIsAutomationTesting` transition reports who ended the run. Do not suppress the failure or add a blind timeout/retry.
2. Build and activate that source only through the already approved single ForgeMCPDev Editor workflow; expose preview/start/status in the owning client tool catalog and verify the returned run ID/status against the saved JSON.
3. Implement typed Niagara component-template discovery and System assignment on disposable fixtures, including authorization failure cases and unrelated-state fingerprints. Then implement explicit save plus independent disk-backed reload and verify exact before/after component references and asset paths.
4. Run bounded PIE only after template, compile, save and reload gates pass. Keep ViperBP untouched until the full fixture evidence and an exact Viper change preview are reviewed and separately authorized.

