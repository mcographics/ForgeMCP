---
title: ForgeMCP Editor Crash Triage and Blueprint Runner Status
date: 2026-10-26
timezone: America/Toronto
project: ForgeMCPDev
engine: Unreal Engine 5.6.1-44394996+++UE5+Release-5.6
priority: P0
status: PARTIAL — Fab-to-TEDS startup load-order crash strongly traced; temporary workaround verified; permanent plugin fix open
---

# ForgeMCP Editor Crash Triage and Blueprint Runner Status

Updated October 26, 2026 at 14:04 EDT. Project: ForgeMCP / ForgeMCPDev. Engine: Unreal Engine 5.6.1.

## Crash and recovery

Crash artifact: `Saved/Crashes/UECC-Windows-43B51B9A4DF67A93224C89BAC43FA4DC_0000/`, Crash GUID `UECC-Windows-43B51B9A4DF67A93224C89BAC43FA4DC`, written at 13:24:51 EDT. CrashContext reports process ID 8112 and an assertion in `FModuleManager::GetModuleChecked<FLevelEditorModule>()`: `TedsOutliner::FTedsOutlinerModule::StartupModule()` requested `LevelEditor` while it was unloaded. The recorded startup command line did not include a Fab exclusion. The stack identifies the immediate failing call. The project/plugin dependency chain below ties the trigger to Fab enabling TEDS Editor Data Storage Features; the precise engine module-ordering defect remains in Epic plugin startup.

## Startup dependency-chain diagnosis

Read-only inspection of the exact installed UE 5.6.1 descriptors found a direct trigger chain:

1. `ForgeMCPDev.uproject` explicitly enables `Fab`.
2. The installed `Engine/Plugins/Fab/Fab.uplugin` is version `0.0.9`; it declares `EditorDataStorageFeatures` as an enabled plugin dependency. The Fab module itself is marked `PostDefault`, but this does not defer the dependent plugin's modules.
3. `Engine/Plugins/Experimental/EditorDataStorageFeatures/EditorDataStorageFeatures.uplugin` contains the `TedsOutliner` Editor module and leaves its loading phase unspecified. UE 5.6.1 `FModuleDescriptor` defaults an omitted phase to `Default`.
4. `TedsOutliner::StartupModule()` immediately calls `RegisterLevelEditorTedsOutlinerTab()`. That function calls `FModuleManager::GetModuleChecked<FLevelEditorModule>("LevelEditor")`, matching the supplied stack. At this startup point `LevelEditor` is not loaded, so the check asserts.

This is a Fab → EditorDataStorageFeatures → TedsOutliner load-order failure in the official UE 5.6.1 plugin set. It happens during startup module loading, before Blueprint runner work. The recovered Editor launched with `-DisablePlugins=Fab` and remains responsive, confirming that as a working session-level workaround. The project still has Fab enabled, so a normal launch without that argument can reproduce the crash. No project setting or installed Engine file has been changed. A permanent choice must either disable Fab for this project or use an Epic-corrected compatible Fab/TEDS/Engine build; availability of such a correction has not been verified.

The current Editor is a separate, recovered process. `forge_list_sessions` discovered connected session `unreal-30936`; `unreal_project_info` on that same session reports project `G:/Unreal Engine Projects/ForgeMCP/ForgeMCPDev.uproject`, UE 5.6.1, `/Game/Levels/TestArea.TestArea`, and PIE off. PID 30936 is responsive and its command line uses the official UE 5.6.1 install with temporary `-DisablePlugins=Fab`. No persistent project or engine configuration change was made. This confirms a usable Editor session now; it does not establish a permanent fix for the startup assertion.

A complete read-only dirty-package snapshot inspected 1,288 loaded packages and found one dirty package: `/Script/SlateCore` (engine script). No dirty project Content package was present in that loaded-object inventory. The scope is loaded packages only.

## Blueprint runner changes and verification

The native runner used Unreal Automation Framework class registry keys to start the two exact allowlisted tests while retaining their dotted display names for the MCP contract. The runner DLL was successfully built with official UE 5.6.1; resulting `UnrealEditor-MajesticForge.dll` SHA-256: `EE43D1249622D7A94D566BAB79A72083D114C5DE1D50261FA77434EBE1858C11`.

The Python bridge schema now accepts Unreal's uppercase 32-character GUID strings. The full Python suite passed (`571 passed`); Ruff and `git diff --check` passed. The source-server stdio client discovered the expected bounded preview/start/status tools.

Two exact allowlisted tests were then run in the live Editor:

| Test | Result | Evidence |
| --- | --- | --- |
| `ForgeMCP.BlueprintInspection.LargeGraphPaginationAndTrace` | FAIL at runner level | Run `7585378E401ADAA0B65B9A905F1BE4AA`; 1.262 s; zero test errors/warnings/events; runner error: `Unreal Automation Framework left test mode before the run completed.` Result: `Saved/ForgeMCP/BlueprintTests/7585378E401ADAA0B65B9A905F1BE4AA.json`. |
| `ForgeMCP.BlueprintPatches.ScopedPrimitiveJournal` | PASS | Run `056C387E46A07BA9F79AA7A1486A3E4C`; 2.389 s; zero test errors/warnings; three informational events. Result: `Saved/ForgeMCP/BlueprintTests/056C387E46A07BA9F79AA7A1486A3E4C.json`. |

The passing journal test created its persistent disposable fixture at `/Game/ForgeMCPTests/BlueprintPatches/BP_Scoped_60E069A747FFB32BEAC893B26EB1F07A`. Its saved package is present on disk and clean in the Editor. The test log includes a required-array compiler diagnostic used as an intentional failure-path check; the automation test itself passed. The fixture remains as test data and has not been deleted.

The large-graph run's test-mode exit is not an Editor crash: the current Editor process remains connected and responsive. The runner's unexpected early test-mode exit still needs root-cause investigation before claiming large-graph native acceptance.

## Status by gate

| Gate | Result | Evidence |
| --- | --- | --- |
| Crash classification | PASS | CrashContext and crash log identify the assertion and `TedsOutliner` stack. |
| Current Editor identity and responsiveness | PASS | Session rediscovery, matching `unreal_project_info`, responsive PID 30936. |
| Temporary startup workaround | PARTIAL | One recovered session is running with `-DisablePlugins=Fab`; permanence and cause are unverified. |
| Dirty loaded package inventory | PASS | 1,288 inspected; only `/Script/SlateCore` dirty. |
| Python bridge verification | PASS | 571 tests, Ruff, diff check, and stdio tool discovery. |
| Native scoped journal test | PASS | Run JSON and live Editor log. |
| Native large-graph test | FAIL / INVESTIGATING | Runner ended test mode before its own completion; run JSON has no automation error events. |
| Blueprint save/reload acceptance | NOT ESTABLISHED | The journal fixture was saved, but independent reload and the broader required matrix remain open. |
| Production ViperBP | UNTOUCHED | No Viper project asset was opened or modified. |

## Next action

Keep the current single Editor session stable. Investigate the automation framework transition that ended test mode during the large-graph test, using the run result and runner/test source. Make any runner change only after identifying the cause, then use the authorized orderly close/build/reopen workflow and rerun the exact bounded test. Do not treat the passing journal test as large-graph acceptance, disk-backed reload proof, or authorization to edit ViperBP. Keep the Fab exclusion temporary until the startup failure is separately reviewed.

## Evidence paths

- Crash log: `Saved/Crashes/UECC-Windows-43B51B9A4DF67A93224C89BAC43FA4DC_0000/ForgeMCPDev.log`
- Crash context: `Saved/Crashes/UECC-Windows-43B51B9A4DF67A93224C89BAC43FA4DC_0000/CrashContext.runtime-xml`
- Current Editor log: `Saved/Logs/ForgeMCPDev.log`
- Native test results: `Saved/ForgeMCP/BlueprintTests/`
- Runner source: `Plugins/Forge/Source/MajesticForge/Private/ForgeBlueprintTests.cpp`
- Python runner contract: `server/core/blueprint_tests.py` and `tests/test_blueprint_test_runner_contract.py`
- Broader acceptance record: `ForgeMCP_Encyclopedia/03_Development_Reports/ForgeMCP_Blueprint_Automation_Runner_2026-10-26.md`

## Follow-up source inspection — 13:59 EDT

Read-only inspection of the official UE 5.6.1 `AutomationTest.cpp` confirms `StartTestByName` will stop an already-active automation test before starting another, and `StopTest` is what clears `GIsAutomationTesting`. The ForgeMCP test fixture sources do not call `StopTest` or enqueue latent automation commands; the bounded runner is the only project/plugin `StartTestByName` call found. Engine source also contains its own automation command parser. This narrows the failure to an automation-framework state transition during the live run, but does not identify who initiated that transition. The Editor log contains no matching `LogAutomationTest` entries for either run, so current evidence cannot identify the trigger. A root-cause claim or retry would be premature. Next diagnostic step is to add a narrowly scoped end-of-test observer that records whether the runner initiated the stop and captures the call stack, then rebuild/reopen through the same single-Editor workflow before repeating only the allowlisted large-graph test.



