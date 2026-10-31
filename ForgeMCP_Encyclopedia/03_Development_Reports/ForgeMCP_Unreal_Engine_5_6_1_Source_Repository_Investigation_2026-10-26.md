# ForgeMCP — Unreal Engine 5.6.1 Source Repository Investigation

Date: 2026-10-26  
Project: ForgeMCP / ForgeMCPDev  
Target Engine: Unreal Engine 5.6.1  
Status: PARTIAL — official Epic repository access could not be verified; installed-engine source review completed

## Executive result

The configured GitHub connection cannot access EpicGames/UnrealEngine. A repository metadata request returned GitHub API 404 Not Found. A second authenticated request for Engine/Build/Build.version at the exact requested ref 5.6.1-release also returned 404. Therefore the tag's existence, resolved commit SHA, and Build.version at that tag are unverified. No credentials were requested.

Epic's published access instructions say a developer needs an Epic account and GitHub account linked through the Epic account connection flow, and must accept Epic's invitation to the EpicGames GitHub organization. See [Downloading Unreal Engine Source Code from GitHub](https://dev.epicgames.com/documentation/unreal-engine/downloading-source-code-in-unreal-engine). The current GitHub connection does not demonstrate access to this private/restricted repository. This is the access prerequisite to resolve before any request can report the exact official tag SHA.

No full clone, alternate branch, public mirror, source download, engine setup script, or engine rebuild was attempted. The installed engine source was used only as an in-place API/architecture reference. It matches the connected UE 5.6.1 build, but its changelist match does not prove that its files are byte-identical to the inaccessible 5.6.1-release Git ref.

## A. Epic repository access and exact reference

| Check | Result |
| --- | --- |
| Official repository requested | https://github.com/EpicGames/UnrealEngine |
| Configured GitHub connection, repository metadata | BLOCKED — API returned 404 Not Found |
| Requested reference | 5.6.1-release |
| Engine/Build/Build.version at requested ref | BLOCKED — API returned 404 Not Found |
| Tag existence and resolved commit SHA | UNKNOWN — not observable without repository access |
| Credentials requested | No |
| Alternate branch or mirror used | No |
| Clone/download/setup/build | None |

A GitHub 404 on a private repository does not distinguish a missing repository from lack of permission. Given Epic's documented access process and the official repository endpoint, the safe conclusion is that the current connection has no verifiable repository access. Do not infer a commit hash from the installed engine changelist, public search results, ue5-main, or a moving release branch.

## B. Installed ForgeMCPDev source comparison

The active ForgeMCPDev session was re-identified with forge_list_sessions and unreal_project_info on the same session ID.

| Field | Verified value |
| --- | --- |
| Session | unreal-30936, PID 30936, connected |
| Project | G:/Unreal Engine Projects/ForgeMCP/ForgeMCPDev.uproject |
| Level / PIE | /Game/Levels/TestArea.TestArea / PIE off |
| Editor executable | G:/Program Files/EpicGames/UE_5.6/Engine/Binaries/Win64/UnrealEditor.exe |
| Installed source | G:/Program Files/EpicGames/UE_5.6/Engine/Source |
| Installed Build.version | 5.6.1, changelist 44394996, branch ++UE5+Release-5.6 |
| Session engine version | 5.6.1-44394996+++UE5+Release-5.6 |

This verifies that the installed source version metadata matches the connected Editor build. It cannot verify the hash of Epic's 5.6.1-release Git ref because that reference could not be read.

The installed tree includes Engine/Source/Runtime, Engine/Source/Editor, Engine/Source/Developer, and Engine/Plugins, with source headers and implementation files for the module families below. No extra Engine installation is needed to continue local API review.

## C. Engine subsystem source and API inventory

The table records installed-source findings, not claims about access to the Git tag. Public header availability means a plugin can investigate that module's published API; it still requires a module dependency, target/plugin availability, supported lifecycle/thread usage, and ForgeMCP integration.

| System | Installed source and modules | Important public APIs or classes | Editor/runtime boundary and restrictions |
| --- | --- | --- | --- |
| Unreal Editor framework and plugins | Source/Editor/UnrealEd, LevelEditor, EditorFramework, ToolMenus; Source/Runtime/Projects | UnrealEd editor utilities; level/editor extension modules; Projects IPluginManager interfaces | Editor-only APIs belong in MajesticForge, not MajesticForgeRuntime. Module presence does not grant control of every Editor UI or plugin. |
| Asset Registry and AssetTools | Source/Runtime/AssetRegistry; Source/Developer/AssetTools | IAssetRegistry, AssetRegistryModule; IAssetTools, AssetToolsModule, CreateAsset, DuplicateAsset | Asset Registry reads metadata/dependencies; AssetTools offers Editor asset operations. The caller still needs typed target and dependency checks. |
| Blueprints and Kismet | Source/Editor/BlueprintGraph, Kismet, KismetCompiler, UnrealEd; Source/Runtime/Engine | UBlueprint, UEdGraph, UK2Node, FKismetEditorUtilities::CompileBlueprint, FBlueprintEditorUtils | Graph/editor modules are Editor-only. Use public/class headers and compiler APIs; avoid private compiler internals and arbitrary function invocation. |
| Blueprint component templates | Source/Runtime/Engine Blueprint/SCS classes; Source/Editor/BlueprintGraph and UnrealEd | USimpleConstructionScript, USCS_Node, UActorComponent templates | SCS and inherited component behavior require exact component identity and class-aware rules. CDO/template inspection is not equivalent to instance inspection. |
| Niagara | Plugins/FX/Niagara modules Niagara and NiagaraEditor | UNiagaraComponent::GetAsset, SetAsset, Activate, typed setters such as SetVariableFloat; UNiagaraSystem | Runtime component APIs are public; system graph editing uses Editor-side plugin APIs. No ForgeMCP Niagara handler or dependency is registered. |
| Cascade | Plugins/FX/Cascade; Runtime/Engine particle components | UParticleSystemComponent::SetTemplate, ActivateSystem, DeactivateSystem | The component API is in Engine; Cascade itself is an Editor plugin for legacy authoring. Preserve Cascade template references separately from Niagara behavior. |
| Materials and shaders | Runtime/Engine public Materials; Editor/MaterialEditor; Runtime/RenderCore, RHI, Renderer, ShaderCompiler | UMaterial, UMaterialInterface, UMaterialEditingLibrary, render/shader module interfaces | Material graph editing and shader compilation are Editor workflows. Renderer internals are not a general-purpose asset mutation API. |
| Animation systems | Runtime/Engine animation classes; Editor/AnimGraph, Persona, AnimationBlueprintEditor | UAnimBlueprint, UAnimInstance, IAnimationBlueprintEditor | Runtime animation types differ from Editor graph authoring. Several graph/editor implementation details are private. |
| Control Rig | Plugins/Animation/ControlRig modules ControlRig and ControlRigEditor; RigVM | Control Rig runtime types and IControlRigEditorModule | Plugin APIs are separate from Engine animation classes. ForgeMCP has no Control Rig authoring provider. |
| Sequencer and MovieScene | Runtime/MovieScene, MovieSceneTracks, LevelSequence; Editor/Sequencer; Plugins/MovieScene/SequencerScripting | UMovieSceneSequence, UMovieSceneTrack, UMovieSceneSection, ULevelSequence, ISequencer and sequence/binding/track scripting extensions | Runtime timeline data and Editor Sequencer UI interfaces differ. ForgeMCP has no command provider or these module dependencies. The project enables LevelSequenceEditor, which does not itself expose an MCP capability. |
| Landscape and World Partition | Runtime/Landscape; Engine public WorldPartition; Editor/LandscapeEditor and WorldPartitionEditor | ULandscapeInfo, Landscape editor interfaces, UWorldPartitionSubsystem, IWorldPartitionEditorModule | Editor APIs are module-specific. Existing protected Landscape operations stay within their existing scoped acceptance gates. |
| Procedural Content Generation | Plugins/PCG modules PCG and PCGEditor; Experimental PCG plugins | UPCGComponent, UPCGGraph and PCG editor graph/asset interfaces | Graph and generation APIs depend on PCG plugin state and generation lifecycle. ForgeMCP has no PCG provider. |
| Physics and Chaos | Runtime/PhysicsCore and Experimental/Chaos; specific Experimental plugins such as ChaosEditor/FractureEditor and ChaosSolverPlugin | Physics interface types, Chaos solver/particle interfaces, plugin-specific fracture/solver interfaces | There is no single universal ChaosEditor module path. Editor authoring is distributed among plugins; runtime query/physics properties are not equivalent to authoring a Chaos asset. |
| AI and navigation | Runtime/AIModule, NavigationSystem; Editor BehaviorTree/EQS modules | AAIController, navigation system interfaces, behavior tree/blackboard and environment query types | Runtime execution and Editor graph authoring have different owners. ForgeMCP has no AI authoring or simulation tool family. |
| Gameplay Framework and GAS | Runtime/Engine, GameplayTasks, GameplayTags; Plugins/Runtime/GameplayAbilities | Actor/component/gameplay framework classes, UAbilitySystemComponent, UGameplayAbility | GameplayAbilities source is in Plugins/Runtime/GameplayAbilities. MajesticForge already depends on GameplayAbilities/Tags/Tasks, but the exposed GAS coverage remains narrow. |
| UMG and Slate | Runtime/UMG, Slate, SlateCore; Editor/UMGEditor | UWidgetBlueprint, UWidgetTree, UWidget and Slate interfaces | UMG asset trees and runtime Slate widgets are separate models. ForgeMCP support is limited and does not expose general widget authoring. |
| Audio and MetaSounds | Runtime/AudioMixer and AudioExtensions; Plugins/Runtime/Metasound modules | MetaSound source/graph and audio runtime interfaces | Audio graph editing is plugin/Editor-specific. No ForgeMCP audio or MetaSound tool family is present. |
| Rendering | Runtime/Engine, Renderer, RenderCore, RHI and shader modules | Public rendering module interfaces and RHI abstractions | Many low-level renderer internals are private, thread-sensitive, or GPU-lifecycle dependent. No general rendering configuration workflow is exposed by ForgeMCP. |
| Editor scripting | Plugins/Editor/EditorScriptingUtilities; Plugins/Experimental/PythonScriptPlugin | EditorAssetLibrary, editor subsystem and scripting interfaces | These are Editor automation surfaces. Their existence is not authorization to expose arbitrary Python or generic execution through MCP. Prefer native, typed ForgeMCP providers. |
| Editor automation | Runtime/Core automation declarations; Developer/AutomationController and automation modules | AutomationTest framework, native automation tests and latent commands | Long tests need durable operation IDs and status independent of MCP request latency. The current Blueprint start path is synchronous and loses the run handle on timeout. |
| Plugin architecture | Runtime/Projects and module/plugin descriptors | IPluginManager and plugin/module descriptors | Plugin discovery, enablement, load phase, and dependency checks must be explicit. Do not mutate project plugin state during source discovery. |

### Source visibility notes

- Public and Classes headers under the owning module can be included only through the correct Build.cs dependency and supported module/export contract.
- Private implementation can clarify lifecycle and constraints but is not a stable external plugin API. The report does not recommend copying or including Epic private code.
- Editor-only module APIs should remain in the ForgeMCP Editor module. Runtime code must not acquire dependencies on UnrealEd, BlueprintGraph, Sequencer, Persona, or editor scripting modules.
- Optional plugin modules must be checked for installed, enabled, and loaded state. A project descriptor entry or source directory alone does not prove a module is currently callable.
- All object mutation, Blueprint graph work, component-template changes, and Editor transactions must execute through supported native APIs on the Unreal Editor game thread.

## D. Source-to-ForgeMCP mapping

The chain below distinguishes the engine API from the current adapter, Python schema, client tool, Editor operation, and acceptance evidence.

| Unreal subsystem | Engine API | ForgeMCP native adapter | Python MCP interface | Current Codex tool | Editor operation and evidence |
| --- | --- | --- | --- | --- | --- |
| Asset search | IAssetRegistry | ForgeAssets, asset_search | unreal_search_assets | Exposed | Read-only registry query; returned metadata does not prove loaded-object or disk persistence state. |
| Blueprint graph inspection | UBlueprint, UEdGraph, UK2Node | ForgeBlueprintInspection | unreal_list_blueprint_graphs, unreal_page_blueprint_graph, unreal_inspect_blueprint_node, unreal_trace_blueprint_execution | Exposed | Bounded graph inspection; partial capability and acceptance remain explicitly tracked. |
| Scoped Blueprint graph edits | BlueprintGraph/Kismet APIs | ForgeBlueprintPatches | unreal_preview_blueprint_graph_patch, unreal_apply_blueprint_graph_patch | Exposed | Narrow typed edits and compile; apply is not save/reload proof. |
| Landscape editing | Landscape APIs | ForgeLandscape | unreal_preview_landscape, unreal_apply_landscape, status/read/adoption tools | Exposed | Bounded, permission-scoped edits; saved, reload, visual and collision gates remain distinct. |
| Material authoring | Material/MaterialEditor APIs | ForgeMaterials and ForgeMaterialInstances | material preview/apply/edit/compile/save tools | Exposed | Domain-limited graph edits and compile/save; broader class coverage and independent reload require fixtures. |
| Niagara template assignment | UNiagaraComponent::SetAsset | No provider registered | No Niagara component-template MCP interface | Not exposed | No ForgeMCP Editor operation or Niagara fixture acceptance; UNSUPPORTED. |
| Sequencer authoring | UMovieSceneSequence, ULevelSequence, ISequencer | No provider registered | No Sequencer MCP interface | Not exposed | No ForgeMCP operation, module dependencies, or fixture acceptance; UNSUPPORTED. |
| Blender scene authoring | Blender Python/RNA APIs | Separate Blender adapters | blender_* typed wrappers | Exposed | Separate application/thread and schema. Preserve Blender behavior and test parity independently of Unreal providers. |

Catalog drift remains observable: server source declares 131 tools while the connected Codex catalog exposes 128, missing unreal_blueprint_test_status, unreal_preview_blueprint_test, and unreal_start_blueprint_test. Native health also advertises editor_test_* names that are not reachable through the Python host. These are registration and lifecycle issues, not missing Unreal engine APIs.

## E. Existing ForgeMCP coverage and integration gaps

### Existing coverage

ForgeMCP contains bounded adapters for sessions and project info, Asset Registry search, actor/level operations, property inspection and editing, data assets/tables, Blueprint graph inspection and narrow editing, material authoring, mesh import/export/replace, Landscape, collision queries, limited GAS/UMG, save receipts, and Blender scene/mesh/animation operations.

The current C++ plugin dependency set already includes Engine, UnrealEd, BlueprintGraph, KismetCompiler, AssetRegistry, LevelEditor, EditorFramework, Landscape, GameplayAbilities/Tags/Tasks, MaterialEditor, RenderCore, RHI, UMG/UMGEditor, and import/render support modules.

### Major gaps and dependency opportunities

- AssetTools is available in installed source but is not currently a MajesticForge dependency. Add it only for a defined typed operation such as a guarded duplicate/create/import flow.
- Niagara/NiagaraEditor are not MajesticForge dependencies, and no typed component-template assignment route exists.
- MovieScene, MovieSceneTracks, LevelSequence, Sequencer, and SequencerScripting dependencies and providers are absent.
- AnimGraph, Persona, AnimationBlueprintEditor, ControlRig, and RigVM are available but not ForgeMCP providers.
- PCG, PCGEditor, general Chaos authoring, AI/navigation graph operations, audio/MetaSound authoring, renderer settings, and editor scripting APIs have no corresponding ForgeMCP tool families.
- Blueprint save/reload and asynchronous runner lifecycle remain open despite relevant source APIs and fixture records.
- Python wrappers, native allowlists, C++ routing, health strings, and current Codex tool discovery are separate registries today. A versioned capability manifest and parity gate are required before widening domain coverage.

## F. Blender compatibility

Blender remains a core ForgeMCP integration, with separate Blender APIs, process identity, main-thread execution, typed schemas, native adapter operations, and client tool discovery. Shared architecture can include:

- Stable application/session identity envelopes without merging Unreal and Blender object models.
- Capability records, schema versions, permission tiers, previews, operation IDs, structured errors, and evidence receipts.
- A parity check for each product's native routes, Python wrappers, health data, and active client catalog.
- Shared request bounds and audit reporting while retaining engine-specific native providers and validation.

Unreal code must not introduce Unreal module imports, engine object identifiers, or thread assumptions into Blender handlers. Blender-only contract/regression tests remain part of any shared host-level refactor.

## G. Development priorities

1. Resolve the official repository access gate if exact tag/commit verification is required. Do not request credentials in this workflow; report the access prerequisite.
2. Resolve the 131-versus-128 tool catalog discrepancy and expose the missing Blueprint testing interfaces through the proper host/client registration path.
3. Establish durable automation run IDs and asynchronous status. Complete the 1,001-node end-to-end result-delivery gate without interrupting existing recovery/testing.
4. Finish safe Blueprint inspection/edit acceptance and explicit compile/save/independent reload persistence.
5. Add Niagara component-template discovery and typed assignment using only the public UE 5.6.1 APIs and minimal module dependencies, then prove it on disposable fixtures.
6. Expand to existing active project systems such as LevelSequenceEditor, ControlRig, MetaSound, PCG, AI, and additional asset families only through typed provider contracts and fixtures.
7. Retain independent Blender tests and evidence during host/registry refactors.

The repository access result does not block continued development against the installed UE 5.6.1 source. It blocks claiming that an API map or source read is verified specifically against the official 5.6.1-release tag.

## H. Validation, limitations, and preservation

This pass performed read-only GitHub metadata/file retrieval and read-only installed Engine source inspection.

- GitHub API requests for the official repository and the requested tag's Build.version both returned 404.
- The exact 5.6.1-release Git reference and SHA are not verified.
- Installed Engine/Build/Build.version matches the connected Editor at UE 5.6.1, changelist 44394996.
- No source was downloaded and no repository clone or mirror was used.
- No setup/project-generation scripts, engine build, ForgeMCP build, tests, Editor launch/restart, project configuration change, asset edit, or Viper operation was performed.
- The Blueprint runner/Niagara evidence remains as recorded in the existing dated validation report; this investigation did not query or interrupt a live test run.
- Source availability does not establish API suitability, ForgeMCP implementation, client exposure, compilation, saved/reloaded persistence, runtime behavior, or performance.
- Existing Git modifications and recovery records were preserved.

## I. Encyclopedia record

This report supplements the [Universal Unreal Control Architecture and Capability Roadmap](../02_Architecture/ForgeMCP_Universal_Unreal_Control_Architecture_and_Capability_Roadmap_2026-10-26.md) and [Unreal Engine Source Integration Preparation](../02_Architecture/ForgeMCP_Unreal_Engine_Source_Integration_Preparation_2026-10-26.md). It does not replace or rewrite those records.

## J. Recommended next Codex instruction

After the configured GitHub integration can read EpicGames/UnrealEngine, verify exactly the 5.6.1-release ref, resolve and record its commit SHA, and fetch only Engine/Build/Build.version plus the subsystem headers/Build.cs files required for the next capability. Compare the tag metadata with the installed 5.6.1 changelist before citing repository-specific findings.

In parallel, preserve the existing runner/Niagara workflow and proceed first with catalog parity and durable Blueprint-test operation IDs, then Blueprint persistence and typed Niagara template work on disposable fixtures. Add no Engine modules until a capability contract requires them. Keep ViperBP untouched.

## K. Source-control baseline

At pre-documentation inspection, branch main tracked origin/main and the working tree already contained modifications to Encyclopedia index files, MajesticForge.Build.cs, MajesticForgeModule.cpp, server/core/connections.py, server/main.py, and tests/test_mcp_stdio.py. Existing untracked files included the two earlier architecture/source-preparation reports, Blueprint runner and crash reports, and current Blueprint-test implementation files.

No existing source, test, report, or checkpoint was overwritten, staged, reverted, deleted, or committed. This task's intended repository changes are this dated investigation report and its two Encyclopedia index entries.

## L. Current outcome

Official Epic repository investigation is BLOCKED on repository authorization: no exact 5.6.1-release commit SHA can be reported. Installed-engine source reconnaissance is complete and agrees with the connected UE 5.6.1 build metadata. ForgeMCP implementation status remains PARTIAL; the next functional milestone remains catalog parity and reliable asynchronous Blueprint test results, followed by Blueprint persistence and Niagara fixture acceptance.

