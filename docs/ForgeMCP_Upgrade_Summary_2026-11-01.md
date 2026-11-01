# ForgeMCP Upgrade Summary

**Snapshot date:** 2026-11-01  
**Repository:** `G:\Unreal Engine Projects\ForgeMCP`  
**Status:** Work in progress; current source contains local changes that are not part of the published testing kit.

## Scope and version snapshot

This summary covers the major product capabilities and engineering changes recorded in the repository through November 1, 2026. It draws on the README, development updates, feature reports, release records, and the current source tree. It summarizes meaningful capability upgrades rather than listing every small fix or version increment.

| Component | Published testing kit, October 24 | Latest local/source state recorded |
| --- | --- | --- |
| External MCP host | `0.3.15` | `0.3.15`; newer Blender mesh-analysis tool registration is still missing from the running host registry |
| Unreal Engine plugin | `0.2.17-alpha.1` (build 31) for UE 5.6.1 Win64 Editor | No newer release is recorded in the current package instructions; later Blueprint source work has separate acceptance gaps |
| Blender add-on | `0.2.36-alpha.1` for Blender 5.2.3 LTS | `0.2.49-alpha.1` package built and installed locally; source/runtime verification is recorded, but it has not been published as a release |

The October 24 kit is a work-in-progress alpha testing release, not a stable production release. The active branch is `codex/blender-geometry-capacity-5m` at source commit `974bf6ae`; the worktree has additional modified and untracked files. Those local changes must not be confused with the published downloads.

## Major upgrades

### 1. Shared MCP architecture and safer application access

- ForgeMCP now uses a Python MCP host that communicates with native Unreal and Blender adapters. The host uses stdio for MCP clients; application adapters use authenticated loopback connections.
- Session discovery and health checks help identify available adapters. Operations can be pinned to an explicit session so a request is not silently sent to a different open project or scene.
- The foundation inspection tools remain central to the workflow: inspect the connection and session, inspect the intended application state, then use a supported operation.
- Editing is organized around typed, reviewed previews and applies, with stale-source checks and operation-specific limits. High-impact operations use explicit confirmation, backups, transaction or rollback behavior where implemented.
- Core `0.3.14` work added isolated-host policy controls: private session roots, exact session allowlists, pinned process identity checks, and paged snapshots of loaded Unreal dirty packages. The observer is deliberately incomplete for unloaded packages and unresolved rows remain a preservation stop condition.
- Protocol and transfer-contract versions are reported explicitly by the Blender bridge. The host does not display secrets or treat an open socket as proof that an MCP client is connected.

### 2. Unreal Engine integration

The Unreal plugin provides native Editor-side inspection and reviewed editing paths for supported operations. Current documented areas include:

- Project, world, actor, asset, class, Blueprint, and bounded Gameplay Ability System inspection.
- Content Browser selection inspection, exact asset opening, and selection synchronization. These navigation operations do not themselves edit or save the selected asset.
- Typed preview/apply operations for supported actors, Blueprint graphs, materials, DataAssets, and Landscape workflows.
- A native loaded-package dirty-state observer, with stable paging for one inventory request and explicit unresolved classifications.
- A scoped Landscape operation set for height data, generation, coastline work, cancellation, save/reload stages, and validation reporting. World Partition and city-scale performance, collision, visual, and independent reload requirements remain separate acceptance gates.
- Blueprint inspection improvements, including paged large-graph inspection and tracing. A transient 1,001-node native inspection fixture passed on October 26.
- A typed Blueprint edit foundation for moving nodes, setting primitive pin defaults, and connecting or disconnecting pins, backed by targeted journals and guarded rollback logic. Source checks and a full Editor-target build passed, but the latest reopen hit a TedsOutliner/LevelEditor startup failure before the queued native editing tests ran. The new editing operations therefore remain unaccepted in a live Editor/client workflow.

The plugin is not a universal editor for all Unreal functionality. Supported operations, asset types, graph structures, and persistence behavior remain bounded and documented individually.

### 3. Blender production and asset workflows

ForgeMCP's Blender adapter has grown from scene inspection and transfer into reviewed modeling, UV, material, rigging, and animation workflows:

- Inspect scenes, objects, meshes, materials, rigs, weights, and animation data.
- Create and revise supported mesh geometry, UV layers, seams, unwraps, and UV island packing; inspect evaluated rig/skin geometry and supported constraints.
- Review and apply supported material-node and animation-action edits.
- Bind or reweight an existing mesh through explicit reviewed operations, including native automatic skin weights when the required armature and mesh are supplied.
- Support selected Auto-Rig Pro operations through an allowlist of four reviewed operations. Auto-Rig Pro must be enabled and a suitable existing reference armature must already be present; ForgeMCP does not create that armature automatically.
- Export and import supported static meshes between Blender and Unreal with transfer receipts, reconciliation, and recovery interfaces. This is a reviewed transfer workflow, not live synchronization.

#### Visual feedback and modeling

- `blender_capture_viewport` returns actual Blender GPU viewport pixels in MCP image responses, including current, orthographic, and three-quarter views with consistent capture metadata.
- `blender_get_render_image` retrieves completed render output from jobs owned by the selected adapter session.
- Geometry iteration remains bounded and reviewed. Existing mesh-editing limits are retained, while the visual feedback work added selected higher-capacity creation, vertex patching, and face-material operations.
- Image transfer validates session identity, payload limits, dimensions, structure, and hashes before decoding and reducing output size. Temporary GPU and viewport state is restored after capture.
- Disposable Blender 5.2.3 validation recorded successful GUI MCP image delivery, a reviewed geometry correction, and a completed render. The fixture demonstrated the feedback loop; it was not a completed character asset.

#### High-capacity mesh diagnostics

- Additive asynchronous, cancellable topology jobs support synthetic input capacities up to 5,000,000 vertices, edges, faces, and evaluated triangles per category, with up to 15,000,000 face corners and bounded result pagination.
- The diagnostic scope includes connectivity, boundary and non-manifold counts, degenerate geometry, winding, duplicate candidates, sliver triangles, non-planarity candidates, connected components, and closed-shell orientation candidates.
- The five-million-element headless Blender 5.2.3 stress runs passed on October 30. They demonstrate source and synthetic capacity behavior, not successful use through every installed client or interactive scene.

#### Mesh analysis and conservative repair

The current local source adds an analyze-only job, a conservative repair job, detailed reports, highlighting, progress, and cancellation. Repair creates a separate candidate object and mesh datablock; it does not edit or save the source object. The supported cleanup is intentionally narrow:

- Remove zero-area or under-scale faces, dependent orphan edges, and isolated vertices on eligible static meshes.
- Correct inconsistent winding only for a single, closed manifold component after the required bounded duplicate checks complete without candidates and the result passes topology checks.
- Skip topology cleanup for meshes with modifiers, vertex groups, shape keys, or animation. Reject or leave ambiguous cases such as open/non-manifold meshes, multiple components, incomplete scans, or uncertain shell orientation for review.

This is not a general mesh-repair system. Self-intersection and surface-overlap analysis, T-junctions, seam welding, hole filling, general non-manifold correction, internal-face intent, surface-deviation checks, and animation deformation validation are not implemented or remain `NOT_RUN`.

For the 956,257-vertex `Hand.blend` mesh, the October 31 read-only analysis found boundary and non-manifold edges, winding conflicts, and sliver candidates. Duplicate scans exceeded their safety bounds, so the safe winding-repair gate failed and no candidate was created. The source mesh remained unchanged.

#### Blender sidebar and LiveMotion scaffold

- The sidebar has a wide ForgeMCP banner, Connection Diagnostics, collapsible Advanced Diagnostics, LiveMotion, Settings, and Send to Unreal sections.
- Bridge state is distinguished from MCP host state. Host connection and transport remain **Unknown** without verified host telemetry.
- LiveMotion currently consists of disabled Camera, Hand Tracking, and Motion placeholders. Camera capture, MediaPipe, retargeting, and continuous skeletal animation are not implemented.
- Runtime panel registration was verified after reload, but the October 31 record could not verify the sidebar visually or at narrow widths because screenshot capture was unavailable.

#### Codex Blender skills

The repository includes a 94-skill Blender production pack from Arjun Shukla's Blender Skills project, pinned to an upstream commit with its MIT license and attribution preserved. These skills guide planning and art direction; they do not add Blender runtime or MCP capabilities.

### 4. Documented end-to-end hand milestone

ForgeMCP was used in a Blender hand-rigging milestone that produced a reopened 22-bone custom rig, automatic weights on all 9,584 vertices, sampled finger-motion checks, and a keyed Action. This demonstrates an asset workflow; it is not itself a new Auto-Rig Pro capability. The finger flexion was initially reversed and corrected on a versioned copy. Sampled poses were checked, but continuous playback and full production acceptance remain unverified.

### 5. Packaging, release, and documentation improvements

- The October 24 testing kit provides coordinated Windows x64 packages for UE 5.6.1, Blender 5.2.3 LTS, and the Python MCP host, with installation instructions, hashes, and a verification manifest.
- Packaging work adds explicit build requirements, package-content checks, clean-profile Blender lifecycle checks, and separate evidence for source tests, native builds, runtime use, and saved/reloaded behavior.
- The ForgeMCP Encyclopedia and dated development reports retain successful, failed, and blocked milestones rather than treating every source change as a completed feature.
- Repo-local Blender skills, a ForgeMCP capability map, and bridge guidance help Codex use the actual typed tools and respect session identity, preview/apply, persistence, and visual evidence boundaries.

## Verification status as of this snapshot

| Evidence gate | Latest recorded result |
| --- | --- |
| Published October 24 kit | Python checks recorded 562 passing tests; Blender package lifecycle checks and package integrity checks passed. Unreal Editor target/package evidence is documented separately. |
| Blender visual feedback | Automated and disposable Blender 5.2.3 GUI acceptance passed for the image feedback path. This does not establish acceptance of every new Blender feature. |
| Five-million-element diagnostics | Synthetic Blender 5.2.3 headless stress runs passed. No claim is made that the installed MCP client exposes every new diagnostic tool. |
| Mesh repair source and fixtures | Compile and Ruff checks passed; Blender 5.2.3 background fixture suite passed. Full Python run reported **640 passed and 13 errors**, all recorded in `test_blender_render_ownership.py` because the regular CPython runner could not import Blender's `mathutils`. |
| Local Blender package/install | `0.2.49-alpha.1` ZIP built with 21 entries; installed file bytes matched the package. Prior installation was preserved in backups. Blender 5.2.3 relaunched and reconnected as `blender-24376`; add-on version and installed module path were verified. |
| Mesh repair MCP tool exposure | **Pending:** the running MCP host remained `0.3.15` and its registry did not expose the new analyze-only MCP tools. Blender-side report/highlight operators were present in its command catalog. |
| Sidebar visual acceptance | **Not verified:** layout, banner proportions, narrow-width behavior, and expand/collapse appearance still need a visual inspection in Blender. |
| Latest Unreal Blueprint editing | Source tests/build evidence passed, but the latest Editor startup failed before native edit tests ran; apply, rollback, persistence, and current client exposure remain unverified. |

The live Blender evidence above is the latest recorded validation, dated October 31 with installation/relaunch activity recorded at the start of November 1. This summary is a repository and documentation audit; it does not claim a fresh live-session probe was performed while writing this file.

## Current gaps and next acceptance work

1. Register and expose the new mesh-analysis tools through the running MCP host, then verify discovery and a bounded read-only call from the intended client.
2. Inspect the installed Blender sidebar at normal and narrow widths, including panel collapse behavior and access to existing controls.
3. Extend mesh-repair coverage only with additional narrow, safe operations and explicit checks; retain the source-preserving behavior and disclose unsupported geometry classes.
4. Resolve the recorded Unreal Editor startup blocker, then run the queued Blueprint edit tests in a disposable project and verify client exposure, rollback, save, and independent reload.
5. Complete separate Unreal Landscape, World Partition, collision, visual, performance, and independent reload gates before claiming production readiness.
6. Keep the add-on `0.2.49-alpha.1` and other working-tree changes as local development state until release packaging and publication are explicitly completed.

## Source records

- [README and testing package status](../README.md)
- [Latest development updates](../ForgeMCP_Encyclopedia/00_Master_Index/Latest_Development_Updates.md)
- [Development timeline](../ForgeMCP_Encyclopedia/00_Master_Index/ForgeMCP_Development_Timeline.md)
- [October 20 coordinated release record](../ForgeMCP_Encyclopedia/07_Builds_and_Versions/ForgeMCP_Release_0.3.14_2026-10-20.md)
- [Blender visual feedback and modeling evidence](../ForgeMCP_Encyclopedia/03_Development_Reports/ForgeMCP_Blender_Visual_Feedback_Upgrade_2026-10-29.md)
- [Blender mesh repair contract and October 31 validation](blender_mesh_repair.md)
- [Blender sidebar and diagnostics status](blender_sidebar.md)
- [Blueprint infrastructure progress and acceptance matrix](../ForgeMCP_Encyclopedia/03_Development_Reports/ForgeMCP_Blueprint_Progress_Update_2026-10-26.md)
- [Hand rigging, skinning, and animation milestone](../ForgeMCP_Encyclopedia/03_Development_Reports/ForgeMCP_Hand_Rigging_Skinning_Animation_Milestone_2026-10-30.md)

