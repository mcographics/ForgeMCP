# Tanya pose maintenance

Use a disposable local copy named `Tanya_PoseMaintenance_<unique name>.blend` beside the source for relative asset resolution. Keep the original file and unsaved work separate. Blender must have the updated ForgeMCP adapter and Tanya Workspace enabled. DAZ control generation also requires the installed DAZ Importer with Simple IK. The rig is specific to the Genesis 8.1 Female binding in the Tanya Editing scene.

The adapter registers a Blender background CLI command. Start a separate hidden worker with Blender's arguments `--background --disable-autoexec "<working copy>" --command forge_pose_maintenance`. This pumps the authenticated ForgeMCP main-thread dispatcher for ten minutes and does not write a result automatically. No arbitrary script or operator input is accepted. Use the updated local ForgeMCP server. Refresh the MCP client tool catalog if necessary.

1. Discover sessions. Check the exact worker session, file, mode and objects with `blender_scene_info`. Never target an interactive instance.
2. Call `blender_preview_pose_cleanup` with that session ID and one mode from the table. Inspect every planned change. The first apply creates a sibling `.blend.backup` of the disk input and checks its hash. This backup does not include unsaved changes.
3. Apply with `blender_apply_pose_cleanup` using the same session ID and the reviewed preview ID as both preview_id and confirmation. A preview expires after five minutes and is consumed once. Some operations take longer than 60 seconds. After timeout, inspect state before taking another action.
4. Inspect the resulting scene and rig. On failure discard worker memory and restart from the unchanged input. After successful cleanup or construction, separately preview and apply creative `save_copy` to a new destination. Reopen a byte-identical working copy for tests. Never save diagnostic poses.

| Mode | Scope |
|---|---|
| cleanup | Remove recognized transient overlay constraints, helper solvers and targets, temporary point-only filters, and hidden tagged motion proxies. Keep disk caches, actions, skin weights, the original skeleton and live point workspace. |
| cycle | Create and release the temporary handles twice. Check the duplicate guard and report leaked helpers. Use a clean copy without active controls. |
| build_daz | Use the installed Tanya Workspace builder to generate an independent controller with its own action. Match the hands and feet, require errors below 1 mm and leave the source links muted. |
| probe_daz | On a disposable controller copy in Original mode, move each hand and heel separately by 1 cm. Report endpoint movement, evaluated point count and points displaced more than 1 mm. Restore Original mode. Timings include evaluation and point readback and cannot establish viewport FPS. |

Use the Blender **Tanya** sidebar in the **Pose** section. In **Pose & IK**, select **Controls** for editing and **Original** to return to source playback. The temporary sphere system must be inactive when enabling the persistent rig. Check hand and foot motion, pole direction, switching modes, play and pause, and saving and reopening in a production window before interactive acceptance.
