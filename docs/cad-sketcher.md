# Native CAD Sketcher integration

The optional Blender adapter supports the **installed CAD Sketcher 0.32.1 native Curves API**, verified on Blender 5.2.4 LTS. It does not bundle or copy CAD Sketcher or its solver. CAD Sketcher must already be enabled in the selected Blender process, including its `slvs` dependency. No preferences are changed by the tools.

## Why operator discovery was insufficient

The existing operator catalog deliberately marks `view3d.slvs_add_sketch` as `discovery_only`. Its interactive state/pointer parameters are not a stable unattended construction interface. Before this change the bridge had no CAD Sketcher mutation capability. Furthermore, the installed version's solver reads native `Curves` geometry with UUID fields and per-data-block constraints; the old `SlvsPoint2D` collection methods are not the current solver input. A previous temporary enable attempt lacked the add-on preference entry expected by its logger. The scratch fixtures create that entry only in the disposable process, then enable the already-installed extension. They never save user preferences.

## Tools

| MCP tool | Native bridge command | Purpose |
| --- | --- | --- |
| `blender_inspect_cad_sketch` | `cad_sketch_info` | Geometry coordinates/UUID relationships, constraints and values, solver state and remaining DOF |
| `blender_preview_cad_sketch` | `cad_sketch_preview` | Preview `create`, `set_dimension`, or `solve` |
| `blender_preview_cad_loft` | `cad_loft_preview` | Preview an editable mesh derived from solved sections |
| `blender_apply_cad_sketch` | `cad_sketch_apply` | Consume one reviewed sketch or loft preview |

All calls use an explicit `session_id`. Apply requires `confirmation == preview_id`. Plans expire after 300 seconds, are one-use, and reject changes to their owning scene/sketch geometry/constraints/plane state. The existing authenticated loopback transport and main-thread bridge tick dispatch the operations. These tools do not expose arbitrary Python, arbitrary operators, deletion, file loading, or saving.

## Supported request scope

`CADSketchRequest` is the source schema. Supported planes are XY, XZ and YZ with an explicit world origin. Supported native geometry is named points, endpoint-sharing lines and circles. Constraint signatures are deliberately narrow: horizontal/vertical on one line or two points, coincident/distance between two points, and diameter on a circle. Distance supports unaligned, horizontal and vertical measurements. Unknown fields, invalid signatures, nonfinite values, missing references and excessive counts are rejected on both sides of the transport. The generated `cad_schema.py` must match the Pydantic contracts; a test enforces this.

Limits: 128 points, 128 lines, 32 circles and 256 constraints per creation request; 64 sketches per scene; 512 native curves per inspected sketch; 16 pending previews. Coordinates are bounded to +/-10,000 metres. The adapter pins the installed version to 0.32.1 and reports other versions as unsupported.

The `create` request adds all specified geometry and constraints, then invokes the installed solver. Successful readback reports `OKAY` and the observed remaining DOF; creation need not be fully constrained unless the caller requires it. A failed create removes only objects/data/empty collections created by that request. A failed dimension update restores its previous value and solves again. No automatic overwrite of existing named sketches or derived meshes is supported.

## Mesh derivation

`CADLoftRequest` supports 2–32 equally sampled sections. A section is a ring of named native points, a sampled native circle, or an ellipse derived from solved plan/side profile points. Profile ellipses require aligned Y stations, a positive X half-width, and side-profile bottom/top Z values. Sampling is 8–64 points. Source sketches must solve with zero DOF. The `mirror_x` flag derives the opposite side from the **same** solved source geometry reflected about X=0.

Derived objects are independent Blender meshes with a stored `forge_cad_loft` recipe. A bridge solve or dimension change regenerates their vertices from the solved sections. A digest protects manually edited mesh coordinates, topology and transforms: such edits block regeneration rather than being overwritten. This is explicit regeneration through ForgeMCP, **not a general live Geometry Nodes/CAD feature graph**. Native CAD Sketcher GUI edits require a subsequent bridge `solve` to refresh these meshes. Plane transforms remain normal Blender objects. Rebuilding the design through its construction script provides the shared construction parameters across layout sketches; the tools do not establish arbitrary cross-sketch equations.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cad_sketcher_contract.py tests/test_connections.py tests/test_blender_package_manifest.py -q
.\.venv\Scripts\python.exe scripts\verify_cad_sketcher_mcp.py 'E:\SteamLibrary\steamapps\common\Blender\blender.exe'
```

The second command launches a disposable Blender, enables the installed CAD Sketcher only in that process, starts the source ForgeMCP adapter, and uses an actual stdio MCP client/server plus authenticated bridge. It tests a 4 x 2 m rectangle at zero DOF, updates width to 6 m, reads solved geometry, verifies derived mesh regeneration, rejects a stale preview, and verifies contradictory-sketch rollback. Evidence and scratch blend files are retained under `Saved/cad-mcp-*`. It never loads the user's active scene.

The installer ZIP includes all four new adapter modules. Existing running Blender and MCP processes need a deliberate reload/restart before advertising new tools. Development acceptance can use the source-based isolated host without replacing the current GUI session.
