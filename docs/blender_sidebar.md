# ForgeMCP Blender Sidebar

## Layout

The ForgeMCP tab is ordered as follows:

1. The existing `assets/Banner.png` artwork, packaged byte-for-byte at
   `blender-addon/majestic_forge/resources/banner.png`.
2. **Connection Diagnostics**, with the Blender bridge state and separate MCP
   host state/transport labels, plus the existing Start Bridge / Stop Bridge action.
3. **Advanced Diagnostics**, collapsed by default, with the loopback endpoint,
   bridge and transfer protocol versions, Blender session ID, and last authenticated
   request time.
4. **LiveMotion**, an independent collapsed panel.
5. **Settings** and the existing **Send to Unreal** panel.

The original square logo remains in Add-on Preferences. The sidebar uses Blender's
native custom icon preview for the horizontal banner at `template_icon` scale 10.0.
The scale is applied uniformly, preserving the source artwork's aspect ratio. The
banner stays centered immediately above Connection Diagnostics; no explicit spacer
is added between them. Blender 5.2.3 reports the preview as 256×109 pixels
(32×14 icon units). In this Blender build, `UILayout.template_image` is not exposed
to Python, so the native custom preview remains the compact image path.

## Diagnostics and transport boundaries

The Blender adapter listens on authenticated TCP bound to IPv4 loopback. The current
Python MCP host is configured for stdio, but the Blender add-on has no verified host
runtime telemetry. The panel therefore reports the MCP host connection and transport
as **Unknown** until such telemetry is supplied; a running Blender listener and a
recent authenticated request do not establish that an MCP client remains connected.

The status formatter recognizes `stdio` and `streamable_http`/`streamable-http` for
future verified status inputs. This UI change does not implement Streamable HTTP or
add a network probe. Drawing the panel reads existing in-memory bridge state only;
it does not perform socket or file operations. Authentication tokens are never
displayed.

## LiveMotion status

LiveMotion is a UI scaffold only. Its compact labels cover camera selection/status,
Left/Right/Both hand mode, target armature, bone mapping/calibration,
smoothing/sensitivity, recording/keyframes, tracking start/stop, and future face/body
tracking. The full scope is available in the panel tooltip. These are disabled labels,
not controls, and do not invoke operations. Webcam capture, MediaPipe, retargeting,
and continuous skeletal animation are not implemented.

## Visual refinement — 2026-10-31

- The banner uses `template_icon` scale 10.0 (up from 7.5), with centered native
  rendering and no added vertical separator. No custom drawing, LiveMotion behavior,
  bridge transport, or version changes were introduced.
- Advanced Diagnostics uses shorter protocol, transfer, and request labels. Its panel
  tooltip explains that MCP host/transport stay Unknown without verified telemetry.
- **Runtime reload — PARTIAL:** the in-place reload was invoked in Blender 5.2.3 LTS.
  The session remained connected, all five ForgeMCP panel classes were registered, and
  the untitled scene still contained the same Camera and Light objects.
- **Visual UI acceptance — NOT VERIFIED:** the screenshot capture timed out twice and
  ForgeMCP's viewport image does not include the sidebar. Banner proportions, narrow
  width clipping, visible tooltip behavior, and expand/collapse appearance still need
  owner inspection.

## Verification status — 2026-10-30

- **Focused checks — PASS:** 7 diagnostic, package-manifest, and release-contract
  tests; targeted Ruff checks; Python `compileall` for the changed add-on, packaging,
  and test files.
- **Blender 5.2.3 LTS background smoke — PASS:** add-on registered/unregistered,
  diagnostic, LiveMotion, and settings panels registered, and the actual Bridge
  Start/Stop operators started and stopped the authenticated loopback listener. The
  banner preview reported 256×109 image pixels and 32×14 icon units. A separate
  Blender-side panel draw-contract check passed for running and stopped/unknown
  states, the cached endpoint, unavailable listener, disabled LiveMotion placeholders,
  and collapsed-panel flags.
- **Package smoke — PASS:** the temporary 0.2.49-alpha.1 archive contained 19
  expected entries; its banner SHA-256 matched `assets/Banner.png` exactly. No
  release artifact was published or version incremented.
- **Full test suite — PARTIAL:** `pytest -q` reported 628 passed, 13 errors, and 1
  failure. The errors are existing render-ownership tests that import Blender's
  `mathutils` module under the regular CPython test runner. The failure is the stdio
  discovery test's expected tool list, which omits the already-present Auto-Rig Pro
  preview/apply tools. Neither issue is in the sidebar code changed here.
- **Visual UI acceptance — NOT VERIFIED:** the isolated visible Blender session
  enabled the add-on, but Windows screenshot capture timed out twice. Narrow-width
  rendering and interactive expand/collapse behavior therefore still need a visual
  review in Blender. The isolated window was closed without saving; the user's open
  scene was not targeted.

No Unreal plugin or Unreal UI file was changed. Webcam capture, MediaPipe,
retargeting, and continuous motion streaming remain deferred.
