---
title: Universal Blueprint authoring readiness audit
created: 2026-10-26
timezone: America/Toronto
status: Partial
---

# Universal Blueprint authoring readiness audit

Date: 2026-10-26 (America/Toronto). Source commit: `1d82e781`. Source plugin version: `0.2.17-alpha.1`. This record covers the existing official UE 5.6.1 installation and the already open ForgeMCPDev and Viper_Public sessions. No Editor was launched or restarted for this audit.

## Verified command path and activation

Codex's ForgeMCP connector exposes the Blueprint capabilities, graph list/page/node/trace, and graph patch preview/apply tools. The Python server defines those tools in `server/main.py`; `server/core/connections.py` allowlists their native commands. The native module dispatches them to `ForgeBlueprintInspection.cpp` and `ForgeBlueprintPatches.cpp`. The ForgeMCPDev Editor session `unreal-30776` reported project `ForgeMCPDev`, UE 5.6.1, stopped PIE, and loaded native adapter `0.2.17-alpha.1`; capability discovery succeeded. Its loaded native DLL path is the ForgeMCP project plugin. The latest log reports `Read-only local bridge ready (unreal-30776)`.

The Viper Editor session `unreal-15436` reported UE 5.6.1, `Viper_Public`, stopped PIE, and adapter `0.2.16-alpha.1`. It rejected the newer capability and graph-list commands with `command_not_allowed`. The engine-installed Marketplace plugin is `0.2.16-alpha.1` and has a different DLL hash from the `0.2.17-alpha.1` ForgeMCP project plugin. This establishes a loaded-adapter mismatch as the cause of those command rejections in Viper, rather than a missing MCP tool registration. The production DLL must not be replaced while loaded.

## Startup incident

The failed earlier startup reached `FTedsOutlinerModule::StartupModule()` and asserted while calling `GetModuleChecked<FLevelEditorModule>()`: `LevelEditor` was not loaded. This is an engine experimental-module load-order failure path, not a compilation or ForgeMCP plugin-load error. A later already running ForgeMCPDev session reached bridge readiness. The condition that changed between those startups remains unverified; no engine source or project configuration was changed here. Evidence: `Saved/ForgeBuild/ScopedBlueprintActivation-20261026T074125Z/editor-after-automation.log` and `Saved/Logs/ForgeMCPDev.log`.

## Capability and test gates

| Capability or gate | Result | Evidence / limit |
| --- | --- | --- |
| Python regression suite | PASS | `.venv/Scripts/python.exe -m pytest tests -q`: 568 passed in 29.71 seconds. |
| Full native compile/link | PASS historically | Existing dated build record: 37 actions; development DLL SHA-256 `C6C71E9BF4568747AEC408E17A8FA3DC43EF66CFA15398978812400D68FCA6DA`. No new native build was needed or run for this audit. |
| Dev adapter command discovery | PASS | Live `0.2.17-alpha.1` session accepts capability discovery. |
| Large graph inspection | PARTIAL | Prior 1,001-node native test passed on an earlier binary; not reproduced in this live session. |
| Scoped primitive patch | PARTIAL | Source and native test are linked; the 1,006-node `ForgeMCP.BlueprintPatches.ScopedPrimitiveJournal` test remains unrun. |
| General node creation/deletion | NOT TESTED / unsupported by current patch schema | Current scoped schema supports move, primitive pin default, connect, and disconnect only. |
| Blueprint component-template Niagara System edit | NOT TESTED / unsupported | Current capability registry explicitly marks Niagara System assignment unsupported. |
| General Niagara runtime SetAsset authoring | NOT TESTED / unsupported | No generic new function-call-node path is exposed in the scoped patch schema. |
| General Blueprint save and independent reload | NOT TESTED / unsupported | Current capability registry marks save/reload unsupported. Existing asset-specific saves do not satisfy this gate. |
| Viper production activation | BLOCKED | Viper has the older engine-installed adapter. No production binary replacement or Editor restart was authorized for this step. |
| ViperBP mutation and PIE | BLOCKED | Required infrastructure and preview gates have not passed; ViperBP remains untouched. |

The native automation fixture checks for dirty project Content before creating a uniquely named Blueprint under `/Game/ForgeMCPTests/BlueprintPatches`. No `BP_Scoped_` fixture was found. The MCP server does not expose a general Automation test runner, and its `editor_test_*` commands cover a different UDS/PIE workflow. The development Editor UI screenshot capture timed out, so no UI input or test execution was attempted. A live dirty-package scan found no dirty project Content in ForgeMCPDev; only `/Script/SlateCore` was dirty.

## Next implementation and maintenance gates

1. Add a reviewed, typed native Automation-test trigger to the authenticated MCP path or run the existing test from a reliably observable approved Editor UI. Keep it separate from unrestricted console execution. Run the scoped patch and inspection native tests on their disposable fixtures and preserve reports.
2. Extend scoped graph authoring for typed node creation/deletion and function-call references, with exact affected-link preview, stale-revision checks, rollback, and fixture tests.
3. Add Blueprint class-default component discovery, including SCS templates and inherited overrides. Implement typed `UNiagaraSystem` assignment with before/after preview and independent readback on disposable fixtures.
4. Add explicit Blueprint save and safe independent reload/readback, then test distinct original Niagara Systems and runtime SetAsset behavior in approved PIE.
5. Prepare a versioned engine-plugin deployment and same-Editor maintenance procedure for Viper. Obtain explicit authorization immediately before the production Editor close/reopen or loaded binary replacement. Reconfirm session identity, capability response, and read-only ViperBP graph/component inventory afterward.
6. Produce an exact ViperBP Niagara patch preview. Obtain separate explicit approval before touching ViperBP.

Files modified for this audit: this report only. No plugin source, binary, engine file, project Content, or ViperBP asset was modified. The source working tree was clean before this report.
