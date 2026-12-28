# Reference Image Match Workflow

**Mandatory when the user attaches a photo, concept art, or render and asks to match, recreate, or build "like this."**

Goal: produce a Blender result that is **visually similar** to the reference — silhouette, proportions, materials, lighting, camera, and mood. "Exact" pixel match is not realistic; **iterative visual convergence** is.

## Golden Rules

1. **Analyze the reference BEFORE any Blender operations** — output a Reference Analysis (see template below).
2. **Do not claim visual comparison without an image** — compare after each major phase only when a render or screenshot is actually available for review.
3. **Execute supported changes through ForgeMCP** — use its typed preview/apply tools and report unsupported operations.
4. **Upgrade in place** when a `.blend` already exists — do not rebuild from scratch unless asked.
5. **Separate emissive lights from hull materials** — never keyframe shared structural materials (causes blown-out white hull).
6. **Match camera early** — wrong framing makes every other pass look wrong.
7. **Depth before micro-detail** — panel breaks, recesses, ribs, and silhouette tiers before tiny greebles.

## Workflow Overview

```
REFERENCE ANALYSIS (written brief)
        ↓
CAMERA + FRAMING MATCH
        ↓
SILHOUETTE + PROPORTION BLOCKOUT
        ↓
PRIMARY SHAPES + SECONDARY PANEL BREAKS
        ↓
TERTIARY GREEBLES + FEATURES
        ↓
MATERIALS + COLOR PALETTE
        ↓
LIGHTING + ENVIRONMENT
        ↓
RENDER SETTINGS + COLOR GRADING
        ↓
VISUAL REVIEW WHEN AN IMAGE IS AVAILABLE → FIX GAP LIST → REPEAT (max 3 passes)
        ↓
VALIDATION (visual-match-checklist.md)
```

## Phase 0 — Reference Analysis (Required)

Before MCP execution, document:

| Category | Extract from image |
|----------|-------------------|
| **Subject** | Asset type, hero vs background, forward axis |
| **Silhouette** | Overall shape language (blocky, curved, tapered), major masses |
| **Proportions** | Length/width/height ratios, nose/tail/engine balance |
| **Camera** | Angle (3/4, side, low, high), lens feel (wide/normal/tele), subject fill % |
| **Lighting** | Key direction, fill level, rim/back light, ambient color |
| **Materials** | Metal vs paint vs glass; roughness (matte/satin/gloss); weathering level |
| **Color palette** | 5–8 hex values: hull light, hull dark, recess, trim, emissive, sky/ambient |
| **Unique features** | Decals, windows, antennas, planet/env, volumetrics |
| **Mood** | Industrial, horror, cinematic, retro, clean sci-fi |

Output format: use `reference-analysis-template.md`.

## Phase 1 — Camera Match

Match the reference framing before detailing geometry.

```
CAM_[Asset]_Hero  +  EMPTY_CamTarget_[Subject]
```

| Reference signal | Camera setup |
|------------------|--------------|
| Full vehicle in frame | Wide lens (24–32mm), TRACK_TO ship center/midship |
| Nose/bridge close-up | 40–50mm, target forward section (+Y forward ships) |
| Low orbit cinematic | Elevated 3/4, key light from upper-left |
| Side profile | Orthographic feel: camera perpendicular to longest axis |

**ForgeMCP validation:** inspect the scene, then call `blender_capture_viewport` and inspect
the returned MCP image. Canonical front/rear/left/right views require an explicit common
`framing` (`center`, `vertical_span`), which must stay constant across comparisons.
`three_quarter` uses perspective. Current capture uses the existing view. GUI captures
preserve camera, selection, layout and view state. Retrieve completed beauty renders
using `blender_get_render_image`; a render-job status is not image evidence.

## Phase 2 — Geometry Match (Least → Most Detail)

Build in three tiers so the asset stops looking "boxy" early:

### Tier 1 — Silhouette (blockout)
- Primary masses only; correct proportions vs reference
- Forward axis and scale locked (1 unit = 1 meter)
- Visual check: compare an actual image at the reference camera angle when one is available

### Tier 2 — Panel breaks (depth)
- Horizontal ribs, vertical stiffeners, belt lines, keel strips
- Recessed bays, inset panels, stepped noses
- Raised spine segments, module offsets
- **Use cylinders, torus, chamfered boxes** — break 90° corners

### Tier 3 — Greebles + hero features
- Pipes, vents, antennas, windows, lights, decals
- Reference-specific features (logo, sensor, dish, planet placeholder)

**Anti-pattern:** 200 identical tiny cubes at origin. **Pattern:** Named, positioned, parented parts on hull surfaces.

## Phase 3 — Materials Match

Extract palette from reference analysis. Limit unique materials (8–12 hero assets).

| Reference look | Shader approach |
|--------------|-----------------|
| Matte weathered metal | Principled: metallic 0.85–1.0, roughness 0.45–0.65, noise variation |
| Dark recesses | Separate `MAT_*_Recess`, very low base color, roughness 0.7+ |
| Panel contrast | Light/dark hull pair, ΔL ≥ 15% between adjacent panels |
| Glass / windows | Transmission + low emission; static strength (no shared blink) |
| Emissive lights | **Per-object** `MAT_LightInst_*` materials only |
| Decals | Emission or transparent BSDF; white/industrial lettering |

See `realistic-style/references/pbr-values.md` and `materials/references/surface-recipes.md`.

**Never:** animate `Emission Strength` on `MAT_Hull_*` or other multi-user structural materials.

## Phase 4 — Lighting Match

| Reference lighting | Setup |
|-------------------|--------|
| Strong sun, hard shadows | `LGT_Key_Sun` SUN, energy 3–8, angle 2–5° |
| Space / orbit | Dark world (strength 0.08–0.15), no flat gray background |
| Rim separation | `LGT_Rim_*` area/spot from behind-above |
| Fill in shadows | Low `LGT_Fill_*` or slight world ambient — avoid pure black crush |
| Planet / nebula | World shader or `SM_Env_*` placeholder sphere |

Activate **lighting** skill. Match key direction first; tune energy second.

## Phase 5 — Rendering + Grading Match

| Task | Preview (playback) | Final quality |
|------|-------------------|---------------|
| Engine | EEVEE — sharp animation preview | Cycles or EEVEE per target |
| Motion blur | Off during preview | On only if reference shows blur |
| DOF | Off unless reference is shallow | Match focus subject |
| Color management | AgX | Match reference contrast |
| Exposure | 0.2–0.45 typical space scenes | Adjust until hull readable |
| Look | AgX Base Contrast default | High Contrast if reference is punchy |

**Playback blur fix:** EEVEE + `taa_samples` 1–8 + motion blur off + no Cycles viewport during animation scrub.

Activate **rendering** skill for pass output and final stills.

## Phase 6 — Actual Image Comparison and Refinement

After each major phase, request and inspect actual pixels through viewport capture or
completed render-image retrieval. If live image tools are unavailable, report visual
acceptance pending. Never infer matching from scene counts or job metadata.

```
1. Read all supplied references; report inaccessible files instead of replacing them
2. Write approximate proportions and silhouette landmarks in the reference report
3. Inspect the scene and build/refine only authorized geometry
4. Capture front and side pixels with consistent orientation, framing and scale
5. Inspect the MCP images against the corresponding references
6. List the five most important visible discrepancies and their evidence
7. Label each cause: camera, geometry, lighting, material, or rendering
8. Preview/apply the highest-impact supported corrections and inspect geometry again
9. Capture and inspect new images, documenting whether each discrepancy improved
10. Repeat until the brief's thresholds pass or supported improvement is exhausted
```

### Gap categories (prioritize top-down)

1. Camera / framing wrong
2. Silhouette / proportions wrong
3. Too flat / boxy (missing tier-2 breaks)
4. Materials too uniform / wrong value range
5. Lighting direction or exposure wrong
6. Missing hero features (decals, windows, env)
7. Micro-detail density mismatch

Define thresholds before refinement. For the Genesis Engine mechanical mannequin,
proportions and front/side silhouettes are mandatory gates, even if eight other checklist
categories pass. Useful initial tolerances are landmark placement within about 3% of
height and major silhouette widths/depths within about 5%, after camera alignment; mark
these as estimates unless measured. Also inspect connectivity, boundaries, face valence,
normals and deformation suitability. Shading cannot repair geometry, and quad counts
cannot establish good joint loops. Mechanical paneling must follow the references;
do not invent internal bones, organs, extra armor, ornaments or new colors.

## Skill Routing (Reference Tasks)

```
blender-director
  → reference-image-match (this doc)
  → [discipline: hard-surface | environment-artist | character-artist]
  → [style: realistic-style | horror-style | stylized-style | lowpoly-style]
  → materials → lighting → rendering
  → visual-match-checklist → validation-checklist
```

## MCP Execution Checklist

- [ ] `blender_scene_info` and relevant read-only inspections — baseline scene and targets
- [ ] Reference analysis written
- [ ] Camera + target empty positioned
- [ ] Geometry tiers 1→2→3
- [ ] Materials from extracted palette
- [ ] Lights + world
- [ ] Grading (AgX exposure/look)
- [ ] Compare an actually viewable render/screenshot vs reference, or mark visual review pending
- [ ] Gap list + fixes
- [ ] Save a new `.blend` copy only when requested; active-file save is not exposed
- [ ] Validation report

## Common Failures (Fix Immediately)

| Symptom | Cause | Fix |
|---------|-------|-----|
| Entire ship white when animating | Emission keyed on shared hull material | Per-light materials; clear structural mat animation |
| Black camera view | Camera inside mesh or no lights | Reposition CAM; boost key + world |
| Boxy, toy-like | Tier-2 panel breaks skipped | Ribs, belts, recesses, chamfers before greebles |
| Reference angle wrong | Camera not matched first | TRACK_TO target; match lens and position |
| Blurry on spacebar | Cycles viewport + low samples | EEVEE preview; motion blur off |
| Flat grey clay | No lighting / no material contrast | Sun + rim; light/dark panel pair |
| Details float at origin | Parent/position not set | Parent to root; place on hull surface |

## Good User Prompts

- "Match this photo — industrial freighter, matte grey hull, strong upper-left sun, full ship in frame"
- "Upgrade existing ship in `spacecraft.blend` to match attached reference; do not rebuild"
- "Reference attached. Analyze first, then camera match, then materials and lighting"
- "Iterate using ForgeMCP; review render output against the reference when it is available"

## Delivery

Include in completion message:

- Reference analysis summary (palette + camera + lighting)
- Before/after image description when images were available; otherwise state that visual review is pending
- Remaining gaps (if any) with honest assessment
- File path saved
- Active skills used
