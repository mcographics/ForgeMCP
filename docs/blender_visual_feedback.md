# Blender visual feedback and modeling control

This source upgrade adds real visual evidence to the existing authenticated ForgeMCP
Blender adapter. It does not replace the server or expose arbitrary Python execution.
The October 24 binary testing kit does not include this upgrade. Install the source
host dependencies (`Pillow 13.0.0` is pinned in the lock file), update the source add-on,
and refresh the MCP client before expecting the new tools in that client's catalog.
Keep a user's open project intact during installation; use a disposable session for
acceptance rather than reloading its add-on to test a code change.

## Tools

### `blender_capture_viewport`

Read-only. Returns a metadata `TextContent` plus a real MCP image item, using the same
FastMCP `Image` delivery mechanism as `unreal_capture_screenshot`. The adapter draws
the actual scene/view layer through `GPUOffScreen.draw_view3d`, reads RGBA pixels from
the framebuffer and encodes PNG bytes. This is neither a scene-property visualization
nor a generated reference replacement.

Parameters: explicit `session_id` when sessions are ambiguous; `view` (`current`,
`front`, `rear`, `left`, `right`, `three_quarter`); `width`, `height` (64-1600, default
1024x768); `image_format` (`jpeg` default or `png`); optional `include_overlays`.
Canonical views require `framing: {center: [x,y,z], vertical_span: number}`. Current
capture requires no framing argument and retains the current orientation/framing.

Example, after verifying session identity and inspecting model bounds:

```json
{
  "session_id": "<freshly discovered Blender ID>",
  "view": "front",
  "width": 768,
  "height": 1152,
  "image_format": "png",
  "framing": {"center": [0.0, 0.0, 0.9], "vertical_span": 2.1}
}
```

Use exactly the same framing and aspect ratio for rear/left/right captures. These
are orthographic; three_quarter uses a documented 40-degree vertical perspective
projection with a fixed fit distance. Coordinates use Blender Z up: front from -Y,
rear +Y, left -X, right +X. No batch endpoint is necessary: request and inspect each
view separately. This also bounds one main-thread GPU operation per request.
If compression limits cause different output sizes, compare normalized landmark
positions using the reported source/output dimensions rather than unscaled raw pixels.

The largest 3D viewport belonging to the active scene supplies its drawing settings.
Metadata identifies scene, orientation, matrices, shading, original/output dimensions,
format, method and the resolved session. Camera, view matrices, selection and window
layout are not assigned. Overlay/gizmo visibility is temporarily suppressed by default
and restored in `finally`; GPU framebuffer/viewport state is restored and the offscreen
is freed even on failure. `include_overlays: true` retains debug overlays in the image.

GUI capture executes inside the adapter's existing main-thread timer and a scoped
window/area/region context. Headless Blender returns `headless_blender`; no matching
3D area returns `viewport_unavailable`. Rendered viewport mode returns `viewport_busy`
to avoid launching a costly path-traced view; use a render job for beauty output.
Disconnection and session ambiguity preserve the existing connection error contracts.

### `blender_get_render_image`

Read-only. Accepts `job_id`, its explicit owning `session_id`, an optional frame number
(defaults to the first job frame), output width/height and PNG/JPEG format. Poll
`blender_render_job_status` until completion first. Retrieval requires a successful
process exit, every expected frame, matching dimensions and a selected PNG from the
job's private folder. It rejects paths, unknown jobs, other adapter lifetimes,
out-of-range frames, cancelled/failed/incomplete jobs, expired retrieval, symlinks,
reparse points, hardlinks and changed file identities. Retrieval expires after 24h.

`blender_render_job_status` keeps its previous header/process evidence and output
shape. The image tool provides stronger full-decode evidence without changing the
meaning of historical status receipts. It never saves the active user scene, reruns
a render, adopts old files or accepts an arbitrary filesystem path.

### `blender_inspect_mesh_topology`

Read-only source-topology report for an exact named mesh. Reports connectivity and
component sizes, face valence/quad counts, boundary/wire/overconnected edges, inconsistent
shared-edge winding, degenerate faces, material face counts, coincident-coordinate and
local-X symmetry candidates.
The latter use 1e-6 coordinate quantization and are candidates rather than a weld or
geometric tolerance proof. This existing synchronous compatibility tool remains capped at
100k vertices, 300k edges, 200k faces and 600k corners and excludes evaluated modifiers.
Self-intersections, anatomical joint-loop quality and deformation suitability are not
certified by this report.

### High-capacity topology diagnostic jobs

`blender_start_mesh_topology_diagnostic` returns a job ID immediately. Poll with
`blender_mesh_topology_diagnostic_status`; cancellation requires the same job ID as
confirmation through `blender_cancel_mesh_topology_diagnostic`. One diagnostic may be
active per Blender session. Up to 16 compact terminal receipts are retained for ten
minutes. Job controls are additive; the compatibility tool above keeps its original
response shape and limits.

The Blender add-on preferences set independent per-mesh capacities for source vertices,
source edges, source faces and evaluated triangles. Each defaults to 5,000,000 and cannot
be configured above that hard ceiling. Evaluated mode also checks evaluated vertex, edge
and face totals against their configured category limits. The diagnostic reports source
and evaluated triangle counts separately. Source triangles are capped at 5,000,000 as a
derived-work safety limit; face corners are capped at 15,000,000.

Results contain counts, bounded samples of at most 32 items, a face-valence histogram,
and the largest 32 connected components. They include boundaries, wire/loose edges,
loose vertices, non-manifold and overconnected edges, winding conflicts, degenerate
faces and disconnected components. Duplicate-coordinate and local-X symmetry candidate
checks are opt-in, use 1e-6 coordinate quantization, and are limited to 100,000 vertices.
They are candidate reports, not weld decisions or geometric tolerance proofs.

The add-on preferences provide a 256 to 4,096 MiB working-memory budget (default
1,024 MiB) and a 1 to 1,200 second analysis-worker budget (default 1,200 seconds).
The estimate covers packed diagnostic snapshots and analysis buffers; Blender's base
process memory and native dependency-graph allocation are platform-dependent. Blender
RNA snapshot reads and dependency-graph evaluation are native calls and cannot be
interrupted mid-call. The worker checks cancellation and deadlines at bounded intervals.
No diagnostic saves the active scene or writes a `.blend` file.

Synthetic headless validation on Blender 5.2.3 LTS (October 30, 2026) completed 5,000,000
vertices in 5.82 s (412.9 MiB peak process working set), 5,000,000 edges in 13.60 s
(540.5 MiB), 5,000,000 faces in 28.08 s (721.8 MiB), and 5,000,000 evaluated triangles
in 120.67 s (721.7 MiB). The evaluated-triangle estimate was 988 MiB under the default
1,024 MiB diagnostic budget. A 5,000,000-corner raw face reconstructed through 19,532
pages of at most 256 indices in 120.86 s; the largest summary response was 193,113 bytes
and its process peak was 842.0 MiB. These working-set measurements include a fresh Blender
process baseline but are machine- and fixture-specific. They do not predict the native
memory cost of arbitrary modifiers or the user's existing scene. The 5,000,000-face
cancellation fixture completed capture in 24.37 s and then cancelled during worker
analysis; main-thread RNA/dependency-graph calls remain non-interruptible until they
return.

Raw geometry remains paged: vertex, edge and face pages are at most 256 items. A raw face
page returns at most 32,768 face-corner indices in total. High-valence faces expose a
truncation marker and are completed through `blender_inspect_mesh_face_vertices`, which
pages at most 256 corners. The existing one-megabyte native response ceiling is unchanged.

### Read-only capacity scope and retained lower safeguards

The 5,000,000 capacities apply to read-only inspection and diagnostics. They do not raise
limits on mesh edits, scene snapshots or asset transfer:

- `create_mesh` and `set_mesh_geometry` remain limited to 4,096 input vertices and 8,192
  faces; legacy `set_vertices` remains limited to 128 entries. Existing topology
  replacement guards still require a plain mesh and cap existing objects at 100,000
  vertices and 200,000 faces.
- Audited mesh operators retain their 100,000 input/predicted-geometry limits and
  250,000 result-vertex guard. Smart UV projection and unwrap remain capped at 200,000
  loops.
- Creative scene snapshots retain the 500,000 source-vertex total limit across the
  scene. Rig evaluated inspection remains capped at 100,000 total evaluated vertices
  and 32 related meshes; weight scans retain their 100,000-vertex query limit.
- Static export retains its 100,000-vertex, 200,000-triangle, 2,000,000-attribute-value
  and 64 MiB artifact limits. FBX import retains 100,000 vertices and 200,000 triangles;
  OBJ retains its 600,000-vertex/200,000-face input checks and 100,000 post-weld limit.
- The 256 KiB scene recipe, 512 KiB native request and one-megabyte native response
  limits remain unchanged.

## Transfer, decoding and resource limits

- All new commands run after existing constant-time session authentication. The host
  pins subsequent requests to the resolved session; another session cannot retrieve
  a capture handle or render job owned by this adapter.
- Native payloads stay within the existing one-megabyte response limit. Opaque,
  session-local capture handles deliver at most 192 KiB per authenticated chunk.
  Handles are released after host delivery/failure, expire after 60 seconds, are
  periodically purged by the existing timer, and are cleared on bridge close.
- At most two source images are retained (16 MiB each). Source bounds are 16 MiB,
  8192 per axis and 16M pixels; larger sources fail before decoding. GPU capture itself
  is capped at 1600x1600. No shared storage between host and Blender is required.
- The host checks transfer length, ownership, offsets, strict base64 and SHA-256,
  then verifies PNG signatures, dimensions, CRC/structure and complete decoding using
  Pillow. Multi-frame images are rejected. Metadata is bounded and validated.
- Two decoder slots bound parallel image processing. Images are resized/compressed
  to at most 1600 per axis and 710,000 bytes. Native GPU/frame inspection has a five
  second post-operation/loop budget; host transfer/processing has a 25-second deadline.
  Native GPU driver calls and codec calls cannot be forcibly interrupted safely:
  these are bounded-input deadlines, not a hard real-time guarantee. A cancelled
  decoder keeps its slot until the worker finishes. An unresponsive driver remains
  a platform limitation; it is never reported as successful capture.
- No credentials or image blobs are logged. Source hashes and image dimensions are
  evidence of delivery, not a visual approval or reconstruction score.

## Modeling audit and scoped additions

| Area | Source support and limits |
| --- | --- |
| Custom vertices/faces | `create_mesh` and `set_mesh_geometry`: 4096 vertices/8192 faces, plus existing 256 KiB recipe/512 KiB request limits; topology replacement retains its existing plain-mesh guards |
| Position refinement | New `patch_vertices`: 1-256 unique index/co entries on a local Object-mode mesh up to 100k vertices; copied original datablock, UVs/weights/topology retained; no shape keys |
| Panel materials | New `assign_face_material`: existing material, 1-512 unique inspected face indices; copied datablock and untouched assignments retained |
| Subdivision/bevel | Existing typed Subsurf/Bevel/Weighted Normal modifiers; native property validation and reviewed creative modifiers |
| Extrusions | Existing audited mesh operators with native schemas, bounded iterations and copied mesh data; no arbitrary operators |
| Symmetry | Existing RNA `MIRROR` modifier creation; inspect schema, preview and verify merge/axis settings; not automatic symmetric character topology |
| Smoothing/normals | Existing native mesh smooth, normal and shading operators; source topology report distinguishes face smooth flags from actual geometry |
| Quad topology | Custom quad faces and native operations; converting triangles to quads does not prove useful animation loops |
| Mesh deformation | Explicit vertex patches and existing mesh/armature modifiers and weight tools; no freeform sculpt-brush endpoint |
| UVs | Existing paged UV edits, seam marking, unwrap, projection and packing; topology replacement preserves its no-destructive-UV guards |
| Rig preparation | Existing armatures, explicit/heat weights, IK and pose inspection; legacy binding limits remain operation-specific |

All mutations still use existing typed preview/apply, expiry, stale-source checks,
one-use confirmation and rollback. No command runs arbitrary bpy/eval/shell text.
The original source datablock is retained on refinement; a successful apply remains
in-memory evidence until a separately authorized save/copy and persistence check.

## Reference-driven visual iteration

1. Read all supplied images and write a reference analysis. Report inaccessible
   references; never invent replacements. Record approximate normalized landmarks,
   palette, scale, camera assumptions and unresolved inconsistencies.
2. Inspect the explicit scene and relevant mesh data. Define mandatory silhouette
   and proportion thresholds; assess material/light quality separately.
3. Build continuous smooth primary forms using authorized mesh operations. Primitive
   blockouts are intermediate construction, not an accepted final character.
4. Capture and inspect front/side pixels after the proportion, primary-surface,
   mechanical-panel, material and final-presentation stages. Capture the other views
   as needed for symmetry and rear construction. Keep framing constant.
5. Record the five largest visible discrepancies. Label each as camera, geometry,
   lighting, material or rendering. Fix alignment before geometry, and proportions
   before micro-detail. Preview/apply only corrections within the user's task.
6. Inspect topology and affected data, capture again and compare improvement. Repeat
   until the agreed thresholds pass or supported improvement is exhausted. Do not
   certify matching until the returned images have actually been inspected.
7. Validate deformation, UVs, textures, LODs and Unreal import as separate gates.

For the supplied Genesis Engine mannequin references, preserve a feminine mechanical
silhouette, a smooth bald/helmet head, neutral A-pose, gloss black surfaces, restrained
gold, integrated joints and clean symmetry. Do not invent internal human organs,
bones, additional ornaments or colors. The analysis in
[the mannequin acceptance brief](genesis_mannequin_visual_acceptance.md) defines this
scenario; the visual integration fixture demonstrates the tools, not character fidelity.

## Reproducible checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check server tests
$env:FORGE_VISUAL_NATIVE_DISPOSABLE='1'
& '<Blender executable>' --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/verify_blender_visual_native.py
.\.venv\Scripts\python.exe scripts/verify_blender_visual_mcp.py '<Blender executable>'
# To verify installed package bytes with an otherwise isolated fixture:
.\.venv\Scripts\python.exe scripts/verify_blender_visual_mcp.py '<Blender executable>' --addon-root '<installed add-ons directory>'
```

The GUI verifier starts its own hidden disposable process, private registrations,
preferences and temporary/recovery directory; it never attaches to an existing user
scene. It checks real stdio MCP image delivery, five views, an authorized correction,
changed pixels, render retrieval and preserved viewport/selection/camera/layout.
Artifacts and exact checks are written under ignored `Saved/BlenderVisual*` folders.
The optional `--addon-root` directory must contain `majestic_forge/__init__.py`; it
selects native add-on code while keeping fixture preferences and registrations private.
An already running Codex client still needs refreshed tool discovery before the new
tools are available there. Passing this isolated run does not establish a published
binary release, production-scene visual quality or completed game character.

## Attribution and remaining limits

The 94 upstream specialist skills remain attributed to Arjun Shukla (`@arjun988`),
with the original MIT notice in `LICENSES/blender-skills-MIT.txt`. ForgeMCP-specific
visual integration code is original project code. Native API reference:
[GPUOffScreen and framebuffer readback](https://docs.blender.org/api/current/gpu.types.html).
Host codec reference: [Pillow Image API](https://pillow.readthedocs.io/en/stable/reference/Image.html).

Still unsupported: freeform sculpt brushes/Dyntopo/production Multires, automatic
anatomical retopology, a complete baked character texture pipeline, general skeletal
FBX/Unreal acceptance and perfect four-image reconstruction. These must not be
inferred from upstream skill descriptions. Next improvements should add explicit
sculpt/remesh transactions, measured landmark overlays, evaluated topology reports,
and disposable skeletal export/import/deformation acceptance.
