# ForgeMCP production activation and Genesis mannequin visual modeling test

Date: 2026-10-29. Status: installed native add-on and reconnected source-host MCP client verified; isolated mannequin experiment saved and independently reopened. This chat's original loaded tool catalog and the user's separate unsaved Blender window were not refreshed.

## Scope and preservation

The user explicitly requested a goal from the attached production-activation/modeling assignment and supplied FRONT.png, REAR.png, LEFT.png and RIGHT.png. A goal was created covering its safe phases. No release, commit or push was authorized. The original mixed working tree, Blueprint runner additions and Unreal files were preserved. No Unreal editor build or asset operation was performed.

Initial discovery found no running Blender process. During activation a user Blender window appeared as `blender-31196`, unsaved and advertising the older capability set. It was left untouched: no restart, reload, save, discard, modeling or test operation was directed to it. A separate process `blender-5944` used an explicitly new empty `Genesis_Female_Mannequin_Visual_Test` scene with metric units. Only this test scene was modeled.

The previous installed add-on and `userpref.blend` were backed up under `Saved/GenesisVisualTest-20261029/installation-backup`. The user preference file's hash was checked unchanged at updated-session startup. All twelve installed Python modules matched repository source bytes. Adapter version remains `0.2.36-alpha.1`, protocol 1; file hashes and live capability advertisements, rather than unchanged version labels alone, establish activation.

## Installer correction and verification

Activation inspection found `scripts/package_blender_addon.py` omitted `visual.py` and `topology.py`. Both were added to the explicit module manifest. `tests/test_blender_package_manifest.py` now checks that every source module is included and parses successfully. The previous ZIP was preserved by the packager. The local rebuilt installer SHA-256 is `0314f56fabf5f901faef63d0af81337c1b676ac95e1cffc23f950f55bb56ce65`; this is a local activation artifact, not a published release.

The existing clean-profile ZIP installer test passed, including enable/disable, cached-module update, export, UV and material tests. Receipt: `Saved/BlenderPackageAcceptance-673ef3a1ef2249f38e1ed867a58948cf/acceptance.json`.

The first production install probe used an incorrect assumption that the lazily imported topology module was a package attribute. That probe failed after installation. Direct module import and the subsequent installed-session source-byte comparison verified the actual files; the error was in the probe, not a reported successful installation receipt. No user scene or preferences were saved by that probe.

The GUI verifier gained an optional `--addon-root` so acceptance can load installed native code while retaining private fixture preferences/registrations. The installed add-on passed all eight real GUI/stdio MCP acceptance groups in `blender-18072`. Receipt: `Saved/BlenderVisualAcceptance-wix_v8kp/acceptance.json`. The fixture authenticated, inspected its connected probe, delivered five canonical images and current-view JPEG, applied a reviewed correction with changed pixels, delivered a completed render and verified unchanged camera, selection, file, frame, viewport matrices/settings, layout and empty image cache. This fixture was separate from both the user window and mannequin scene.

## Actual mannequin experiment

All four named references were accessible, fully decoded and hashed in `Saved/GenesisVisualTest-20261029/references.json`. Their front/rear/profile silhouettes were visually inspected and a written proportion/uncertainty brief was created before scene construction. No exact orthographic calibration or perfect reconstruction was claimed.

Actual images were delivered as MCP ImageContent by a new official SDK client connected to the existing `server.bootstrap` host. PNGs were fully decoded, retained and inspected. This used the original authenticated ForgeMCP bridge and typed preview/apply architecture, not an alternate MCP implementation or arbitrary bpy endpoint. The original owning chat catalog remains a separate, stale discovery surface.

A readiness probe verified image delivery and topology before character construction, and an actual completed readiness render was retrieved and inspected. A request for an unavailable session returned `session_not_found` with a meaningful connection message.

The body began as one connected quad-oriented surface with branches for limbs, neck and head, using explicit custom geometry and a subdivision modifier. All modeling changes used ForgeMCP previews/applies and native readback. Three meaningful geometry refinement passes were completed, each followed by five captured views and actual visual inspection:

1. Narrowed/deepened the helmet, strengthened chest projection, adjusted rear volume, lengthened hands/toes and corrected presentation isolation/shading.
2. Replaced mitten ends with connected palm/finger/thumb geometry, redistributed pelvis volume, rounded the crotch seam and refined chest contours.
3. Blunted finger tips, rounded thumbs and added three controlled quad rings for lower chest curvature.

The five leading discrepancies and causes for each stage are recorded in `comparison.md`. Canonical captures use common center `[0,0,0.9]`, vertical span `2.06` and 640x960 output. The first shaded studio render exposed excessive chrome-like reflections and a backdrop band; material, backdrop and camera corrections were previewed/applied and a second actual render was retrieved and inspected. The band was substantially removed, while broad reflective highlights remain a presentation limitation. No geometric correction was inferred from a shading change.

Basic graphite/gold materials were assigned after primary-form review. Gold was restricted to 108 inspected existing face indices around helmet tracks, wrists and ankles. No ornate armor, internal anatomy, organs, bones or decorative colors were invented.

## Topology and persistence

Final source topology, verified again after reopening:

| Measure | Actual result |
| --- | --- |
| Vertices / edges / faces | 2,176 / 4,420 / 2,246 |
| Quads / triangles | 2,102 / 144; 93.59% quad faces |
| Source triangulated faces | 4,348 |
| Connected components | 1 |
| Boundary / wire / non-manifold / overconnected edges | 0 / 0 / 0 / 0 |
| Inconsistent winding / degenerate faces | 0 / 0 |
| Coincident / unmatched bilateral candidates | 0 / 0 at reported quantization |
| Evaluated subdivision | 35,362 vertices, 35,360 faces, 70,720 triangles |

These are structural checks, not certification of anatomical edge flow, self-intersection freedom, deformation or animation readiness. Shoulder/crotch poles and hand web transitions still need production review. No rig, UV/bake/LOD delivery or Unreal import/runtime acceptance was attempted.

The supported save-copy operation created the previously absent file:

`H:/Google Drive/FEMALE Concert Character -- WIP/Genesis_Female_Mannequin_Visual_Test_20261029_v001.blend`

Native save receipt: 1,281,198 bytes; SHA-256 `6b78b8b862290585be23d2675a113e2bf4f4e1a7d27217c96b66a45ef039b876`; active file unchanged. Independent background Blender reopening verified exact geometry against the paged native readback, both material slots, all 108 gold face assignments, metric units, active scene and actual evaluated subdivision counts. The reopened file was not saved or modified. Receipt: `Saved/GenesisVisualTest-20261029/saved-reopened.json`.

## Test results and remaining gates

- Initial full suite rerun: 623 passed in 27.02s.
- Final full suite including the installer-manifest regression: **624 passed in 55.66s**, including the three existing Unreal screenshot regression tests.
- Ruff across host/tests/add-on and changed verification/packaging scripts: passed.
- Python compileall for host/add-on/changed verification scripts: passed.
- Clean-profile installer acceptance: passed.
- Installed-native GUI + real stdio MCP acceptance: all 8 groups passed.
- Mannequin screenshots, three geometry correction passes, render retrieval, native topology and saved/reopened artifact: verified with separate receipts.

The initial smooth mannequin and repeatable image-guided correction process were demonstrated. The reference's manufactured helmet, integrated joints, armor paneling and finishing are not reconstructed. The proposed 3% landmark/5% silhouette tolerances were not measured or certified. This is not a photorealistic, rigged, game-ready character.

Next priorities: deliberately refresh the original owning client catalog and unsaved-window adapter only after preserving that user's state; measure aligned silhouette landmarks; refine shoulder/hip/hand deformation loops; construct referenced external panels/joints; then conduct UV/bake, rig/pose and Unreal acceptance as separate stages.

An upgrade-only proposed patch is prepared under `Saved/GenesisVisualTest-20261029/proposed-upgrade.patch`, with its path list, SHA-256 and approval gate in `proposed-commit.json`. It is derived against the preserved pre-upgrade baseline, excluding pre-existing Blueprint/Unreal work even in shared Python files. The real Git index is unchanged. No commit, push or release has been performed; approval is required before creating a commit.

The 94 upstream specialist skills remain credited to Arjun Shukla (`@arjun988`, https://github.com/arjun988/blender-skills). Their MIT notice and original attribution files remain intact.
