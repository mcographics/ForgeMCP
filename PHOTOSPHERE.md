# ForgeMCP photosphere v1

The native editor bridge and the Python catalog must both be updated. Reloading only the server leaves the old editor unable to validate the new domain. The bridge uses existing authenticated material_edit_preview and material_edit_apply commands.

1. On an explicit UE session, verify project_info and inspect /Game/COSMOS/Sun/M_Sun. This version is restricted to a saved, clean 11-node opaque unlit draft with a blackbody and a Multiply driving Emissive, no scalar/vector parameters.
2. Use unreal_preview_photosphere with session_id and recipe containing asset_path, action edit, surface_state from state_id, blackbody_id from the BlackBody node and emissive_id from the current MP_EmissiveColor source. No raw HLSL or client path is accepted. The fixed template lives in ForgePhotosphere.inl.
3. Review the response. Submit its one-time preview_id and identical confirmation through unreal_apply_material_edits. Verify completed, compiled, compiler_errors, recovery paths and saved=false. Old expressions remain for recovery. The template adds 15 expressions. Runtime projection is off by default. No mesh changes.
4. Reinspect. Request action save with the new state and output IDs. Review the backup path and apply the new preview separately. File equality with the backup and current shader validation are required. Verify saved and reload independently. Recovery files are under Saved/MajesticForge/MaterialRecovery. Restore only with the editor closed and after preserving newer work.

Test evidence for 2026-12-20 lives in G:/CosmosSolar_20261220/Evidence (edit.result.json, save.result.json, reload.py) and Saved/Logs/COSMOS.log of that isolated fixture. The original COSMOS editor has not been modified by this test. Compilation is for the active editor RHI and quality. No claim of final visual fidelity, arbitrary surface graph support, or cook-platform coverage.
