---
title: "Proposed milestone: Anatomical rig validation and automated deformation correction"
created: 2026-10-30
status: Partially complete — sampled correction verified; playback acceptance pending
summary: "The reversed four-finger local-X keys were corrected and sampled poses verified in v003; continuous playback and full multi-view acceptance remain pending."
chronology: false
---

# FORGEMCP — ANATOMICAL RIG VALIDATION & AUTOMATED DEFORMATION CORRECTION

**Milestone ID:** FMCP-BLENDER-HAND-ANATOMY-CORRECTION  
**Status:** PARTIALLY COMPLETE — SAMPLED CORRECTION VERIFIED; PLAYBACK ACCEPTANCE PENDING  
**Depends on:** [Incorrect finger flexion direction](../08_Bugs_and_Failures/ForgeMCP_Incorrect_Hand_Finger_Flexion_Direction_2026-10-30.md)  
**Prototype:** Hand_Rig_Animation_Final_20261030_v002.blend

## Objective

Resolve the user-confirmed reverse-bending defect on a recoverable copy of the hand prototype. Establish a labeled hand coordinate frame, verify every joint’s local axis, correct animation signs, and confirm that the saved file moves toward and away from the palm in a way that looks plausible. This record began as a proposal. A versioned correction was subsequently made; see the execution report and progress update below. The remaining acceptance gates are not being treated as passed.

## Work packages

1. **Baseline:** preserve v002 and its recovery checkpoint; independently reopen the exact input; record Blender and ForgeMCP versions, mesh identity, rig hierarchy, Action, transforms and neutral pose.
2. **Coordinate frame:** label palm, dorsal surface, wrist-to-fingertip direction, thumb direction and intended flexion vector from the mesh and the approved neutral view.
3. **Single-joint diagnosis:** reset to neutral, pose one joint and one sign at a time, record local matrices and tip paths, and compare all three candidate local axes. Identify roll or parent-space discrepancies.
4. **Direction correction:** change only the proven sign/axis assumptions on a new versioned copy. Preserve the existing skeleton and weights unless measured deformation evidence requires a separately reviewed weight edit.
5. **Articulation:** produce open, single-digit, thumb-opposition, partial-curl and intended close poses. Avoid forcing a full fist if geometry or contact makes it invalid.
6. **Regression:** check isolated finger motion, weight normalization, influence limits, neutral restoration, repeatable Action evaluation, degenerate geometry and likely mesh self-contact.
7. **Visual acceptance:** review front, back, side and palm orthographic views. Numerical tests and visual judgments are separate acceptance gates.
8. **Persistence:** save a new file, independently reopen it, read back exact objects and Action, and replay the corrected motion.

## Execution update — October 30, 2026

**Completed:** preserved and independently read back v002; confirmed the four-finger local-X sign cause; corrected the finger Action on v003 without changing the skeleton, weights or geometry; evaluated each finger and thumb, combined curls, open pose and neutral return; independently reopened v003; and inspected several viewport captures of the close pose.

**Still pending:** continuous timeline playback of v003, complete front/back/side/palm visual review at the required poses, detailed fingertip path review across all intermediate frames, and comprehensive self-intersection/contact analysis. The milestone therefore remains partially complete. See [execution and verification report](ForgeMCP_Hand_Anatomical_Correction_Validation_2026-10-30.md).
## Acceptance criteria

- Fingers flex toward the palm and extend back to neutral.
- Each joint uses the documented anatomical axis and sign.
- Fingertip paths are continuous and plausible.
- Adjacent fingers do not move unintentionally beyond measured tolerances.
- Thumb flexion and opposition are separately intelligible and do not break the web space or palm.
- Deformation remains stable across the accepted range.
- Neutral pose restoration succeeds after animation and after save/reopen.
- A human visual review approves all required orthographic views.
- Evidence, changed files, remaining defects and exact test boundaries are added to the Encyclopedia.

No ARP, Rigify or custom alternative should silently replace the chosen skeleton. If the existing structure proves unsuitable, record the evidence and propose a separate replacement plan before rebuilding.
