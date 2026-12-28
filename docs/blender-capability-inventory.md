# ForgeMCP Blender capability inventory

This inventory distinguishes supported Forge operations from native Blender
discovery. A native operator appears in Blender's catalog by default; it is
executable only when Forge has a dedicated typed adapter and the exact operator
path has passed a real Blender test. Catalog presence and RNA schema inspection
alone never grant execution.

For operator-level status, the live `blender_list_commands` and
`blender_inspect_command` responses are authoritative. The source registry is
`VERIFIED_OPERATOR_EXECUTION` in `blender-addon/majestic_forge/creative.py`.
Requalify an operator in a disposable Blender scene before adding it to that
registry.

## Qualified native operators

| Blender operator | Status | Forge path | Evidence |
| --- | --- | --- | --- |
| `object.origin_set` with `ORIGIN_GEOMETRY` / `MEDIAN` | Executable | `blender_preview_origin_to_geometry` then `blender_apply_origin_to_geometry`; one exact mesh object per preview | Blender 5.2.6 scratch scene with two offset meshes, child object, selection restoration, and independent mesh checks; then one mesh in a disposable Troy Capital Ship copy. World vertex displacement was at most `3.26e-9` Blender units. |
| `mesh.primitive_uv_sphere_add` | Executable | `blender_preview_creative` / `blender_apply_creative`, action `create_object` | Real Blender 5.2.6 scratch call through Forge; mesh read back after apply. |
| `mesh.subdivide` | Executable | `blender_preview_creative` / `blender_apply_creative`, action `mesh_operator` | Real Blender 5.2.6 scratch call through Forge; edited mesh read back after apply and original datablock retained. |
| Every other registered `bpy.ops` operator | Discovery-only | `blender_list_commands` / `blender_inspect_command` | No individually qualified execution path is recorded. The adapter rejects these from creative apply even if their RNA schema is searchable or their names appear in an old allowlist. |

The origin adapter rejects non-Object Mode, missing/hidden/non-mesh targets,
linked or shared mesh data, shape keys, enabled modifiers, oversized meshes,
constraints or animation on the target/its ancestry/descendants, and names or
custom tags that suggest a hinge/pivot. These cases return a reason for manual
review. A successful apply selects only the reviewed target, calls Blender's
native operator once, restores the selection/active object, checks world-space
mesh vertices and descendant transforms, and rolls back a failed verification.
The adapter never joins meshes, applies transforms, saves the active file, or
accepts a list of targets.

## Workflow functions

| Workflow | Executable functions | Discovery-only or setup guidance | Unsupported scope / reason |
| --- | --- | --- | --- |
| Object and mesh editing | `blender_preview_scene` / `blender_apply_scene` for the documented `SceneOperation` allowlist; `blender_preview_creative` / `blender_apply_creative` for typed actions and qualified operators; `blender_preview_origin_to_geometry` / `blender_apply_origin_to_geometry`; `blender_list_objects`; bounded mesh geometry, edge, UV, topology, and repair tools. | Operator/RNA catalogs and schema inspection are read-only. An operator must be promoted individually after native test evidence. | Arbitrary `bpy`, unrestricted operators, deletion, arbitrary file overwrite, sculpt/Dyntopo, production Multires sculpting, and arbitrary geometry-node scripts are not exposed. |
| Materials | Typed material creation/assignment, bounded built-in shader graph creation/editing, input inspection and edits, face material assignment, and material graph validation are available through the native scene/creative preview/apply paths. `blender_inspect_material` is read-only. | Shader-node RNA search and schema inspection explain native properties but do not make unsupported node workflows executable. | General texture painting, production texture baking, script/group shader nodes, and unbounded node graph execution are not exposed. |
| Rigging and animation | `blender_preview_scene` / `blender_apply_scene` support the listed bounded armature, bind/weight, IK, and keyframe recipes; `blender_inspect_rig`, `blender_inspect_skin`, `blender_inspect_animation`, and `blender_inspect_character` read bounded native state. Auto-Rig Pro has its own exact preview/apply adapter for four documented actions. | Add-on operator/RNA discovery and setup instructions do not create a compatible rig or qualify untested operators. | General third-party rig automation, arbitrary simulation/deformation, a complete skeletal export/engine acceptance pipeline, and automatic rig suitability certification are unsupported. |
| Cameras and rendering | Typed camera/light creation and property edits, viewport capture, bounded PNG render jobs, owned render image retrieval, and new-file `save_copy` are available through reviewed paths. | Camera/render RNA catalogs and property schemas are discovery. Render completion is separate from image retrieval and visual review. | Active-file overwrite/save, arbitrary render engines/formats, unrestricted output paths, and automatic visual approval are not exposed. |
| Import and export | `blender_preview_export` / `blender_apply_export` stage eligible static meshes. Blender/Unreal transfer and binding remain separate explicit workflows. | Typed `blender_preview_import` / `blender_apply_import` endpoints and bridge exist, with generated transfer IDs, exact byte count and SHA-256, private staging, one new object, and static mesh limits for FBX/OBJ. They remain discovery-only / unqualified until each format passes a real Blender fixture test. Native format operators and schemas are discovery. | Every Blender format is not supported. Export staging is not Unreal import or placement; general skeletal export and an end-to-end engine acceptance pipeline remain unsupported. |

## Current workflow closures and next qualification order

1. **Object and mesh editing:** closed the Troy origin blocker with a dedicated,
   per-object adapter and added a paged active-scene object catalog for exact
   hierarchy/part identity. Only the three operators in the qualified table are
   promoted; the rest remain non-executable until tested.
2. **Materials:** retain the existing bounded native graph paths. The next gap is
   qualification of individual shader node/operator operations; do not promote
   from RNA availability alone.
3. **Rigging and animation:** retain typed native recipes plus explicit
   Auto-Rig Pro operations. Add only narrowly scoped, fixture-tested operations
   where the inventory shows a concrete workflow gap.
4. **Cameras, rendering, and import/export:** keep camera setup, render process,
   pixel retrieval, export staging, and import/placement as separate evidenced
   stages. Add formats only with a typed contract and live disposable-scene test.

The import endpoints are a wiring closure only. They are deliberately not marked
executable until FBX and OBJ each pass a disposable real-Blender fixture test.

The complete API descriptions and recipe limits remain in the
[ForgeMCP Blender capability map](../.agents/skills/references/forgemcp-capability-map.md).
