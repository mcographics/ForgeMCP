# ForgeMCP — Unreal Engine Source Integration Preparation

Date: 2026-10-26  
Engine: Unreal Engine 5.6.1  
Repository: G:/Unreal Engine Projects/ForgeMCP  
Scope: read-only source discovery and source-to-capability preparation  
Status: source discovery complete; no engine or ForgeMCP source implementation was changed

## Purpose

This report continues the [Universal Unreal Control Architecture and Capability Roadmap](ForgeMCP_Universal_Unreal_Control_Architecture_and_Capability_Roadmap_2026-10-26.md). It records the installed engine source that is available to the active ForgeMCPDev workflow, the source interfaces relevant to planned capabilities, ForgeMCP's current module dependencies, and the implementation and validation sequence.

This is API research, not a claim that ForgeMCP can already perform the listed operations. Engine source presence does not expose an API to MCP or prove that an operation compiles, is safe for a target asset, persists to disk, or works at runtime.

## A. Verified engine installation and source version

The active session was rediscovered through ForgeMCP and checked with unreal_project_info using the same session ID.

| Check | Result |
| --- | --- |
| Connected ForgeMCP session | unreal-30936, PID 30936 |
| Project | ForgeMCPDev |
| Project file | G:/Unreal Engine Projects/ForgeMCP/ForgeMCPDev.uproject |
| Current level and PIE | /Game/Levels/TestArea.TestArea; PIE off |
| Running Editor executable | G:/Program Files/EpicGames/UE_5.6/Engine/Binaries/Win64/UnrealEditor.exe |
| Installed source root | G:/Program Files/EpicGames/UE_5.6/Engine/Source |
| Build.version | Major 5, Minor 6, Patch 1; changelist 44394996; branch ++UE5+Release-5.6 |
| Session-reported engine | 5.6.1-44394996+++UE5+Release-5.6 |

The running Editor executable and Engine/Build/Build.version resolve to the same installed UE 5.6.1 build and changelist reported by the active session. No separate engine installation, external source checkout, GitHub clone, or download was used or is currently required for the source discovery described here.

The ForgeMCP plugin descriptor records EngineVersion 5.6.0, while the connected Editor is 5.6.1. The plugin is loaded successfully in the current 5.6.1 session, but this metadata is not a substitute for compiling each future change against the exact editor target. The descriptor limits supported target platforms to Win64 and declares MajesticForgeRuntime as a Runtime module and MajesticForge as an Editor module loaded at PostEngineInit.

## B. Installed source availability

The installed Engine/Source, Engine/Plugins, Runtime, Editor, and Developer roots exist. Source files, public or class headers, private implementation files, and module Build.cs files were found for each requested area below.

| Requested area | Installed source location | Availability |
| --- | --- | --- |
| Runtime | Engine/Source/Runtime | Present |
| Editor | Engine/Source/Editor | Present |
| Developer | Engine/Source/Developer | Present |
| Engine plugins | Engine/Plugins | Present |
| AssetTools | Engine/Source/Developer/AssetTools | Present; public IAssetTools.h and AssetToolsModule.h plus Private implementation |
| BlueprintGraph | Engine/Source/Editor/BlueprintGraph | Present; K2 node headers and implementation |
| Kismet | Engine/Source/Editor/Kismet and Engine/Source/Editor/UnrealEd | Present; BlueprintEditorModule.h and public KismetEditorUtilities.h |
| Niagara | Engine/Plugins/FX/Niagara/Source/Niagara and NiagaraEditor | Present; runtime and Editor modules |
| Cascade | Engine/Plugins/FX/Cascade/Source/Cascade, plus Engine particle component source | Present; Cascade plugin declares an Editor module |
| Sequencer | Engine/Source/Editor/Sequencer and Engine/Plugins/MovieScene/SequencerScripting | Present; public ISequencer and scripting extension headers |
| MovieScene and LevelSequence | Engine/Source/Runtime/MovieScene and Engine/Source/Runtime/LevelSequence | Present; public sequence, track, section, and LevelSequence headers |
| Animation | Engine/Source/Runtime/Engine animation headers and Editor/AnimGraph, AnimationBlueprintEditor, Persona | Present |
| Materials | Engine/Source/Runtime/Engine/Public/Materials and Engine/Source/Editor/MaterialEditor | Present |
| Landscape | Engine/Source/Runtime/Landscape and Engine/Source/Editor/LandscapeEditor | Present |
| World Partition | Engine/Source/Runtime/Engine/Public/WorldPartition and Engine/Source/Editor/WorldPartitionEditor | Present |
| Asset Registry | Engine/Source/Runtime/AssetRegistry | Present; public IAssetRegistry and AssetRegistryModule headers |

No missing source root was found among these requested areas. This confirms source availability for API discovery; it does not assert that every private engine implementation detail is stable, exported, or suitable for a third-party plugin dependency.

## C. Source-to-capability map

The public headers below are integration entry points to investigate. Private implementation paths can help explain engine behavior, but ForgeMCP should not include private engine headers or call internal implementation details as though they were stable plugin APIs.

| Capability area | Engine modules and interfaces found | Public/private boundary | Current ForgeMCP status and integration implication |
| --- | --- | --- | --- |
| Asset discovery and dependencies | Runtime AssetRegistry: IAssetRegistry, AssetRegistryModule; APIs include asset queries and dependency/referencer reads | Public module interface under AssetRegistry/Public | ForgeMCP already depends on AssetRegistry and provides bounded asset search. A general dependency/referencer API and complete identity model are still needed. |
| Asset creation and duplication | Developer AssetTools: IAssetTools, AssetToolsModule; CreateAsset and DuplicateAsset | Public interfaces under AssetTools/Public; implementation under Private | AssetTools is not in MajesticForge.Build.cs. Add it only when a typed, previewed asset-family operation requires it; arbitrary deletion or migration is not implied by these interfaces. |
| Blueprint classes and graph authoring | Runtime Engine Blueprint types; Editor BlueprintGraph node classes; Kismet, KismetCompiler, UnrealEd utilities such as FKismetEditorUtilities::CompileBlueprint | Public/class headers exist; node and compiler implementation details also reside under Private | MajesticForge already depends on BlueprintGraph, KismetCompiler and UnrealEd. ForgeMCP has bounded inspection and narrow graph editing, but generic Blueprint authoring and existing-asset persistence remain incomplete. |
| Niagara components and systems | Niagara runtime module: UNiagaraComponent in NiagaraComponent.h, UNiagaraSystem; SetAsset, GetAsset, Activate and typed SetVariableFloat are declared | Runtime APIs are in public headers; NiagaraEditor provides authoring/editor APIs | Niagara and NiagaraEditor are not declared dependencies of MajesticForge. No reusable Blueprint component-template Niagara assignment provider exists. A typed adapter needs stable component identity, parameter schema inspection, system/override preservation, preview/apply, and fixture tests. |
| Cascade components | Engine UParticleSystemComponent in Engine/Source/Runtime/Engine/Classes/Particles/ParticleSystemComponent.h; SetTemplate, ActivateSystem, DeactivateSystem. Cascade plugin source is under Plugins/FX/Cascade | Component API is exported by Engine; Cascade editor module is separate | No Cascade editing tool family exists. Preserve current Cascade effects by inspecting and restoring exact template references in any future typed workflow; do not conflate the Niagara module with Cascade. |
| Sequencer and cinematics | Runtime MovieScene sequence/track/section classes; LevelSequence ULevelSequence; Editor Sequencer ISequencer; SequencerScripting sequence, binding, and track extensions | Runtime and Editor public headers are available; internal track editors and implementations are private | ForgeMCP has no Sequencer command family or MovieScene/LevelSequence/Sequencer dependency. The project descriptor enables LevelSequenceEditor, but that alone does not create MCP operations. |
| Animation Blueprints and rigs | Runtime UAnimBlueprint and UAnimInstance; Editor AnimGraph and AnimationBlueprintEditor; Persona editor modules | Runtime class headers and selected editor interfaces are public; substantial graph/editor implementation is private | No dedicated Unreal animation graph adapter is registered. Add Editor-only dependencies only for a defined typed operation and keep runtime module dependencies separate. |
| Materials | Runtime Engine UMaterial and UMaterialInterface; Editor MaterialEditor and MaterialEditingLibrary | Public class and editor-library headers found | MajesticForge already depends on MaterialEditor and supports partial graph/edit/compile/save flows. Broader node-class support and independent reload acceptance still need domain fixtures. |
| Landscape and terrain | Runtime Landscape and ULandscapeInfo; Editor LandscapeEditorModule | Public runtime and editor interfaces found | MajesticForge depends on Landscape and already has a scoped Landscape workflow. Source inspection does not change the existing separate saved/reload/visual/collision gates. |
| World Partition | Engine public WorldPartition and UWorldPartitionSubsystem interfaces; Editor WorldPartitionEditorModule | Public runtime/editor headers found | No generic World Partition editing API is exposed by ForgeMCP. Existing map and Landscape operations remain scoped to their own handlers. |
| Actors and components | Runtime Engine object, Actor, ActorComponent, scene component, reflection and package APIs; UnrealEd transaction/editor utilities | Public reflected APIs are available; editor implementation details must remain behind Editor modules | Existing actor, component-inspection and property operations are partial. Stable identities, allowed property schemas, typed hierarchy changes, and preservation checks remain necessary. |
| Saving and package lifecycle | UnrealEd and asset-family package save APIs, with package APIs in CoreUObject | Public APIs vary by operation and asset family; internal save implementation is not a general capability contract | Existing material, DataAsset, and level save operations are specialized. Existing Blueprint edits do not provide general save and independent reload. Design a shared evidence contract, but use per-domain save APIs and fixtures. |

### API accessibility rules

1. A Codex or MCP client cannot call an Unreal C++ function just because its declaration exists. ForgeMCP must compile an Editor module that depends on the owning module, validate a typed request, route to the correct loaded Editor session, and execute through an appropriate Unreal thread and lifecycle.
2. Use exported public or supported class headers from the installed engine modules. A Private source file can explain implementation but is not a supported include/dependency contract.
3. Editor-only modules belong in the Editor plugin module. Keep MajesticForgeRuntime free of dependencies on UnrealEd, BlueprintGraph, Sequencer, Persona, or other editor-only systems.
4. Optional plugin modules require project/plugin availability and load-state checks. The project currently explicitly lists LevelSequenceEditor, but does not list Niagara or Cascade in its .uproject plugin overrides. Do not change permanent plugin settings as a side effect of source discovery.
5. UObject, Blueprint, graph, component-template, and Editor mutations must run through native Editor APIs on the game thread, inside transactions and the typed preview/apply/write-scope controls required by the operation.
6. A successful compile is not proof of client exposure, runtime behavior, saved bytes, or independent reload.

## D. ForgeMCP architectural readiness

### Existing pieces to retain

- The native plugin already has Runtime and Editor modules, explicit domain handlers, and an Editor-module dispatcher.
- Python MCP operations use typed request models in many domains.
- Native command routing uses an allowlist and explicit session identity. The bridge uses loopback transport, per-session authentication, request identifiers, bounded payloads, and explicit session selection.
- Existing preview/apply workflows, stale-state checks, backups/journals, and operation receipts are useful foundations.
- The source-to-capability roadmap already distinguishes source support from compile, client, persistence, and runtime acceptance.

### Current gaps

- Capability registration remains duplicated across Python MCP wrappers, the Python native allowlist, native C++ routing, native health strings, and active client discovery.
- Current source count is 131 tools while the connected Codex catalog exposes 128. The three missing tools are unreal_blueprint_test_status, unreal_preview_blueprint_test, and unreal_start_blueprint_test.
- Native health advertises editor_test_preview, editor_test_apply, and editor_test_status, but the Python allowlist and FastMCP host have no corresponding route. The widget_tree_info and widget_hide_text health labels also do not exist as independent MCP operations.
- There is no reusable provider contract that reports required module/plugin availability, UE version, API support state, request schema version, evidence gates, and limitations.
- Long native automation work is executed synchronously today. The large 1,001-node test has a native PASS record, but synchronous StartTestByName blocked long enough to time out the caller and lose its run ID.
- Generic asset identity/reference validation, dependency graph service, Blueprint save/reload, and Niagara template editing are incomplete or unsupported.

### Minimal preparation decision

No C++ dependency or project/plugin configuration was changed in this source-preparation pass. Current available source is sufficient to design the APIs. Add a dependency only with a specific capability request, typed operation contract, fixture, and compatibility reason. In particular, do not add every engine module at once to MajesticForge.Build.cs.

## E. Capability registry implications

Extend the registry proposed by the Universal Unreal Control Architecture report with engine-source provenance. Each operation record should be able to state:

- Engine version and changelist last inspected and tested.
- Owning module and whether it is Runtime, Developer, Editor, or plugin-provided.
- Required plugin and observed enabled/loaded state.
- Public API header and symbols used; private source references for investigation only.
- Required Build.cs dependencies, kept distinct from plugin enablement.
- Python request/response schema version and native provider/command identity.
- Target asset/object identity, permission tier, bounds, validation and postconditions.
- Native/source, client exposure, build, Editor fixture, save/reload, runtime, and performance evidence independently.
- Explicit unsupported cases, such as graph type, asset subclass, optional parameter, platform, or engine version.

Derive or validate Python and native command catalogs from the registry. The command catalog should not advertise a feature if its native module is unavailable, its host wrapper is missing, or the client cannot discover it. Keep the capability status as a vector of evidence gates rather than one generic supported boolean.

## F. Source-assisted development workflow

For each requested Unreal development operation:

1. Identify the asset or Editor behavior and check the capability registry first.
2. Verify the exact ForgeMCP project/session and engine build before any live request.
3. Locate the installed public header, owning module Build.cs, plugin descriptor, implementation source, and relevant official engine tests.
4. Determine which API is public/exported and which behavior is private implementation detail. Confirm thread, transaction, object lifetime, and editor lifecycle requirements.
5. Identify existing ForgeMCP handlers, wrappers, schemas, error models, and tests before designing new infrastructure.
6. Specify a typed capability record and request/response schema, required module/plugin state, permission level, target identity, preview, validation, postconditions, and evidence gates.
7. Add a focused native provider to the Editor module with minimal module dependencies. Keep the Runtime module free of editor dependencies.
8. Expose the operation through validated Python MCP schemas and check parity against native routing, health metadata, and current-client discovery.
9. Exercise it against a disposable asset or fixture. Test bounds, stale identity, invalid types, authorization refusal, preservation, compile diagnostics, and rollback as appropriate.
10. Verify persistence with an explicit save receipt and independent disk-backed reload; test runtime behavior separately where relevant.
11. Record the source symbol, engine build, plugin version, fixture, outcomes, limitations, and unresolved gates in the Encyclopedia and capability registry.

Do not copy engine source into ForgeMCP. Link and inspect the installed engine files in place. Do not add arbitrary C++ evaluation, Python eval, console command execution, or generic UFunction invocation as a shortcut.

## G. Current Blueprint and Niagara blockers

The current Blueprint runner/Niagara validation record remains authoritative for the specific test outcomes:

- 1,001-node native fixture: PASS with zero errors/warnings, but the synchronous MCP start timed out and the caller did not receive the run ID.
- Scoped Blueprint journal fixture: PASS through preview/start/status, including the recorded failure/rollback/refusal paths.
- The earlier runner-mode failure remains unresolved; its trigger was not identified.
- The active connected client still lacks the three Blueprint test-runner tools.
- Blueprint component-template Niagara assignment is UNSUPPORTED in the native Blueprint capability registry. Niagara fixture tests, generic Blueprint save/reload, and PIE behavior were NOT EXECUTED.
- ViperBP remains untouched and is not part of this source discovery.

The exact current test and persistence evidence is preserved in [Blueprint Runner and Niagara Template Validation](../03_Development_Reports/ForgeMCP_Blueprint_Runner_Niagara_Validation_2026-10-26.md). Source discovery did not query or alter an active test run.

## H. Recommended implementation order

1. Resolve MCP/client tool parity and durable asynchronous runner operation IDs/status without disturbing the existing runner recovery workflow.
2. Complete the large-graph end-to-end acceptance path, including successful result delivery to the caller and the unresolved automation-mode failure diagnostics.
3. Implement reusable asset/object identity and reference/dependency inspection using AssetRegistry and, where justified, AssetTools.
4. Complete bounded Blueprint inspection and scoped journal regression gates, then add explicit Blueprint save and independent reload.
5. Add typed Niagara component-template discovery and assignment using the installed Niagara public API. First add the minimal Niagara dependency needed by the chosen operation; add NiagaraEditor only for authoring surfaces that require it.
6. Add disposable Niagara tests for exact original system capture/restoration, system assignment, typed parameter handling, authorization refusal, preservation, compile, save, and independent reload.
7. Add Sequencer, Animation, Cascade authoring, and other subsystem providers one at a time after their operation contracts and fixture workflows are defined.
8. Keep production Viper work outside these phases until reusable fixture evidence is complete and a separate exact production change is explicitly authorized.

## I. Validation status

This preparation pass was read-only against Unreal Engine and ForgeMCP source. It did not run builds or tests.

| Gate | Result |
| --- | --- |
| Active project/session identity | VERIFIED by forge_list_sessions and unreal_project_info on the same session |
| Engine executable and Build.version match | VERIFIED: official UE 5.6.1 build, changelist 44394996 |
| Requested source roots and principal module/header paths | VERIFIED present for the modules listed in section B |
| Public API and owning module reconnaissance | VERIFIED by installed header paths and declarations in section C |
| ForgeMCP capability implementation | Not changed; assess per existing report and current code |
| C++ build, Python tests, native fixtures | NOT RUN in this source-readiness pass |
| Niagara asset behavior and Blueprint persistence | NOT VERIFIED; the API discovery alone is not behavior evidence |
| Editor/project/plugin configuration | Not changed |
| Viper assets | Not inspected or modified |

The 2026-10-26 Blueprint runner/Niagara validation report records earlier test results separately. They remain scoped to their stated session, binary, and fixture and are not claimed as results from this source discovery.

## J. Documentation and preservation

This report supplements, and does not replace, the Universal Unreal Control Architecture and Capability Roadmap. Earlier Blueprint, runner, crash, Landscape, and recovery reports remain unchanged.

No Unreal Engine source, project asset, plugin setting, or ForgeMCP C++/Python source was changed. No Editor was launched or restarted. No isolated project was created. No tests or builds were run. No recovery checkpoint was deleted. No commit or push was made.

The only intended repository changes for this task are this dated Encyclopedia report and its two index entries. Pre-existing source, test, and report changes were preserved.

## K. Source-control baseline

The source-control state before this report was created was:

- Branch main, tracking origin/main.
- Modified before this task: ForgeMCP_Encyclopedia/00_Master_Index/ForgeMCP_Encyclopedia.md, ForgeMCP_Encyclopedia/00_Master_Index/Latest_Development_Updates.md, Plugins/Forge/Source/MajesticForge/MajesticForge.Build.cs, Plugins/Forge/Source/MajesticForge/Private/MajesticForgeModule.cpp, server/core/connections.py, server/main.py, tests/test_mcp_stdio.py.
- Untracked before this task: the four dated Blueprint authoring/runner/crash reports; ForgeBlueprintTests.cpp/.h; server/core/blueprint_tests.py; tests/test_blueprint_test_runner_contract.py; and the Universal Unreal Control Architecture report created in the previous task.

These existing changes were not overwritten, staged, reverted, or committed. The index files already contained previous documentation edits; this task adds a source-integration entry and a link.

## L. Next milestone

Start with catalog parity and durable asynchronous Blueprint-test operation IDs on the existing disposable fixture path. Complete that observability gate without interrupting the documented runner/Niagara recovery. Then implement Blueprint save/reload and the reusable Niagara component-template adapter against disposable fixtures using the verified UE 5.6.1 public APIs. Record compile, client exposure, saved/reloaded, and runtime evidence independently. Do not modify ViperBP or other Viper production assets in this milestone.

