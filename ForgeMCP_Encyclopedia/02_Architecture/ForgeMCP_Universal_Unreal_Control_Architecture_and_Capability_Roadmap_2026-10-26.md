# ForgeMCP — Universal Unreal Control Architecture and Capability Roadmap

Date: 2026-10-26  
Engine baseline: Unreal Engine 5.6.1  
Repository: G:/Unreal Engine Projects/ForgeMCP  
Scope: read-only architecture and capability audit, including foundation operations (option 2)  
Status: PARTIAL — universal control is not implemented

## Executive summary

ForgeMCP already has a useful but uneven Unreal Editor bridge. It combines a Python FastMCP server, a token-authenticated local JSON bridge, a native Unreal Editor plugin, and domain handlers for Blueprints, actors and levels, assets and data, materials, static meshes, Landscape, collision queries, GAS inspection, and a small amount of UMG behavior. The architecture is not yet a universal or uniformly registered capability system.

This audit found several distinct capability states that must not be merged:

- The source declares 131 MCP tools: 13 Forge-level tools, 95 Unreal tools, and 23 Blender tools.
- The connected Codex tool catalog currently exposes 128 tools. It does not expose unreal_blueprint_test_status, unreal_preview_blueprint_test, or unreal_start_blueprint_test, despite those wrappers existing in server/main.py and the Blueprint-test command trio being included in the Python native allowlist.
- The current Unreal session advertises editor_test_preview, editor_test_apply, and editor_test_status in native health, and MajesticForgeModule.cpp routes them. They are absent from the Python native command allowlist and there are no FastMCP wrappers, so the normal MCP route cannot call them.
- Native health also advertises widget_tree_info and widget_hide_text, but there are no separate top-level commands with those names. Widget functionality is limited to helpers embedded in Blueprint inspection/edit paths.
- Blueprint graph inspection and narrow scoped edits are partial. Niagara assignment to Blueprint component templates, general Blueprint save/reload, and Animation Blueprint graph mutation are explicitly unsupported in the native Blueprint capability registry.
- Existing asset, material, level, Landscape, actor, and DataAsset save paths are domain-specific. They do not add up to a general asset lifecycle API.
- Sequencer, Niagara, audio, Chaos authoring, AI, input, rendering configuration, networking, and source-control operations have no first-class ForgeMCP command families in the audited catalog.

The immediate architecture objective is to make tool discovery and capability status trustworthy, stabilize the existing Blueprint fixture runner and client exposure, and add the missing foundation operations as reusable typed workflows. Broader engine coverage should be added through registered domain providers, not an unrestricted command escape hatch.

## Audit method and evidence boundary

Read-only review covered:

- Python FastMCP declarations in server/main.py.
- Native command allowlisting and session dispatch in server/core/connections.py.
- Unreal Editor plugin router, health report, module layout, and domain handlers under Plugins/Forge/Source/MajesticForge.
- Existing Encyclopedia architecture, capability, recovery, and Blueprint runner records.
- The currently connected Unreal session identity and installed UE 5.6.1 public headers relevant to Niagara, Cascade, and Sequencer.

No repository source was changed, no build or test was run, no Editor was launched or restarted, no Blueprint or other production asset was edited, and no Viper asset was touched. The document and index edits that follow this audit are documentation-only. Existing working-tree changes were present before this task; they are listed in the Git section below and were preserved.

Capability labels in this report:

- IMPLEMENTED IN SOURCE: code for the bounded operation exists.
- SESSION-OBSERVED: the connected native plugin advertised the operation or domain.
- CLIENT-EXPOSED: the current Codex MCP catalog exposes a callable tool.
- VERIFIED: the specific behavior passed a stated test at a stated evidence gate.
- PARTIAL: a bounded subset exists or a required acceptance gate is open.
- UNSUPPORTED: no implementation was found for the stated operation.
- BLOCKED: an external condition prevents the next evidence gate.
- A source declaration, health string, preview response, compile result, save receipt, independent reload, and runtime behavior are separate evidence. None implies the next.

## Current environment identity

The read-only live-session sequence was forge_list_sessions followed by unreal_project_info on the same explicit ID.

| Field | Observed value |
| --- | --- |
| Session | unreal-30936, connected, PID 30936 |
| Project | ForgeMCPDev |
| Project file | G:/Unreal Engine Projects/ForgeMCP/ForgeMCPDev.uproject |
| Engine | UE 5.6.1-44394996+++UE5+Release-5.6 |
| Level | /Game/Levels/TestArea.TestArea |
| PIE | Off |
| Plugin health | ForgeMCP Unreal 0.2.17-alpha.1 |

This confirms the currently connected ForgeMCP development Editor session. It does not prove the capabilities of a different Editor, a future binary, another project, or production ViperBP. The earlier startup crash and Blueprint runner records remain separate historical evidence; this architecture audit did not retry the runner or perform another startup.

A prior read-only dirty-package scan recorded 1,290 loaded packages and only the engine script package /Script/SlateCore as dirty; it did not report dirty project Content. No package was saved, discarded, or restored during that scan.

## Current architecture

### Python MCP host

server/main.py declares typed MCP functions and groups them by Forge session/transfer operations, Unreal operations, and Blender operations. The wrappers use typed request models for many mutation paths. The source currently declares 131 tools. The active client catalog differs by three tools, as noted above.

server/core/connections.py validates native commands against explicit Unreal and Blender allowlists, routes to a selected session, and uses a loopback bridge with per-session tokens, request identifiers, bounded JSON payloads, and identity checks. Inspection and mutation calls have different timeouts. Long native operations can exceed a synchronous MCP request window; the Blueprint runner has an active example of that problem. A timeout after a mutation request must continue to mean outcome unknown unless the recorded operation state resolves it. It must never cause an automatic replay.

### Unreal native plugin

The Unreal plugin is split into a runtime module and an Editor module. The Editor module is loaded at PostEngineInit and runs an explicit command-string router in MajesticForgeModule.cpp. The router delegates to domain classes, including ForgeAssets, ForgeBlueprints, ForgeBlueprintEdits, ForgeBlueprintInspection, ForgeBlueprintPatches, ForgeBlueprintTests, ForgeActors, ForgeLevels, ForgeLandscape, ForgeMaterials, ForgeMaterialInstances, ForgeWidgets, and import/export handlers.

This domain separation is useful, but the available command contract is maintained in multiple places: Python wrappers and schemas, Python command allowlists, the native string router, native health capability strings, and the client tool catalog. The observed mismatch demonstrates that these parallel lists can drift. The long native health list is not a registry: it can advertise commands that the host cannot route, and it can omit constraints that callers need before use.

### Security and operation handling

The existing loopback authentication, exact session selection, typed requests, native command allowlist, preview/apply pairing, stale-state checks, explicit write scope, and recovery receipts are valuable design constraints. Retain and extend these controls. Do not replace them with arbitrary Python, console-command, reflection invocation, or unrestricted UFunction execution.

## Capability registry design (proposed)

Create one versioned capability manifest as the source of truth for the host catalog and native capability reporting. Keep domain implementations in their existing C++ handlers or future providers. The registry should describe operations and their evidence independently from implementation routing.

Each capability record should include:

| Field | Purpose |
| --- | --- |
| capability_id | Stable namespaced identifier, such as unreal.blueprint.graph.page |
| subsystem and asset/object types | Domain and supported Unreal classes or object families |
| operations | Inspect, create, edit, compile, save, reload, run, test, export, or delete, each separately |
| request and response schema | Versioned typed contract and response shape |
| adapter/provider | Python wrapper and native provider/handler |
| Unreal API and module dependencies | Concrete engine API entry points, required modules, and optional plugins |
| permission tier | Read-only, preview, apply, save, runtime execution, or destructive |
| target identity and scope | Exact project/session, package/object path, class, graph/component identity, and allowed bounds |
| validation and postconditions | Preflight checks, stale-state checks, compiler rules, invariants, and read-back |
| evidence state | Source, client exposure, native test, Editor test, saved/reloaded, and runtime evidence |
| limitations | Size bounds, supported asset subclasses, unsupported graph types, or unverified behavior |
| fixture and test references | Disposable fixture IDs and source/native/MCP/runtime test records |
| compatibility | Supported UE versions and dependency/plugin availability |
| last verified | Date, binary/version identity, session/project identity, and evidence record |

Use controlled state labels rather than a boolean supported flag: SOURCE_ONLY, CLIENT_EXPOSED, NATIVE_TESTED, EDITOR_TESTED, SAVED_RELOADED, RUNTIME_VERIFIED, PARTIAL, UNSUPPORTED, BLOCKED, and OUTCOME_UNKNOWN. A capability may reach one gate while remaining open at a later gate.

Registration should be generated or validated from the manifest. A catalog parity check should compare:

1. manifest operations;
2. Python wrapper names and schemas;
3. native allowlist and router providers;
4. native health response;
5. the active client catalog.

A mismatch must fail a contract check or be reported as unavailable. It must not silently present a health-advertised operation as callable.

## Foundation operations design (option 2)

These shared operations are the reusable base for Blueprint, Niagara, Sequencer, and other asset workflows. Implement them incrementally, with typed per-domain providers and bounded requests.

### 1. Discover and identify an exact target

- Search the Asset Registry without loading assets when possible, with class, path, tag, and pagination filters.
- Return a stable target identity: project/session, package path, object path, native class, package GUID or content revision/hash when available, and loaded/dirty state when observable.
- Resolve exact references and distinguish package paths from object paths.
- Report registry incompleteness, unloaded packages, redirects, and ambiguity explicitly.
- Provide dependency and referencer queries as a separate API with typed edge categories. Do not imply that incidental Asset Registry dependency checks in one transfer handler are a general dependency service.

### 2. Inspect objects, properties, components, and graphs

- Read reflected properties through allowlisted schemas with explicit type information, bounds, redaction, and truncation indicators.
- Inspect actor components and Blueprint component templates with stable identifiers, class, parent, attachment, and supported defaults.
- For Blueprint graphs, retain deterministic graph/node/pin paging and revision-checked cursors. Add cross-graph references and dependency coverage only after the result can be bounded and validated.
- Return provenance and support status for each inspected field. A missing value must not be confused with an absent property or an unloaded object.

### 3. Preview a typed change set

- Represent changes as typed operations against exact inspected identities, not arbitrary property paths or code.
- Include explicit write scope, expected package/object/graph revision, allowed dependency effects, proposed node/component/property changes, validation plan, compile implications, save requirements, and rollback strategy.
- Preview must be non-mutating and deterministic for unchanged inputs.
- Bind a one-use, expiring preview identifier to the exact normalized request and preconditions.
- Reject unknown fields, unsafe functions, unsupported object classes, oversized scopes, dirty-state conflicts, and stale preview inputs before mutation.

### 4. Apply within an explicit transaction and journal

- Recheck session identity, target class, package state, and all preview preconditions immediately before applying.
- Execute only typed allowlisted operations on the Unreal game thread inside an editor transaction where supported.
- Record a bounded before-state journal and verified package backup for operations that can affect saved data.
- Verify changed values and preservation invariants immediately after apply.
- On failure, report whether rollback was complete, partial, or unavailable. Never silently restore unrelated data.
- Return a durable operation ID when work may exceed a synchronous request budget. The initial call should return quickly; a separate status call should report accepted, running, succeeded, failed, partial, cancellation requested, cancelled, or outcome unknown. Cancellation must have defined safe points. Timeouts must not replay work.

### 5. Compile and validate

- Provide domain-specific validation: Blueprint compile diagnostics, material shader compile diagnostics, graph/link integrity, component ownership, asset references, and fixture assertions.
- Separate validation of the target object from compile side effects such as dependent class reinstancing.
- Record warnings and errors with stable object/graph/node identifiers.
- Run tests only on named disposable fixtures unless the operation explicitly targets an authorized live asset or runtime environment.

### 6. Save and independently reload

- Saving is a distinct operation with exact package scope, preview, backup, confirmation, and post-save byte/hash evidence.
- A successful save call or clean dirty flag alone is not persistence proof.
- Independent reload should release or isolate the in-memory object, load from the written package, and compare required serialized values and identities. It needs its own explicit operation and evidence.
- Provide an outcome receipt that distinguishes saved, partially saved, failed with verified restoration, and outcome unknown.
- Existing Blueprint edit/apply does not currently provide general save plus independent reload. Do not infer that level, material, or DataAsset save paths cover Blueprints.

### 7. Runtime execution and test evidence

- Runtime/PIE validation must identify the exact project, map, asset, test fixture, test duration, and allowed side effects.
- Return durable run IDs and status independent of the start-call timeout.
- Preserve logs, compiler output, test assertions, binary hash, plugin version, engine build, and session identity.
- Keep unit, schema/contract, native, Editor automation, save/reload, client exposure, PIE/visual behavior, and performance gates distinct.

## Subsystem capability inventory

| Subsystem | Source and observed coverage | Assessment and gaps |
| --- | --- | --- |
| Asset search and inspection | Asset Registry search; asset, selected-asset, property, class, and data-schema inspection | PARTIAL. Generic identity/reference/dependency validation, duplication, migration, arbitrary import/export, and controlled asset deletion are absent or domain-specific. |
| Blueprint classes and event/function graphs | New actor Blueprint recipes; Blueprint info; bounded graph list/page, node/pin inspection, execution trace; legacy edit path and narrow typed graph patch | PARTIAL. Inherited behavior, arbitrary graph families, comprehensive node creation, function authoring, large-scale fixture lifecycle, and general persistence are incomplete. |
| Blueprint components and hierarchy | Actor component inspection/editing; Blueprint SCS inspection/default snapshots; limited legacy component defaults | PARTIAL. General add/remove/reparent/template mutation is absent; Niagara system assignment is explicitly unsupported. |
| Blueprint automation tests | Test preview/start/status source wrappers and native handler; live test evidence exists in dated validation reports | PARTIAL/BLOCKED AT CLIENT GATE. Three current Codex tools are missing; a synchronous 1,001-node start exceeded the MCP response deadline despite native PASS evidence. Durable async lifecycle and full fixture acceptance remain priorities. |
| Niagara VFX | UE 5.6.1 API is available; no ForgeMCP Niagara handler, tool family, or Niagara build dependency was found | UNSUPPORTED. No component-template system assignment, user parameter edits, activation/deactivation control, or Niagara fixture verification. |
| Cascade particles | Engine UParticleSystemComponent API is available; no dedicated ForgeMCP Cascade component editing family was found | UNSUPPORTED as a ForgeMCP asset authoring workflow. Preserve Cascade content and support it through a separate typed provider if added. |
| Sequencer and cinematics | UE 5.6.1 Runtime MovieScene, LevelSequence, Sequencer, LevelSequenceEditor, and SequencerScripting APIs are installed | UNSUPPORTED in ForgeMCP. No command family or MovieScene/Sequencer dependency was found in the plugin build definition. |
| Materials and material instances | Graph inspection, typed recipes/edits, compile, save for supported cases, instance inspection/edit/save | PARTIAL. Domain-specific coverage; broad expression classes, references, layered/substrate cases, and persistence/reload parity require explicit fixtures. |
| Static meshes and geometry exchange | Mesh inspection/binding, bounded import/export, replacement and transfer-related operations | PARTIAL. Not a general modeling, Geometry Script, Nanite, mesh editing, or asset dependency system. |
| Actors, levels, and world | Actor inspection/search/components, preview/apply actor changes and deletion, empty world creation, level save and reconciliation | PARTIAL. Scope-limited operation recipes; generic world/level-authoring coverage and all dependent packages are not handled uniformly. |
| Landscape and terrain | Read, bounded edit preview/apply/job status, adoption and edit-session controls, save-related level workflows | PARTIAL. Significant protected, scoped subsystem, with separate reload/visual/collision/release evidence still required. It does not represent universal world building. |
| Data assets, data tables, CSV, structs | DataAsset list/schema/create/edit, DataTable inspection/CSV import, scoped struct tooltip edits | PARTIAL. Specialized families, not a general data asset schema/migration framework. |
| Gameplay Ability System | GAS inspection and a narrow new-Blueprint recipe path | PARTIAL. No comprehensive ability/effect/tag/attribute authoring and runtime verification service. |
| UMG and widgets | Limited Widget Blueprint tree/binding inspection and narrow text visibility helper embedded in Blueprint paths | PARTIAL. Health strings are not independent tools; no general widget tree authoring, layout, binding, animation, compile, and runtime workflow. |
| Animation Blueprints and rigs in Unreal | No dedicated ForgeMCP Unreal animation graph authoring provider; capability registry explicitly marks it unsupported | UNSUPPORTED. Blender inspection tools are a separate product domain and do not establish Unreal animation support. |
| Physics and collision | Bounded read-only line/sphere/capsule collision queries; actor/component property edits | PARTIAL. Collision queries are not Chaos authoring, simulation configuration, constraint editing, or physics test coverage. |
| AI, input, audio/MetaSounds, rendering, networking, editor utilities, source control, packaging | No corresponding ForgeMCP command families in the audited tool inventory | UNSUPPORTED. Each needs its own provider, typed scopes, validation, and fixtures before it can be called supported. |
| Blender integration | Scene/object/RNA/property/rig/skin/animation inspection, typed scene operations, export, render job status | Separate PARTIAL domain. Blender support does not count toward Unreal capability coverage. |

### Niagara and Sequencer API research

The installed UE 5.6.1 public API provides UNiagaraComponent::SetAsset, Activate, Deactivate, and typed parameter setters in Engine/Plugins/FX/Niagara/Source/Niagara/Public/NiagaraComponent.h. Cascade has its separate UParticleSystemComponent API in Engine/Source/Runtime/Engine/Classes/Particles/ParticleSystemComponent.h. These are available engine APIs only; ForgeMCP has no corresponding verified provider or behavior.

UE 5.6.1 exposes UMovieSceneSequence and track/section types in Engine/Source/Runtime/MovieScene/Public, ULevelSequence in Engine/Source/Runtime/LevelSequence/Public/LevelSequence.h, editor Sequencer APIs under Engine/Source/Editor/Sequencer/Public/ISequencer.h, and sequence/binding/track scripting extension headers under Engine/Plugins/MovieScene/SequencerScripting/Source/SequencerScripting/Public/ExtensionLibraries. These confirm an implementation surface to investigate; they do not prove ForgeMCP support. A future provider should model sequence identity, playback range/frame rate, bindings, tracks, sections, channels, keys, subsequences, and evaluation separately, with transactional preview/apply and save/reload gates. It should not use arbitrary editor scripting as a shortcut.

## Blueprint, Niagara, and persistence evidence

The native Blueprint registry is version 2 and marks graph listing, graph paging, pin inspection, connection readback, execution tracing, legacy graph mutation, scoped graph journal, component-template mutation, and runtime acceptance as PARTIAL. Its specific statements include:

- Graph pages and pin pages are bounded; graph list metadata can still exceed response limits.
- Graph patching supports the ordinary K2 schema and a narrow allowlist of typed operations. The legacy whole-asset edit path retains its snapshot-size limitation.
- Scoped patch apply compiles with skip-save semantics, writes a before-state/recovery journal, and reports saved_to_disk=false and independent_reload_verified=false.
- Existing component-template support is limited to SCS mobility and static mesh material slots.
- Blueprint component Niagara system assignment is UNSUPPORTED.
- General existing Blueprint save/reload is UNSUPPORTED.
- Animation Blueprint and rig graph mutation is UNSUPPORTED.

The dated runner/Niagara validation report records a native large-graph fixture PASS for 1,001 nodes, zero errors and zero warnings. The synchronous start exceeded the MCP response deadline and the caller did not receive a run handle. An earlier run had automation mode exit before results; its trigger is unknown. A scoped journal fixture PASS is recorded separately. Niagara fixture tests, Blueprint persistence, and PIE behavior were NOT EXECUTED. Those results do not establish user-facing asynchronous runner reliability or production asset readiness.

## Dependency-aware roadmap

### Immediate — restore trustworthy tool and runner contracts

1. Make client registration parity visible and resolve the missing Blueprint test trio. Preserve source wrappers and existing code; treat current client exposure as a distinct gate.
2. Replace the synchronous test start assumption with a durable async operation ID, status polling, cancellation behavior, timeout/outcome-unknown receipt, and no replay.
3. Run the exact disposable Blueprint runner and scoped-journal acceptance workflow only under the existing approved recovery process. Keep current runner/Niagara validation undisturbed until its owner-defined gate is clear.
4. Add a contract check that compares the capability manifest, Python wrappers, Python allowlist, C++ routes, native health, and client catalog. Remove or correct health claims for commands that are not reachable through the host.
5. Record tested engine/plugin/binary/session identities with each acceptance result.

Exit criteria: all three test tools appear in the connected client; start returns a durable run ID promptly; pass/fail/status survives MCP request timeout; fixture tests and journal failure/rollback/refusal assertions pass; health and registry agree.

### Short term — reusable foundation and Blueprint completion

1. Introduce versioned capability records and typed provider registration.
2. Complete stable asset identity, referencer/dependency inspection, property schemas, and target revision checks.
3. Finish large Blueprint graph inspection acceptance and scoped journal tests, then expand typed graph primitives from evidence rather than guessed API coverage.
4. Define supported component-tree operations and typed component-template changes.
5. Add Niagara system assignment and parameter operations only after disposable fixture coverage for existing/original system restoration, default override behavior, compile, save, independent reload, and runtime behavior.
6. Implement explicit Blueprint package save and independent reload as separate state transitions.

Dependencies: runner lifecycle and catalog parity precede repeatable fixture testing; typed object identity and stale-state checks precede safe generalized edits; component identity and class support precede Niagara mutation.

### Medium term — asset families, materials, Sequencer, and animation

1. Generalize asset discovery, references, duplicate/migrate/import/export and guarded delete as separate operations.
2. Broaden Material and Material Instance schema coverage and independent reload acceptance.
3. Add a Sequencer provider for LevelSequence identity, bindings, tracks, sections, channels, evaluation, compile/validate, save/reload and bounded playback tests.
4. Add Unreal animation graph, skeleton/rig, animation asset, and preview/runtime providers.
5. Extend UMG layout, hierarchy, bindings, animations, compilation, and preview lifecycle.

Dependencies: universal asset identity, operation journal, persistence receipts, module/plugin capability detection, and fixture automation should be stable first.

### Long term — remaining Unreal development domains

Add domain providers for audio/MetaSounds, Chaos and physics authoring, AI, input, geometry/modeling, world building and PCG, rendering configuration, networking, editor utilities, build/package workflows, plugin lifecycle, source-control integration, and broader simulation systems.

Each provider requires explicit supported asset classes, typed request limits, dependencies, permission class, fixture coverage, saved/reloaded evidence, runtime checks where relevant, and user-facing catalog exposure. Do not label a domain covered because an engine API exists.

## Test and acceptance strategy

The universal coverage goal needs layered acceptance:

1. Schema and manifest tests: stable IDs, valid schemas, deny unknown fields, request bounds, permissions, and compatibility metadata.
2. Catalog parity tests: manifest, server wrappers, allowlist, native router/health, and connected client are equal for the supported operations.
3. Python contract tests: session selection, error envelopes, timeout handling, identity mismatch, stale preview, replay refusal, and unknown outcome handling.
4. Native unit tests: target resolver, validation, transaction/journal invariants, dependency edges, and rollback state.
5. Disposable Editor fixtures: Blueprint, Niagara, Cascade, Sequencer, materials, widgets, and other supported asset families with deliberately large and malformed cases.
6. Compilation tests: Blueprint/compiler and domain-specific diagnostics, with dependent side effects recorded.
7. Persistence tests: explicit package scope, verified backup, save receipt, independent disk reload, and semantic/hash comparisons.
8. Runtime tests: controlled PIE or subsystem-specific evaluation on exact fixtures, with duration, logs, cancellation, and side-effect boundaries.
9. Performance tests: large graphs, asset catalogs, dependency traversal, request size, main-thread duration, asynchronous cancellation, and memory growth.
10. Compatibility matrix: official supported UE versions, enabled plugins, and project configurations.

Current audit action did not run these tests. The cited Blueprint runner results come from the dated reports identified above.

## Git and preservation state

At the start of this documentation work, branch main matched origin/main but the working tree already contained modifications. They were not overwritten, staged, reverted, or committed:

- Modified: Latest_Development_Updates.md, MajesticForge.Build.cs, MajesticForgeModule.cpp, server/core/connections.py, server/main.py, and tests/test_mcp_stdio.py.
- Untracked: the four dated Blueprint authoring/runner/crash reports; ForgeBlueprintTests.cpp/.h; server/core/blueprint_tests.py; and tests/test_blueprint_test_runner_contract.py.

The current working tree also includes this new architecture report and documentation index edits. No source or test file was modified by this audit. No commit or push was made.

## Required next instruction

Keep the active Blueprint runner and Niagara validation process on its documented recovery path. The next architecture implementation should begin with tool-catalog parity and durable asynchronous runner operation IDs, verified on the existing disposable fixture workflow. Do not edit ViperBP until the reusable inspection, preview, apply, compile, save, independent reload, and runtime gates are accepted and production editing is explicitly authorized.

## Appendix A — source-declared MCP tool names

This exact list was extracted from the active source inventory, then compared with the connected Codex catalog. The three missing client entries are marked in the first section.

### forge_ (13)

forge_apply_asset_recovery, forge_apply_send_to_blender, forge_apply_transfer, forge_compare_mesh_binding, forge_ensure_connected, forge_inspect_transfer, forge_list_sessions, forge_preview_asset_recovery, forge_preview_send_to_blender, forge_preview_transfer, forge_reconcile_transfer, forge_search_api_docs, forge_status

### unreal_ (95)

unreal_apply_actor_delete, unreal_apply_actor_property_edit, unreal_apply_actors, unreal_apply_asset_property_edit, unreal_apply_blueprint, unreal_apply_blueprint_edits, unreal_apply_blueprint_graph_patch, unreal_apply_component_property_edit, unreal_apply_csv_import, unreal_apply_current_level_save, unreal_apply_data_asset, unreal_apply_data_asset_edit, unreal_apply_empty_open_world, unreal_apply_landscape, unreal_apply_level_save, unreal_apply_material, unreal_apply_material_edits, unreal_apply_material_instance, unreal_apply_struct_tooltips, unreal_blueprint_capabilities, unreal_blueprint_test_status, unreal_cancel_landscape_job, unreal_capture_screenshot, unreal_class_info, unreal_compile_material, unreal_find_actors, unreal_get_selected_actors, unreal_get_selected_assets, unreal_inspect_actor, unreal_inspect_actor_components, unreal_inspect_actor_properties, unreal_inspect_asset, unreal_inspect_asset_properties, unreal_inspect_blueprint, unreal_inspect_blueprint_node, unreal_inspect_component_properties, unreal_inspect_data_asset_schema, unreal_inspect_data_table_row, unreal_inspect_data_table_schema, unreal_inspect_dirty_packages, unreal_inspect_gas, unreal_inspect_landscape, unreal_inspect_material_graph, unreal_inspect_material_instance, unreal_inspect_mesh_binding, unreal_inspect_static_mesh, unreal_landscape_adoption_preflight, unreal_landscape_edit_session_preflight, unreal_landscape_edit_session_status, unreal_landscape_job_status, unreal_list_actors, unreal_list_blueprint_graphs, unreal_list_data_asset_classes, unreal_list_data_assets, unreal_list_data_table_rows, unreal_open_asset, unreal_page_blueprint_graph, unreal_preview_actor_delete, unreal_preview_actor_property_edit, unreal_preview_actors, unreal_preview_asset_property_edit, unreal_preview_blueprint, unreal_preview_blueprint_edits, unreal_preview_blueprint_graph_patch, unreal_preview_blueprint_test, unreal_preview_component_property_edit, unreal_preview_csv_import, unreal_preview_current_level_save, unreal_preview_data_asset, unreal_preview_data_asset_edit, unreal_preview_empty_open_world, unreal_preview_landscape, unreal_preview_level_save, unreal_preview_material, unreal_preview_material_compile, unreal_preview_material_edits, unreal_preview_material_instance, unreal_preview_material_instance_save, unreal_preview_material_save, unreal_preview_struct_tooltips, unreal_project_info, unreal_query_collision, unreal_read_editor_log, unreal_read_landscape_height_region, unreal_reconcile_current_level_save, unreal_reconcile_level_save, unreal_request_landscape_adoption, unreal_request_landscape_edit_session, unreal_revoke_landscape_edit_session, unreal_save_material, unreal_save_material_instance, unreal_search_assets, unreal_start_blueprint_test, unreal_sync_content_browser, unreal_trace_blueprint_execution

### blender_ (23)

blender_apply_creative, blender_apply_export, blender_apply_scene, blender_cancel_render_job, blender_inspect_animation, blender_inspect_command, blender_inspect_material, blender_inspect_mesh_binding, blender_inspect_mesh_edges, blender_inspect_mesh_geometry, blender_inspect_mesh_uvs, blender_inspect_object, blender_inspect_properties, blender_inspect_rig, blender_inspect_rna_type, blender_inspect_skin, blender_list_commands, blender_list_rna_types, blender_preview_creative, blender_preview_export, blender_preview_scene, blender_render_job_status, blender_scene_info


