# Blender visual feedback and advanced modeling source upgrade

Date: October 29, 2026
Status: Implemented in the working tree; automated and disposable native acceptance passed. Existing production-client activation and release packaging are separate gates.

## Implemented features

- `blender_capture_viewport`: actual GPUOffScreen framebuffer pixels, returned through
  FastMCP Image as real MCP image content. Current view plus front/rear/left/right
  orthographic and three-quarter perspective capture; explicit common framing,
  dimensions, matrices, orientation and capture-method metadata; PNG/JPEG delivery.
- `blender_get_render_image`: successful completed frames from a job owned by the
  selected adapter lifetime. No path argument or shared host/Blender storage needed.
  Existing render-job status behavior and response shape are preserved.
- `blender_inspect_mesh_topology`: source face valence, component connectivity,
  boundary/wire/non-manifold edge counts, degeneracy, material counts and quantized
  symmetry/coincidence candidates. It does not certify anatomical animation topology.
- Larger custom creation/topology replacement: up to 4096 vertices/8192 faces within
  the existing serialized recipe/request limits. Scoped `patch_vertices` updates
  up to 256 indices on existing local meshes up to 100k vertices. New
  `assign_face_material` updates up to 512 inspected face indices.
- Visual iteration instructions: inspect actual reference and result images, list
  the five largest discrepancies, classify their causes, prioritize proportion and
  silhouette corrections, preview/apply authorized geometry and capture again.

## Architecture and safety

All tools use the original ConnectionManager session resolution, authenticated
loopback bridge, fixed allowlist and Blender main-thread dispatch. No arbitrary
Python, eval, shell or alternate MCP implementation was introduced. Image capture
requires no unrelated mutation confirmation. Geometry changes retain preview/apply,
stale-source checks, one-use confirmation, copied original datablocks and rollback.

Image handles are private to one adapter, expire after 60 seconds, are periodically
purged and are released after delivery/failure. Native chunks are capped at 192 KiB,
inside the existing one-megabyte transport response limit. At most two 16 MiB source
images are retained. The host checks strict base64, offsets, session identity,
length, SHA-256, PNG signature/structure/dimensions and full Pillow decoding, then
downsizes/compresses to at most 710,000 output bytes and 1600 per axis. Source image
metadata is stripped. Render paths are constructed from owned job records; symlinks,
reparse points, hardlinks and changed file identities are rejected.

Viewport GPU resources and temporary overlay/gizmo state are restored in `finally`.
Camera, selection, layout and active file are not assigned. Rendered viewport shading
is rejected in favor of render jobs. Native GPU/codec calls cannot be forcibly
interrupted safely, so documented deadlines are bounded-input budgets rather than a
hard real-time preemption guarantee.

## Files changed for this assignment

Host: `server/main.py`, `server/core/connections.py`, `server/core/recipes.py`,
new `server/core/blender_images.py`, `pyproject.toml`, `requirements-lock.txt`.
`server/core/blender_creative.py` was inspected and its existing outer contracts retained.

Adapter: `blender-addon/majestic_forge/__init__.py`, `creative.py`, `automation.py`,
new `visual.py` and `topology.py`.

Tests: new `tests/test_blender_images.py`, `tests/test_blender_render_ownership.py`;
updated `tests/test_mcp_stdio.py` discovery expectations and `tests/test_recipes.py`
intentional geometry-limit expectation. Existing Unreal screenshot tests were retained.

Native acceptance: `scripts/blender_visual_fixture.py`,
`scripts/verify_blender_visual_mcp.py`, `scripts/verify_blender_visual_native.py`.

Documentation: README, `docs/blender_visual_feedback.md`,
`docs/genesis_mannequin_visual_acceptance.md`, this report, and the ForgeMCP Blender
skill/capability map, reference-match/analysis/checklist, MCP tool/integration references
and QA skill. The original 94 skill manifests, author credits and MIT license remain.

Pre-existing Blueprint/Unreal source, tests and encyclopedia changes remain in place.
No changes from this assignment were committed, pushed or released.

## Automated evidence

Baseline before implementation: **571 passed** in 19.22 seconds.
Final full Python suite: **623 passed in 17.47 seconds**.
Ruff: **passed** for server/tests and all modified adapter/acceptance-script files.
Python compilation: **passed** for host and Blender add-on source.

Coverage includes real MCP image objects and decoding, PNG/JPEG conversion, multichunk
transfer/session pinning, malformed/oversized images, invalid dimensions, integrity,
cross-session/expired handles, missing/disconnected/ambiguous/authentication errors,
native GPU failure cleanup, completed/incomplete/failed/cancelled/expired renders,
path traversal/unrelated-folder/link rejection, metadata removal and dense mesh
contracts. The three existing Unreal screenshot regression tests still pass.

## Native evidence on Blender 5.2.3 LTS

Headless disposable run: **36 checks passed**, including actual authentication denial,
headless capture error, path-field rejection, registration cleanup, native 1024-vertex
connected closed quad-dominant geometry, source topology/symmetry, vertex/face-material
read-back, preserved UVs/modifiers/untargeted faces, stale/consumed preview rejection,
rollback after a failed batch, native Mirror modifier, five canonical projections,
registered bevel/extrusion/smoothing/normal/symmetry operator schemas and inconsistent
face-winding detection. Receipt: `Saved/BlenderVisualNative-px01d2pr/acceptance.json`.

Separate disposable GUI process and real stdio MCP client: **8 acceptance groups passed**.
Session `blender-31592`, distinct from the user's open session. It authenticated and
inspected its fixture, discovered all new tools, returned five GPU views as decoded
MCP ImageContent, returned current-view JPEG, applied one reviewed vertex correction,
returned changed pixels and reduced source symmetry discrepancies, returned an actual
completed background render, and preserved camera/selection/view/layout/file/frame
state. Image handles were empty at the final state check.
Receipt: `Saved/BlenderVisualAcceptance-jpj4hlpa/acceptance.json`.

The actual received before/after images were inspected: the curved blue-gray fixture
initially has a narrow left upper shoulder; the corrected image has a symmetric
upper silhouette. The received render shows that same smooth probe under an area
light against a dark background. These images prove visual delivery and a correction
loop; the fixture is not a completed humanoid or a reference-fidelity demonstration.

The GUI fixture records its baseline after Blender's first layout redraw, avoiding
comparison against transient startup matrices. An early harness expected a nested
render receipt; it was corrected to the existing direct running-job receipt without
changing that API. Initial fixture runs used Blender's default temporary quit-recovery
file; the final harness isolates preferences, registrations and temporary/recovery
storage. No open user project was saved or overwritten for acceptance.

## Reference scenario and remaining acceptance

All four supplied PNGs were accessible, fully decoded and hashed. Two measure
866x1816 and two 866x1817. Receipts are in
`Saved/BlenderVisualReferenceAvailability.json`. Their front/rear/profile design and
proposed visual gates are documented in the mannequin acceptance brief. No replacement
reference was invented, and this upgrade does not claim the current character matches
them.

The already running owning Codex host and installed production Blender add-on have
not been restarted or replaced to validate these changes. This chat's existing tool
catalog can remain stale until the updated host/add-on are deliberately loaded and
tool discovery refreshed. The new tools were verified through the separate source
host and disposable native session described above.

Native GUI/GPU acceptance was performed on Windows with Blender 5.2.3 LTS. Older
supported Blender versions, other GPU backends/platforms and interactive production
projects remain unverified. No Unreal C++ target was rebuilt: this assignment changes
Python/Blender code, while pre-existing user Unreal changes remain outside its scope.

Still unsupported: freeform sculpt brushes/Dyntopo/production Multires, automatic
anatomical retopology, self-intersection certification, a complete baked texture/LOD
pipeline, general skeletal FBX delivery and Unreal deformation/runtime acceptance.
Smooth shading, subdivision, quad conversion and upstream skill descriptions do not
establish those capabilities. No perfect four-view reconstruction is promised.

Recommended next work: activate the tested source upgrade in the intended client,
run the mannequin's measured silhouette stages using actual images, then add bounded
sculpt/remesh transactions, evaluated topology evidence, landmark overlays and a
disposable skeletal export/import/deformation acceptance suite.

## Credit

The upstream Blender Skills pack remains credited to Arjun Shukla (`@arjun988`),
https://github.com/arjun988/blender-skills, with its pinned source and original MIT
notice retained in `LICENSES/blender-skills-notice.md` and
`LICENSES/blender-skills-MIT.txt`. This visual integration code is original ForgeMCP work.
