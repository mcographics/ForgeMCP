# ForgeMCP Blender mesh repair

## Current workflow

The add-on exposes analyze-only tools `blender_analyze_mesh` and
`blender_mesh_analysis_status`, and repair tools `blender_mesh_auto_repair` and
`blender_mesh_auto_repair_status`. Use `blender_cancel_mesh_analysis` or
`blender_cancel_mesh_auto_repair` with the inspected job ID repeated as confirmation
to cancel. The collapsed **Mesh Repair** panel provides Analyze Mesh, Analyze and Auto
Repair, Detailed Report, Highlight Problems, progress, and cancellation.

The source object is never changed. A successful job creates an independent object
named `<source>_REPAIRED` in the source object's collections, using an independent
mesh datablock. Existing candidates are never overwritten. A candidate that fails the
supported post-repair regression check is removed; the original remains available.
The operation does not save the `.blend` file.

## What it currently repairs

The supported automatic cleanup is intentionally small:

- Remove zero-area and under-scale faces using a scale-relative area threshold.
- Remove orphaned edges that were created only by removal of those degenerate faces.
- Remove vertices that have no remaining edges.
- Recalculate face winding on an independent copy when one static, closed manifold
  component has inconsistent shared-edge winding, and all bounded duplicate checks
  complete without candidates.

It runs only when the source is a static mesh with no modifiers, vertex groups, shape
keys, or animation data. For meshes with those dependencies, Forge still creates an
independent candidate and reports the source findings, but skips topology cleanup.
This protects existing deformation and modifier data until transfer and animation
validation have been implemented.

Winding repair requires one closed component, no non-manifold vertex fans or edges,
no boundary or loose geometry, no degenerate faces or zero-length edges, complete
bounded duplicate face/edge/near-vertex scans with no candidates, and a nonsingular
object transform with no custom split normals. A BMesh vertex-fan check also runs.
BMesh reorientation is then verified by rerunning topology analysis;
the candidate is discarded if it is not one consistent outward shell. An otherwise
consistently inward shell remains a review finding because it may be intentional.
Boundary loops, wire edges, nearby/coincident points, and disconnected components
remain findings. No vertices are welded; no holes are filled; no remesh is run.
Boundary edges are grouped into closed loops, chains, and branch vertices. A closed
loop describes edge connectivity only; it does not establish that a surface is missing.
The existing quantized coincident-coordinate candidate scan runs only up to 100,000
vertices; it is a fixed-quantization review aid, not a scale-relative weld decision.
Zero-length edges use a scale-relative length threshold, and non-finite coordinates
are reported as critical findings and block topology edits.

## Validation and outcomes

The report contains a UTC timestamp, source and dependency metadata, before/after
statistics, classified findings, attempted operations, resource estimates, and
explicitly unresolved checks. A topology regression rejects and removes the candidate.
A non-regressing candidate is reported as **REVIEW REQUIRED** because the system does
not verify self-intersections, geometric overlap or internal-surface intent, hole
reconstruction, surface distance, silhouette, animation deformation, or visual quality.
The analyze-only report identifies unsupported work as `NOT_RUN`; it does not create a
candidate or alter source geometry.

The topology engine covers bounded source connectivity, boundary/wire/non-manifold
counts, scale-relative zero-length edges, finite-coordinate and face-normal validity,
winding conflicts, degenerate polygons, bounded boundary-loop summaries, components,
exact duplicate face vertex sets, duplicate edge endpoint pairs, tessellated sliver
triangles, non-planar polygon candidates, Euler characteristic, local surface area, and
closed-shell orientation candidates. Signed and absolute volume totals are reported only
for closed, orientable components whose volume is numerically meaningful. Signed volume
classifies orientation only for closed, orientable components and accounts for a
negative object-transform determinant. Open, non-manifold, winding-conflicted,
near-zero-volume, non-finite, or singular-transform components remain ambiguous. An
outward/inward result is not proof against self-intersections or nested/internal shell
intent. These unsupported checks therefore remain explicit review gates even when a
single-shell winding correction succeeds.

Exact duplicate-face scans are limited to 250,000 faces, 1,000,000 scanned face corners,
and 1,024 corners per face. Duplicate-edge scanning is limited to 100,000 edges.
Scale-relative near-vertex candidate scanning is limited to 100,000 vertices and
2,000,000 neighbor comparisons; a dense neighborhood reports a truncated status.
Candidate pairs are review findings and are never welded automatically.

## Resource and cancellation behavior

Repair uses the add-on's geometry limits (up to 5,000,000 source vertices, edges,
faces, and derived triangles, plus 15,000,000 face corners) and estimates diagnostic,
mesh-copy, and BMesh working memory against the configured 256–4,096 MiB budget.
The default budget is 1,024 MiB. A budget overrun fails before creating a candidate.
The estimate is a preflight, not a measurement of actual Blender process peak memory.

Blender RNA capture, mesh copying, and BMesh edits run on Blender's main thread. The
worker-thread topology analysis checks cancellation periodically; a request cannot
interrupt an in-flight Blender native capture, copy, or BMesh call. Cancellation is
honored between those stages, and any unfinished candidate is removed. These native
calls can temporarily block Blender's UI and bridge timer on large meshes.

## Not implemented or not verified

- BVH-based self-intersection, coincident-surface, overlap, and internal-face analysis
  are `NOT_RUN`.
- T-junctions, unwelded seams, and a general non-manifold-vertex diagnostic are not
  implemented. A BMesh vertex-fan check runs only as a gate before closed-shell winding
  repair.
- Duplicate and near-duplicate vertices are reported as bounded candidates; welding is
  not implemented. Duplicate faces and edges are findings only.
- Hole reconstruction, non-manifold correction, internal-face removal, overlap repair,
  and localized self-intersection repair are not implemented.
- Surface deviation, silhouette comparison, UV/material semantic comparison beyond the
  fixture checks, and animation-frame deformation validation are `NOT_RUN`.
- Large-mesh stress coverage and interactive sidebar/MCP-client acceptance remain
  pending. The running owner Blender session is in Mesh Edit Mode; deployment or restart
  would risk its current scene state.

## Verification boundary

`scripts/verify_blender_mesh_repair.py` runs in a separate background Blender process
and covers source preservation, static cleanup, UV retention, weighted/armature cleanup
skip, outward and inward closed shells, negative object scale, conflicting winding,
duplicate faces, sliver triangles, valid open boundaries, dependency reporting,
analyze-only no-copy behavior, cancellation, resource preflight, and sidebar class
registration. Python contract tests cover report fields and MCP tool discovery. This
does not alter the owner's open scene. Large 20k/250k/1M/2M-triangle stress runs,
BVH-based self-intersection validation, deformation-frame testing, visual comparison,
and discovery in a running MCP client remain separate acceptance work.

## Validation record — 2026-10-31

- `.venv\Scripts\python.exe -m compileall -q blender-addon/majestic_forge server/main.py server/core/connections.py tests/test_mesh_repair_contract.py scripts/verify_blender_mesh_repair.py` — PASS.
- `.venv\Scripts\python.exe -m pytest -q` — 640 passed, 13 errors. The errors are all from `tests/test_blender_render_ownership.py`, where the ordinary Python test interpreter cannot import Blender's `mathutils` package through the existing Auto-Rig Pro reference adapter.
- `.venv\Scripts\ruff.exe check` across changed add-on, server, test, and Blender verification Python files — PASS.
- Blender 5.2.3 LTS background fixture run with `--factory-startup --disable-autoexec --python-exit-code 1 --python scripts/verify_blender_mesh_repair.py` — PASS. Includes the closed-shell winding repair, outward validation, source preservation, and review-only consistently inward shell cases.
- Read-only background analysis of `G:\Project - Genesis Engine\character\Blender\ORIGINAL\Hand.blend` — completed on `tripo_node_537a1b73-8728-490d-83a6-ae555338d567` (956,257 vertices, 2,868,767 edges, 1,912,511 faces). It found 6 boundary edges, 10 non-manifold edges (4 overconnected), 15 inconsistent-winding edges, 3 sliver-triangle candidates, and one orientation-ambiguous connected component. No degenerate faces, invalid normals, duplicate edges, or non-finite coordinates were found. Duplicate-vertex scan was skipped by the 100,000-vertex safety cap; duplicate-face and duplicate-edge scans were partial. The mesh fails the safe winding-repair gate because it is open/non-manifold and those duplicate scans are incomplete. Source counts were unchanged and no candidate was created.
- The earlier interactive session was inspected in Edit Mesh mode and left untouched during analysis. Installation was done only after Blender processes had disconnected.
- Built `Artifacts/ForgeMCP-Blender-Addon-0.2.49-alpha.1.zip` from the current source (21 entries; SHA-256 `C0016785A325C0604534451A6B04AD60C1B849C0A712ED8FFED7071562809F56`). The previous same-version ZIP was preserved under `Artifacts/Backups/` by the package script.
- Installed the package at `C:\Users\Kenne\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\majestic_forge`. All 21 installed files match the repository/package bytes. Preserved the prior 40-file installation at `scripts/addon-backups/majestic_forge-preupdate-20261101T014029226Z` and moved the original install to `scripts/addon-backups/majestic_forge-original-20261101T014029226Z`.
- Relaunched Blender 5.2.3 LTS with `Hand_Rig_ANIMATED_60FPS.blend`; the bridge reconnected as session `blender-24376`, reporting add-on version `0.2.49-alpha.1`. A separate background import resolved `majestic_forge.__file__` to the installed path. The registered command catalog exposes the mesh-repair report and highlight operators. The sidebar was not visually inspected because the Windows Computer Use native pipe was unavailable.
- The running MCP host remains version 0.3.15 and its tool registry does not expose the new analyze-only MCP tools. Source contract tests pass, but host-side tool deployment/registration is still pending. The opened hand scene is in Object Mode and was not saved or modified by this installation check.
