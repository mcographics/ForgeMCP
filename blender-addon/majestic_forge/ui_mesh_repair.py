# SPDX-License-Identifier: MIT
"""Native sidebar controls for bounded mesh analysis and conservative repair."""

import bpy


class FORGEMCP_OT_mesh_analyze(bpy.types.Operator):
    bl_idname = "forgemcp.mesh_analyze"
    bl_label = "Analyze Mesh"
    bl_description = "Run diagnostics without changing the source object or creating a copy"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return bool(context.active_object and context.active_object.type == "MESH")

    def execute(self, context):
        from . import _bridge, _preferences
        from .geometry_capacity import GeometryLimits

        if _bridge is None:
            self.report({"ERROR"}, "Start the ForgeMCP bridge before analyzing a mesh.")
            return {"CANCELLED"}
        try:
            limits = GeometryLimits.from_preferences(_preferences(context))
            _bridge.mesh_repair_jobs.start(context.active_object.name, limits, mode="analyze")
        except Exception as error:
            self.report({"ERROR"}, str(error)[:240])
            return {"CANCELLED"}
        return {"FINISHED"}


class FORGEMCP_OT_mesh_auto_repair(bpy.types.Operator):
    bl_idname = "forgemcp.mesh_auto_repair"
    bl_label = "Analyze and Auto Repair"
    bl_description = "Analyze the active mesh and create a separately validated repair candidate"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return bool(context.active_object and context.active_object.type == "MESH")

    def execute(self, context):
        from . import _bridge, _preferences
        from .geometry_capacity import GeometryLimits

        if _bridge is None:
            self.report({"ERROR"}, "Start the ForgeMCP bridge before starting mesh repair.")
            return {"CANCELLED"}
        try:
            limits = GeometryLimits.from_preferences(_preferences(context))
            _bridge.mesh_repair_jobs.start(context.active_object.name, limits, mode="repair")
        except Exception as error:
            self.report({"ERROR"}, str(error)[:240])
            return {"CANCELLED"}
        return {"FINISHED"}


class FORGEMCP_OT_cancel_mesh_auto_repair(bpy.types.Operator):
    bl_idname = "forgemcp.cancel_mesh_auto_repair"
    bl_label = "Cancel Job"
    bl_description = "Cancel between analysis or native repair stages"
    bl_options = {"INTERNAL"}

    job_id: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        from . import _bridge

        if _bridge is None or not self.job_id:
            self.report({"ERROR"}, "No active ForgeMCP mesh job is available.")
            return {"CANCELLED"}
        try:
            _bridge.mesh_repair_jobs.cancel(self.job_id, self.job_id)
        except Exception as error:
            self.report({"ERROR"}, str(error)[:240])
            return {"CANCELLED"}
        return {"FINISHED"}


class FORGEMCP_OT_mesh_repair_report(bpy.types.Operator):
    bl_idname = "forgemcp.mesh_repair_report"
    bl_label = "Detailed Report"
    bl_description = "Review findings, repair plans, results, and checks that were not run"
    bl_options = {"INTERNAL"}

    job_id: bpy.props.StringProperty(options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        from . import _bridge

        return _bridge is not None and _bridge.mesh_repair_jobs.last_job_id is not None

    def invoke(self, context, event):
        from . import _bridge

        self.job_id = _bridge.mesh_repair_jobs.last_job_id
        return context.window_manager.invoke_props_dialog(self, width=540)

    def draw(self, context):
        from . import _bridge

        layout = self.layout
        job = _bridge.mesh_repair_jobs.jobs.get(self.job_id)
        if not job:
            layout.label(text="Report expired or unavailable.", icon="ERROR")
            return
        layout.label(text=f"{job['status'].replace('_', ' ').title()} · {job['phase'].replace('_', ' ')}")
        layout.label(text=f"Source: {job['name']} · Mode: {job['mode']}")
        layout.label(text=f"Progress: {job['progress']:.0%}")
        result = job.get("result")
        if not result:
            if job.get("error"):
                layout.label(text=job["error"].get("message", "Job failed")[:180], icon="ERROR")
            return
        layout.separator()
        layout.label(text=result.get("summary", "Report ready."), icon="INFO")
        issues = (
            result.get("remaining_defects")
            or result.get("unresolved_issues")
            or result.get("before_issues")
            or []
        )
        box = layout.box()
        box.label(text=f"Findings: {len(issues)}", icon="MOD_DECIM")
        for issue in issues[:20]:
            column = box.column(align=True)
            column.label(text=f"{issue['severity'].upper()}: {issue['category']} ({issue['count']})")
            column.label(text=f"{issue['classification']} · confidence {issue['confidence']:.0%}")
            column.label(text=issue["proposed_repair"][:120])
        if len(issues) > 20:
            box.label(text=f"{len(issues) - 20} more findings are available in the JSON report.")
        checks = result.get("unresolved_checks", [])
        if checks:
            layout.separator()
            layout.label(text=f"Not fully verified: {', '.join(checks[:5])}", icon="QUESTION")

    def execute(self, context):
        return {"FINISHED"}


class FORGEMCP_OT_mesh_repair_highlight(bpy.types.Operator):
    bl_idname = "forgemcp.mesh_repair_highlight"
    bl_label = "Highlight Problems"
    bl_description = "Select sampled diagnostic elements in Edit Mode; this changes selection only"
    bl_options = {"INTERNAL"}

    job_id: bpy.props.StringProperty(options={"HIDDEN"})
    category: bpy.props.EnumProperty(
        name="Issue Category",
        items=(
            ("ALL", "All Findings", "Select sampled elements from all reported categories"),
            ("degenerate_geometry", "Degenerate Faces", "Select sampled degenerate faces"),
            ("inconsistent_winding", "Winding Conflicts", "Select edges with inconsistent face winding"),
            ("open_boundaries", "Boundary Edges", "Select sampled boundary edges"),
            ("non_manifold_connections", "Non-manifold Edges", "Select sampled non-manifold edges"),
            ("zero_length_edges", "Zero-length Edges", "Select sampled zero-length edges"),
            ("exact_duplicate_faces", "Duplicate Faces", "Select sampled exact topological duplicate faces"),
            ("sliver_triangles", "Sliver Faces", "Select faces containing low-quality triangles"),
            ("invalid_coordinates", "Invalid Vertices", "Select sampled non-finite coordinate vertices"),
            ("near_duplicate_vertices", "Near-duplicate Vertices", "Select sampled nearby vertex pairs"),
            ("isolated_vertices", "Isolated Vertices", "Select sampled isolated vertices"),
            ("inward_closed_components", "Inward Components", "Select sampled component root vertices"),
            ("ambiguous_component_orientation", "Ambiguous Components", "Select sampled component root vertices"),
        ),
    )

    @classmethod
    def poll(cls, context):
        from . import _bridge

        return bool(
            context.active_object
            and context.active_object.type == "MESH"
            and _bridge is not None
            and _bridge.mesh_repair_jobs.last_job_id is not None
        )

    def invoke(self, context, event):
        from . import _bridge

        self.job_id = _bridge.mesh_repair_jobs.last_job_id
        return context.window_manager.invoke_props_dialog(self, width=360)

    def execute(self, context):
        import bmesh

        from . import _bridge

        job = _bridge.mesh_repair_jobs.jobs.get(self.job_id)
        if not job or not job.get("result"):
            self.report({"ERROR"}, "The selected mesh job has no completed report yet.")
            return {"CANCELLED"}
        result = job["result"]
        if result.get("analysis_only"):
            issues = result.get("remaining_defects", [])
        else:
            issues = result.get("before_issues", [])
        if self.category != "ALL":
            issues = [issue for issue in issues if issue["category"] == self.category]
        obj = context.scene.objects.get(job["name"])
        if obj is None or obj.type != "MESH" or context.active_object != obj:
            self.report({"ERROR"}, "Make the analyzed source mesh the active object before highlighting.")
            return {"CANCELLED"}
        if obj.mode != "OBJECT" and obj.mode != "EDIT":
            self.report({"ERROR"}, "Highlighting requires Object or Mesh Edit mode.")
            return {"CANCELLED"}
        element_collections = {
            "vertex": ("vertex", len(obj.data.vertices)),
            "component_root_vertex": ("vertex", len(obj.data.vertices)),
            "edge": ("edge", len(obj.data.edges)),
            "face": ("face", len(obj.data.polygons)),
            "triangle": ("face", len(obj.data.polygons)),
        }
        targets = []
        for issue in issues:
            element_info = element_collections.get(issue.get("element_type"))
            if element_info is None:
                continue
            target_type, element_count = element_info
            for index in issue.get("element_indices", []):
                if type(index) is int and 0 <= index < element_count:
                    targets.append((target_type, index))
                if len(targets) >= 512:
                    break
            if len(targets) >= 512:
                break
        if not targets:
            self.report({"WARNING"}, "No sampled elements were available for this category.")
            return {"CANCELLED"}
        if obj.mode == "OBJECT":
            bpy.ops.object.mode_set(mode="EDIT")
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        bm.verts.index_update()
        bm.edges.index_update()
        bm.faces.index_update()
        for collection in (bm.verts, bm.edges, bm.faces):
            for element in collection:
                element.select_set(False)
        for target_type, index in targets:
            collection = bm.verts if target_type == "vertex" else bm.edges if target_type == "edge" else bm.faces
            if index < len(collection):
                collection[index].select_set(True)
        context.tool_settings.mesh_select_mode = (True, True, True)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"Selected {len(targets)} sampled elements; mesh geometry was not changed.")
        return {"FINISHED"}


class FORGEMCP_PT_mesh_repair(bpy.types.Panel):
    bl_label = "Mesh Repair"
    bl_description = "Bounded diagnostics and conservative repair on a protected copy"
    bl_idname = "FORGEMCP_PT_mesh_repair"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ForgeMCP"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 4

    def draw(self, context):
        from . import _bridge

        layout = self.layout
        layout.label(text="Analyze leaves the source untouched.", icon="INFO")
        row = layout.row(align=True)
        row.operator(FORGEMCP_OT_mesh_analyze.bl_idname, icon="VIEWZOOM")
        row.operator(FORGEMCP_OT_mesh_auto_repair.bl_idname, icon="TOOL_SETTINGS")
        if _bridge is None:
            layout.label(text="Bridge unavailable", icon="INFO")
            return
        manager = _bridge.mesh_repair_jobs
        job_id = manager.last_job_id
        job = manager.jobs.get(job_id) if job_id else None
        if not job:
            return
        layout.label(text=f"{job['status'].replace('_', ' ').title()}: {job['phase'].replace('_', ' ')}")
        layout.label(text=f"Progress: {job['progress']:.0%}")
        if job["status"] in {"queued", "running", "cancelling"}:
            button = layout.operator(FORGEMCP_OT_cancel_mesh_auto_repair.bl_idname, icon="CANCEL")
            button.job_id = job_id
        else:
            row = layout.row(align=True)
            report = row.operator(FORGEMCP_OT_mesh_repair_report.bl_idname, icon="TEXT")
            report.job_id = job_id
            highlight = row.operator(FORGEMCP_OT_mesh_repair_highlight.bl_idname, icon="RESTRICT_SELECT_OFF")
            highlight.job_id = job_id
            if job["result"]:
                layout.label(text=job["result"].get("status", "Completed"), icon="INFO")
            elif job["error"]:
                layout.label(text=job["error"].get("message", "Job failed")[:110], icon="ERROR")


CLASSES = (
    FORGEMCP_OT_mesh_analyze,
    FORGEMCP_OT_mesh_auto_repair,
    FORGEMCP_OT_cancel_mesh_auto_repair,
    FORGEMCP_OT_mesh_repair_report,
    FORGEMCP_OT_mesh_repair_highlight,
    FORGEMCP_PT_mesh_repair,
)
