# ForgeMCP Blender Capability Map

This is the current agent-facing map of ForgeMCP's Blender adapter. MCP tool schemas
and live responses are authoritative. Recheck them after adapter changes; this page
does not promise support for all of Blender or for every workflow in the specialist
skills.

## Session identity

Use `forge_status` and `forge_list_sessions` to inspect host and adapter state. Use
`forge_ensure_connected` to rediscover connections when needed. Select one explicit
Blender `session_id` if sessions are ambiguous, then verify that same session with
`blender_scene_info`. Confirm the loaded `.blend` path, active scene, version, mode,
and target inventory before planning changes.

## Read-only inspection

CAD Sketcher 0.32.1 has a typed native sketch/loft path in the development adapter:
`blender_inspect_cad_sketch`, `blender_preview_cad_sketch`,
`blender_preview_cad_loft`, and `blender_apply_cad_sketch`. See
[the bounded API and regeneration contract](../../../docs/cad-sketcher.md).
Recheck live capabilities after installing/reloading the adapter. Operator catalog
entries remain discovery-only and do not authorize arbitrary operator execution.

| Tool | Evidence |
| --- | --- |
| `blender_scene_info` | Active scene, file, version, mode, object inventory, units, timeline and frame rate |
| `blender_inspect_object` | Exact object summary |
| `blender_inspect_mesh_geometry` | Bounded vertex and face pages |
| `blender_inspect_mesh_topology` | Source connectivity, face valence, boundaries, non-manifold edges, degenerate faces, quantized coincidence/symmetry candidates; not animation approval |
| `blender_capture_viewport` | Actual GUI GPU pixels as an MCP PNG/JPEG image; current or individually framed canonical views; viewport state restored |
| `blender_get_render_image` | Full decoded pixels from a completed frame owned by the explicit session/job; no path input |
| `blender_inspect_mesh_edges` | Bounded edge pages |
| `blender_inspect_mesh_uvs` | Bounded UV-layer loop pages |
| `blender_inspect_material` | Material node and input summary |
| `blender_inspect_properties` | Supported typed target's properties and editability |
| `blender_inspect_animation` | Active Action curves and keyframes in bounded pages |
| `blender_inspect_rig` | Paged armature hierarchy, constraints, optional weights/evaluated data; 2,048 bones maximum |
| `blender_preview_pose_cleanup` / `blender_apply_pose_cleanup` | Background Tanya Workspace copies only. See [Tanya pose maintenance](../../../docs/TanyaPoseMaintenance.md) for modes and verification. |
| `blender_inspect_character` | Paged shape keys, drivers and NLA; active Actions, visibility, optional bounded evaluated mesh counts |
| `blender_list_geometry_node_groups` | Paged Geometry Nodes group inventory and ForgeMCP ownership |
| `blender_inspect_geometry_node_group` | Bounded node, socket, link, and paged modifier-use inspection |
| `blender_inspect_skin` | Bounded vertex weight pages |
| `blender_list_objects` | Paged exact active-scene object catalog with roots, parents, bounds, and mesh metadata |
| `blender_inspect_mesh_binding` | Static-mesh transfer binding and revisions |
| `forge_search_api_docs` | Version-specific local Blender API documentation; documentation only, never execution permission |

Use each tool's current schema for parameters, paging, and limits. Inspection does not
authorize an edit.

## Typed scene recipes

`blender_preview_scene` accepts bounded operations from the current `SceneOperation`
allowlist:

`create_mesh`, `set_vertices`, `set_mesh_geometry`, `set_uv_coordinates`,
`patch_vertices`, `assign_face_material`,
`create_uv_layer`, `smart_uv_project`, `unwrap_uv`, `pack_uv_islands`,
`set_mesh_edge_seams`, `set_transform`, `create_material`, `assign_material`,
`create_collection`, `keyframe`, `set_keyframe`, `scene_settings`,
`duplicate_object`, `set_material_input`, `edit_material_graph`, `create_armature`,
`bone_keyframe`, `bind_mesh`, `reweight_mesh`, `auto_bind_mesh`,
`patch_skin_weights`, `create_ik_constraint`, `create_empty`, `set_frame`,
`add_modifier`, and `set_modifier_settings`.

These operation names are not unbounded Blender features. The schema imposes limits on
geometry, names, values, node graphs, rig data, UV pages, modifiers, and other inputs.
Preview first, review the native plan, apply only authorized changes, and read the
affected data back. Apply does not save the active `.blend`.

Custom creation/topology replacement accepts up to 4096 vertices and 8192 faces, also
bounded by the existing 256 KiB recipe limit. Legacy `set_vertices` remains 128 vertices.
`patch_vertices` accepts 1-256 unique index/co entries on an existing local mesh of up
to 100k vertices, preserving the original datablock and existing UVs/weights. Face
material assignment accepts 1-512 unique face indices and a known material. Existing
typed preview/apply, stale-state checks and rollback apply to these changes.

`blender_preview_origin_to_geometry` and `blender_apply_origin_to_geometry` operate
on one exact mesh object per call. The adapter establishes an isolated selection,
runs Blender's native Origin to Geometry operator, restores prior selection, and
checks uniform local recentering, world-space geometry, child transforms, and
parenting. It rejects unsupported contexts and flags likely custom pivots, animation,
constraints, linked/shared data, shape keys, enabled modifiers, and oversized meshes.
See the [capability inventory](../../../docs/blender-capability-inventory.md) for
real-Blender evidence and exact workflow status.

## Tanya photo studio

`blender_preview_photo_studio` / `blender_apply_photo_studio` provide the fixed
Tanya studio build and render setup. The build is restricted to the verified
`Tanya_PhotoStudio_Working_` copy, fixed staged output copy or the separate
`Tanya_Photo_Studio.blend` output;
it inspects the exact Tanya scene and does not edit the open source `.blend`. It adds
the named `TANYA — PHOTO STUDIO` collection, six lights, eight cameras with aim
targets, a matte cyclorama and deterministic 1,000,000 / 2,938,770 point density for
rendering. Configuration is limited to those studio cameras, the existing Genesis
source or cached playback, animation frames 2–76, Eevee/Cycles, bounded Cycles
samples, fixed resolution presets, lighting and background controls, and a
disposable 8 cm DAZ IK hand-pose check. The `landscape_preview` preset is 960×540
for engine compatibility checks.

In a studio configuration, `solid_blue=true` previews the Genesis object color
and connects a unit-strength emission shader to the shared point material.
The previous shader nodes remain available. Save a separate copy before promotion.

Large Tanya render snapshots use a narrowly scoped point-cloud exception for the
verified studio file; the generic Creative mesh limits remain in force elsewhere.
Only the `save_copy` and `render` actions are available through Creative in that
large scene. Render from an isolated studio copy, poll the returned job, retrieve
the owned frame with `blender_get_render_image`, and visually review it. EEVEE and
Cycles CPU/GPU availability must be reported from the live machine. See the
[Tanya photo-studio skill](../tanya-photo-studio/SKILL.md).

## Bounded Geometry Nodes recipes

`blender_preview_geometry_nodes` and `blender_apply_geometry_nodes` provide a separate
typed Geometry Nodes path. It supports the schema's fixed node/socket allowlists,
bounded node properties and socket defaults, group-interface sockets, exact node links,
material assignment, and reviewed Geometry Nodes modifier add/input/order/enable
operations. Preview validates against a temporary copy using the installed Blender
RNA, then removes it. Apply is single-use, stale-state checked, rollback guarded and
does not save the active `.blend`. Only ForgeMCP-owned node groups and modifiers can be
removed. A group with users must have its owned modifiers removed in a prior recipe.
See [the Geometry Nodes contract](../../../docs/blender-geometry-nodes.md).

## RNA-driven creative previews

`blender_preview_creative` supports one reviewed operation per transaction. Actions
currently include:

- `create_object`: reviewed primitives and supported camera, light, empty, or world
  creation.
- `edit_properties`: allowlisted typed RNA properties on supported targets.
- `create_material_graph`: a bounded material node graph using native RNA validation.
- `keyframe`: explicit numeric keys on supported animatable properties.
- `mesh_operator`: operators from ForgeMCP's audited mesh-operation allowlist on
  eligible local meshes.
- `create_modifier` and `create_constraint`: native types subject to the adapter's
  validation; simulation and Geometry Nodes modifier types remain rejected here and
  use the separate bounded Geometry Nodes recipe path.
- `save_copy`: create a new `.blend` copy at an approved, protected path; overwrite is
  rejected.
- `render`: run a bounded PNG render job from a saved snapshot in a separate process.

Use `blender_list_commands`, `blender_inspect_command`, `blender_list_rna_types`,
`blender_inspect_rna_type`, and `blender_inspect_properties` for native discovery.
Catalog presence is not execution permission; `discovery_only` entries cannot be
applied. The typed schemas and preview response are the operation gate.

## Optional Auto-Rig Pro operations

`blender_preview_autorigpro` / `blender_apply_autorigpro` are an explicit opt-in path
for Blender sessions where Auto-Rig Pro is already enabled. They support only
`add_limb`, `guess_fingers`, `match_to_rig`, and `bind_to_rig`, against exact local
armature and mesh names. The preview checks the registered operator schema, reports
the enabled add-on version and expected effects, and expires after five minutes.
Apply requires the exact preview ID, rechecks scene and target-data revisions plus the
add-on version, and restores the previous selection/active object afterward. Binding
is limited to eight explicit meshes, 1,000,000 source vertices, 2,000,000 faces,
and 3,000,000 edges total. The ARP stale-state check avoids serializing unrelated
scene mesh payloads and hashes the explicit target geometry, topology, transforms,
and existing weights within those bounds. The active
`.blend` is not saved. Auto-Rig Pro's `add_limb` preset enum can be dynamically
supplied by the add-on and may not appear in RNA discovery; in that case the preview
validates only a bounded identifier string and reports that limitation, so use the
exact preset identifier exposed by the add-on's current UI. The native operator
remains authoritative.

Auto-Rig Pro behavior remains the third-party add-on's responsibility. Generated rig
and weight changes may not be reversible by this adapter; inspect the preview and the
post-apply scene before continuing. The current path does not create Auto-Rig Pro's
reference armature or place reference bones. A standalone hand therefore still needs
an existing suitable local Auto-Rig Pro armature/reference setup before these calls;
otherwise use ForgeMCP's reviewed native `create_armature` recipe for explicitly
defined bones, or continue the setup manually in Auto-Rig Pro. Runtime schemas and
version metadata are required; unsupported add-on states fail closed.

This does not currently make the connected `Hand.blend` rig-ready: its
`Hand_ARP_Base` object is a generic one-bone scaffold, not a suitable Auto-Rig Pro
reference setup. The installed Auto-Rig Pro 3.78.62 exposes its documented `Empty` preset,
but that preset is only a blank reference armature. Its built-in arm limb includes an
arm/forearm/hand chain plus fingers, rather than a hand-only rig; positioning those
reference bones is a separate required setup step. Auto-Rig Pro Smart is documented
for humanoids, and its Quick Rig conversion expects an existing arm, forearm and hand
skeleton. ForgeMCP does not yet have a typed operation that creates and places a
hand-only Auto-Rig Pro reference skeleton from this mesh. Do not claim this asset can
be rigged directly with the current adapter.

For large scenes, open the intended saved copy and request `render` with
`use_saved_file: true`. The preview identifies the file and its SHA-256.
Pack assets or use resolvable absolute paths before staging. This option uses the
saved bytes and does not change scene edit limits.

For renders, poll `blender_render_job_status`. It reports process completion and file
metadata, including dimensions and output paths; it does not inspect image appearance.
`blender_cancel_render_job` is an explicit mutation and requires its job ID confirmation.

Use `blender_get_render_image` after completion to actually receive pixels. PNG source
limits are 16 MiB, 16M pixels and 8192 per axis; larger sources fail safely. The host
fully decodes, downsizes/compresses to PNG/JPEG at most 710,000 bytes and 1600 per axis.
Image bytes travel over authenticated session-owned chunks, not shared host paths.
Capture handles expire after 60 seconds and are released after delivery; render-image
retrieval expires after 24 hours and never replays files from earlier adapter lifetimes.

Viewport capture accepts 64-1600 per axis. Canonical front/rear/left/right orthographic
and three_quarter perspective views require the same explicit center/vertical span.
Each image reports its view, scene, matrices, dimensions and capture method. Overlay/
gizmo visibility is temporarily suppressed by default and restored, as is GPU viewport
state. Headless/no-viewport/disconnected cases return errors. Rendered viewport mode
is rejected; use a render job for beauty images. No batch multiview endpoint is added.

## Asset transfer

`blender_preview_export` and `blender_apply_export` support reviewed export of eligible
static meshes into private transfer staging. They do not save the `.blend` and do not
complete Unreal import. Blender-to-Unreal and Unreal-to-Blender transfer tools are
separate preview/apply workflows: inspect both explicit sessions and the target before
using them, and report each stage separately.

The Blender importer exposes typed `blender_preview_import` / `blender_apply_import`
MCP tools for bounded staged FBX/OBJ static meshes. Until each format passes a real
Blender fixture test, treat import as discovery-only/unqualified rather than executable.

## Not exposed by the current adapter

- Arbitrary Python, `bpy`, `eval`, shell-to-Blender execution, or execution of any
  unreviewed Blender operator.
- Automatic reference reconstruction or an operation that certifies visual matching.
- Sculpt brushes, Dyntopo, production Multires sculpting, automatic anatomical retopology,
  baking a production texture set, or a general skeletal export/Unreal acceptance pipeline.
- Saving the currently open `.blend` in place, overwriting an existing file, or
  deleting arbitrary scene data.
- General-purpose geometry-node authoring, cloth/hair/soft-body/fluid simulation,
  arbitrary texture painting, or arbitrary third-party generator integrations.
- General export of every format or automatic engine import/placement as part of the
  Blender export operation.

When a request needs one of these, keep the supported work bounded and report the
remaining operation as unsupported or awaiting separate visual/manual acceptance.
