# ForgeMCP Geometry Nodes contract

ForgeMCP exposes a small, version-checked Geometry Nodes surface through its native
Blender adapter. The server accepts strict Pydantic operation models; the adapter
checks Blender RNA and performs preview work on a temporary node-group copy. It does
not expose `bpy`, Python evaluation, arbitrary operators, or unrestricted node types.

## Read operations

- `blender_list_geometry_node_groups` lists up to 128 groups per page (2,048 total).
- `blender_inspect_geometry_node_group` reads up to 128 nodes, 256 links and 64
  interface sockets, and pages through modifiers using the group across Blender objects.
- `blender_inspect_character` pages shape keys, drivers, all available Actions and NLA
  tracks, reports active Actions and visibility, and optionally reports evaluated mesh
  counts for a bounded topology-preserving modifier stack.

Every listing returns its total and next offset. An over-limit source fails explicitly
instead of silently returning a partial inventory.

## Previewed operations

`blender_preview_geometry_nodes` accepts 1 to 128 operations for one exact group name:

- Create one new group as the first operation.
- Add allowlisted nodes, set bounded editable node properties and socket defaults.
- Add or edit allowlisted group-interface sockets.
- Connect or disconnect exact node and socket identifiers.
- Assign an existing material to `GeometryNodeSetMaterial`.
- Add a Geometry Nodes modifier, set its input, enable/disable viewport/render, and
  move it in the modifier stack.
- Remove only a modifier marked as ForgeMCP-owned; remove only a ForgeMCP-owned group
  with zero users.

Node IDs are a fixed allowlist shared by the MCP schema and Blender adapter. The
adapter's temporary validation creates each node using the installed Blender version,
so a node unavailable in that runtime is rejected before apply. Socket identifiers
must be read from inspection and types are checked against native sockets. Individual
recipes are bounded to 128 nodes, 256 links, 64 interface sockets, 256 Geometry Nodes
modifiers per object, and the bridge request-size limit.

Apply requires the exact, single-use preview ID. It revalidates the target group,
objects, scene and active file, executes only the previewed operations, and reverses
successful operations if a later step fails. It does not save the `.blend`. Removing
an owned group with active modifiers is a separate step: remove its owned modifiers
first, inspect the group again, then preview removal when it has no users.

## Limits

The first release deliberately excludes node-group nesting, simulation zones, arbitrary
node classes, dynamic node socket collection editing, object creation/deletion, file
paths, external assets, modifier creation outside Geometry Nodes, and automatic group
cleanup. The `GeometryNodeDeleteGeometry` node affects geometry inside its node graph;
it does not delete Blender objects. Blender 5.2 runtime preview/apply acceptance is
required after reloading this adapter; an offline contract or source package does not
prove the running add-on has these capabilities.

## Character inspection limits

Evaluated mesh counts are skipped when the source exceeds 100,000 vertices, when the
modifier stack exceeds 32 entries, or when a non-topology-preserving/simulation
modifier is present. This is intentional for interactive responsiveness; source counts
and an explicit `not_run` reason are still returned. It does not evaluate an entire
scene or change the timeline frame.
