---
name: tanya-photo-studio
description: Build, configure, render and validate a photographic studio around the verified Tanya Genesis point-cloud scene through ForgeMCP's typed tools.
---

# Tanya Photo Studio

Use this skill with `blender-director` for production planning and `forgemcp-blender`
for every Blender connection and operation. The ForgeMCP capability map is the live
API boundary. Never substitute another Blender MCP server or execute Blender Python.

## Source identity and preservation

- Discover sessions and inspect the exact session before work.
- The source scene is `Tanya Editing` in the explicit `Tanya_FINAL.blend` session.
- Keep that source session open and unchanged. Make an independently verified backup
  and a separate `Tanya_PhotoStudio_Working_` copy before building.
- Build only a separate `Tanya_Photo_Studio.blend` deliverable. Do not change the
  Genesis/DAZ rig, point-cloud caches, materials, animation, transforms, or source
  datablocks to make the studio work.
- Never delete cache files or guess at duplicated helpers. Inspect exact names,
  owner tags and render visibility first.

## Typed workflow

1. `forge_list_sessions` and `blender_scene_info` on the explicit session. Confirm
   file path, `Tanya Editing`, Blender version, Object Mode and the expected Tanya
   source, playback mesh, Genesis rig and DAZ controls.
2. Call `blender_preview_photo_studio` with `action=build`; review the reported
   bounds, collection plan, camera list, lighting, source counts and backup state.
3. Apply only the reviewed preview using its matching `preview_id` and
   `confirmation`. Reinspect the collection, lights, cameras, aim targets and render
   density modifier through typed inspection tools.
4. Configure only supported camera names, point-density choices, original/cached
   source, frame 2–76, resolution presets, Eevee/Cycles, Cycles samples, light
   intensity, background color and the disposable `ik_hand_lift` test. That test
   must remain unsaved and must not contaminate the final deliverable.
5. Render through the typed Creative preview/apply operation. Poll status, retrieve
   owned frames with `blender_get_render_image`, and inspect actual pixels. Status
   and file headers do not establish visual acceptance.
6. Save the separate deliverable with `save_copy` to a non-existing path. If an
   earlier deliverable from the same task must be replaced, verify and preserve it
   as a collision-safe backup first. Reopen the new file in an isolated session and
   verify studio controls, point density, animation state and visibility.

## Acceptance images

- Exact one-million point full-body preview.
- Full-density 2,938,770 point full-body still.
- Full-density facial close-up.
- A custom DAZ IK hand lift on an unsaved disposable copy.
- Three full-density walk-cycle samples from frames 2, 39 and 76.
- One small Cycles CPU/GPU compatibility render, with the live device and result
  recorded. A CPU compatibility pass does not imply interactive GPU performance.

Keep the point source visible and its complementary cache hidden during each render
to avoid doubled characters. Restore a clean original-source state before saving the
studio deliverable. Report build, save, reopen, render-process, pixel review, and
performance results separately; list unsupported or unverified behavior plainly.
