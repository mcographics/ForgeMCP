"""Bounded maintenance of Tanya Workspace transient pose and playback objects."""

import hashlib
import secrets
import sys
import time
from pathlib import Path

import bpy

from .automation import RecipeError

CHAINS = {"lForearmTwist": 4, "rForearmTwist": 4, "lShin": 3, "rShin": 3}
FILTER = "Pose Tanya \u00b7 points only"


def require(ok, message):
    if not ok:
        raise RecipeError("unsafe_pose_cleanup", message)


def context():
    scene = bpy.context.scene
    path = Path(bpy.data.filepath)
    require(
        bpy.app.background
        and path.stem.startswith("Tanya_PoseMaintenance_")
        and path.is_file()
        and scene.name == "Tanya Editing"
        and bpy.context.mode == "OBJECT"
        and (not bpy.context.screen or not bpy.context.screen.is_animation_playing),
        "Use a paused background Tanya_PoseMaintenance_ copy.",
    )
    pose = sys.modules.get("tanya_workspace.pose_points")
    require(
        pose
        and not pose.STATE
        and not pose.m.ACTIVE
        and not pose.m.JOB
        and scene.get("tanya_performance_mode", "LIVE") == "LIVE",
        "Exit posing and cached playback first.",
    )
    body = scene.objects.get("Genesis 8.1 Female Mesh")
    rig = scene.objects.get("Genesis 8.1 Female")
    require(
        body
        and rig
        and not body.library
        and not rig.library
        and any(m.type == "ARMATURE" and m.object == rig for m in body.modifiers),
        "Missing local Genesis binding.",
    )
    return scene, body, rig, pose


def inventory():
    scene, body, rig, pose = context()
    objects, constraints, filters = [], [], []
    for obj in scene.objects:
        if obj.get("tanya_motion_proxy") and obj.name.startswith("Tanya Baked "):
            require(
                obj.type in {"MESH", "POINTCLOUD"}
                and obj.hide_viewport
                and obj.hide_render
                and obj.data.users == 1
                and not obj.data.animation_data
                and not obj.data.library
                and not obj.modifiers
                and not getattr(obj.data, "shape_keys", None),
                obj.name,
            )
            objects.append(obj)
    for solver in scene.objects:
        if not solver.name.startswith("Tanya IK Solver"):
            continue
        require(
            solver.type == "ARMATURE" and solver.data == rig.data and solver.hide_render,
            solver.name,
        )
        objects.append(solver)
        for name, count in CHAINS.items():
            links = list(solver.pose.bones[name].constraints)
            require(
                len(links) == 1
                and links[0].type == "IK"
                and links[0].name == "Tanya temporary pose"
                and links[0].chain_count == count,
                name,
            )
            target = links[0].target
            if target:
                require(
                    target.type == "EMPTY"
                    and target.name.startswith("Pose Tanya " + name)
                    and target.hide_render
                    and target not in objects,
                    name,
                )
                objects.append(target)
            bone = rig.pose.bones[name]
            for src in [bone] + list(bone.parent_recursive)[: count - 1]:
                matched = [
                    c
                    for c in src.constraints
                    if c.type == "COPY_TRANSFORMS"
                    and c.name.startswith("Tanya IK overlay")
                    and c.target == solver
                    and c.subtarget == src.name
                ]
                require(len(matched) == 1, src.name)
                constraints.append((src, matched[0]))
    require(
        len(constraints)
        == sum(
            c.name.startswith("Tanya IK overlay") for b in rig.pose.bones for c in b.constraints
        ),
        "Unrecognized overlay.",
    )
    for mod in body.modifiers:
        if mod.name.startswith(FILTER):
            group = mod.node_group if mod.type == "NODES" else None
            require(
                group
                and group.name.startswith("Tanya Pose Points Only")
                and group.users == 1
                and not group.library
                and not group.animation_data
                and len(group.nodes) == 3
                and len(group.links) == 2
                and {
                    (link.from_node.type, link.from_socket.name, link.to_node.type)
                    for link in group.links
                }
                == {
                    ("GROUP_INPUT", "Geometry", "SEPARATE_COMPONENTS"),
                    ("SEPARATE_COMPONENTS", "Point Cloud", "GROUP_OUTPUT"),
                },
                mod.name,
            )
            filters.append(mod)
    for obj in objects:
        require(
            not obj.library
            and not obj.animation_data
            and not obj.constraints
            and not obj.children
            and not obj.parent
            and list(obj.users_collection) == [scene.collection]
            and list(obj.users_scene) == [scene],
            "Non-temporary links: " + obj.name,
        )
    users = bpy.data.user_map(subset=objects) if objects else {}
    for obj in objects:
        allowed = {scene, scene.collection}
        if obj.type == "ARMATURE":
            allowed.add(rig)
        if obj.type == "EMPTY":
            allowed.update(o for o in objects if o.type == "ARMATURE")
        extra = users.get(obj, set()) - allowed
        require(not extra, f"{obj.name}: other dependencies {sorted(u.name for u in extra)}")
    for bone in rig.pose.bones:
        for con in bone.constraints:
            if getattr(con, "target", None) in objects:
                require((bone, con) in constraints, "Unrelated bone constraint.")
    require(
        not any(getattr(c, "target", None) in objects for c in rig.constraints),
        "Object constraint.",
    )
    plan = dict(
        file=bpy.data.filepath,
        frame=scene.frame_current,
        objects=[o.name for o in objects],
        filters=[m.name for m in filters],
        constraints=[[b.name, c.name, c.target.name] for b, c in constraints],
        actions=len(bpy.data.actions),
        bones=len(rig.data.bones),
    )
    return plan, constraints, filters, objects


def daz_plan(rig):
    require(
        bpy.app.background
        and not rig.get("tanya_ik_controller")
        and not any(
            obj.get("tanya_ik_source") or obj.name.startswith(rig.name + " - IK Controls")
            for obj in bpy.data.objects
        )
        and not any(
            c.name.startswith("Tanya IK | ") for b in rig.pose.bones for c in b.constraints
        ),
        "Use a clean background copy with no DAZ controllers.",
    )
    ik = sys.modules.get("tanya_workspace.tanya_daz_ik")
    require(
        ik and any(name.endswith("import_daz") for name in bpy.context.preferences.addons.keys()),
        "DAZ Importer and Tanya Workspace required.",
    )
    require(
        rig.animation_data
        and rig.animation_data.action
        and len([s for s in rig.animation_data.action.slots if s.target_id_type == "OBJECT"]) == 1,
        "Expected one active armature slot.",
    )
    return dict(
        source=rig.name,
        action=rig.animation_data.action.name,
        create=rig.name + " - IK Controls",
        controls=list(ik.CONTROL_NAMES),
        links="Muted world transforms on source bones and object, original playback retained",
    )


def build_daz(body, rig):
    ik = sys.modules["tanya_workspace.tanya_daz_ik"]
    layer = bpy.context.view_layer
    enabled = body.hide_viewport, rig.hide_viewport, rig.hide_select, rig.hide_get()
    active = layer.objects.active
    selected = [o for o in layer.objects if o.select_get()]
    try:
        body.hide_viewport = True
        rig.hide_viewport = False
        rig.hide_set(False)
        controls = ik.build(rig)
        missing = [name for name in ik.CONTROL_NAMES if not controls.pose.bones.get(name)]
        require(not missing, "Missing controls: " + str(missing))
        errors = ik.snap_ik(controls)
        ik.original_mode(rig, controls, select=False)
        require(
            len(errors) == 4 and all(0 <= e < 0.001 for e in errors.values()),
            "IK snap error exceeds 1 mm.",
        )
        require(
            controls.animation_data.action != rig.animation_data.action
            and all(
                c.mute
                for b in rig.pose.bones
                for c in b.constraints
                if c.name.startswith(ik.PREFIX)
            ),
            "Original animation bypass failed.",
        )
        return dict(
            controller=controls.name,
            bones=len(controls.data.bones),
            snap_errors=errors,
            action=controls.animation_data.action.name,
            saved=False,
        )
    except Exception as exc:
        raise RecipeError(
            "daz_build_failed", f"Discard working session. {type(exc).__name__}: {str(exc)[:240]}"
        ) from exc
    finally:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        body.hide_viewport, rig.hide_viewport, rig.hide_select, hidden = enabled
        rig.hide_set(hidden)
        for obj in layer.objects:
            if obj.select_get() != (obj in selected):
                obj.select_set(obj in selected)
        layer.objects.active = active
        layer.update()


def probe_plan():
    scene, body, rig, pose = context()
    ik = sys.modules.get("tanya_workspace.tanya_daz_ik")
    controls = scene.objects.get(rig.get("tanya_ik_controller", ""))
    require(
        bpy.app.background
        and ik
        and controls
        and controls.get("tanya_ik_source") == rig.name
        and not rig.get("tanya_ik_enabled")
        and not scene.get("tanya_final_extended_30"),
        "Requires an editable control rig in original mode.",
    )
    shapes = {}
    for obj in scene.objects:
        if obj.name.startswith(("CS_Circle", "CS_Cube", "CS_Ball", "Arrows")):
            shapes[obj.name] = dict(
                users=obj.users,
                shape_users=sum(
                    b.custom_shape == obj
                    for arm in scene.objects
                    if arm.type == "ARMATURE"
                    for b in arm.pose.bones
                ),
                display=obj.empty_display_type,
                size=obj.empty_display_size,
            )
    return dict(
        probe="Enable controls, offset each hand and heel IK by 1 cm separately, measure live points, restore original.",
        shapes=shapes,
        target=scene.get("tanya_animation_target_rig", ""),
        body_visible=body.visible_get(),
        rig_visible=rig.visible_get(),
        controller=controls.name,
        controller_hidden=controls.hide_viewport,
        selectable=not controls.hide_select,
        active_pair=ik.pair(bpy.context)[1] == controls,
    )


def probe():
    from array import array

    scene, body, rig, pose = context()
    ik = sys.modules["tanya_workspace.tanya_daz_ik"]
    controls = scene.objects[rig["tanya_ik_controller"]]
    pairs = [("lHandIK", "lHand"), ("rHandIK", "rHand"), ("lHeelIK", "lFoot"), ("rHeelIK", "rFoot")]
    bases = {name: controls.pose.bones[name].matrix_basis.copy() for name, _ in pairs}
    hidden = rig.hide_get(), controls.hide_get()

    def measure():
        start = time.monotonic()
        graph = bpy.context.evaluated_depsgraph_get()
        geo = body.evaluated_get(graph).evaluated_geometry()
        require(geo.pointcloud and len(geo.pointcloud.points), "No evaluated point cloud.")
        cloud = geo.pointcloud
        coords = array("f", [0]) * (3 * len(cloud.points))
        cloud.points.foreach_get("co", coords)
        return (
            coords,
            {end: rig.pose.bones[end].head.copy() for _, end in pairs},
            time.monotonic() - start,
        )

    try:
        ik.controls_mode(rig, controls, select=False)
        a, p, _ = measure()
        import numpy as np

        movements = {}
        for name, end in pairs:
            hand = controls.pose.bones[name]
            mat = hand.matrix.copy()
            mat.translation.x += 0.01
            hand.matrix = mat
            controls.update_tag()
            b, q, u = measure()
            require(len(a) == len(b), "Point count changed.")
            delta = np.frombuffer(b, dtype=np.float32) - np.frombuffer(a, dtype=np.float32)
            distances = np.linalg.norm(delta.reshape(-1, 3), axis=1)
            movements[name] = dict(
                moved_over_1mm=int((distances > 0.001).sum()),
                end_move_m=(q[end] - p[end]).length,
                max_point_move_m=float(distances.max()),
                sample_seconds=u,
                selectable=not hand.bone.hide_select and not hand.bone.hide,
            )
            hand.matrix_basis = bases[name]
            controls.update_tag()
        return dict(
            points=len(a) // 3, movements=movements, controls_visible=controls.visible_get()
        )
    except Exception as exc:
        raise RecipeError("probe_failed", str(exc)[:250]) from exc
    finally:
        for name, matrix in bases.items():
            controls.pose.bones[name].matrix_basis = matrix
        ik.original_mode(rig, controls, select=False)
        rig.hide_set(hidden[0])
        controls.hide_set(hidden[1])
        bpy.context.view_layer.update()


class PoseCleanup:
    pending = None

    def preview(self, args):
        require(
            set(args) == {"mode"}
            and args["mode"] in ("cleanup", "cycle", "build_daz", "probe_daz"),
            "Choose cleanup, cycle, build_daz or probe_daz.",
        )
        plan, links, filters, objects = inventory()
        require(
            args["mode"] == "cleanup" or not (links or filters or objects),
            "Remove temporary helpers first.",
        )
        if args["mode"] == "build_daz":
            plan["daz"] = daz_plan(context()[2])
        if args["mode"] == "probe_daz":
            plan["probe"] = probe_plan()
        key = secrets.token_hex(16)
        self.pending = (key, time.monotonic(), args["mode"], plan, bpy.context.scene.as_pointer())
        return dict(
            preview_id=key,
            mode=args["mode"],
            plan=plan,
            saves_file=False,
            backup=str(Path(bpy.data.filepath).with_suffix(".blend.backup")),
            recovery="On failure discard worker memory and reopen disk copy.",
        )

    def apply(self, args):
        pending, self.pending = self.pending, None
        require(
            pending
            and args == dict(preview_id=pending[0], confirmation=pending[0])
            and time.monotonic() - pending[1] < 300
            and bpy.context.scene.as_pointer() == pending[4],
            "Preview required.",
        )
        plan, links, filters, objects = inventory()
        if pending[2] == "build_daz":
            plan["daz"] = daz_plan(context()[2])
        if pending[2] == "probe_daz":
            plan["probe"] = probe_plan()
        require(plan == pending[3], "Stale plan.")
        scene, body, rig, pose = context()
        path = Path(bpy.data.filepath)
        backup = path.with_suffix(".blend.backup")
        require(
            not backup.is_symlink() and not path.is_symlink(),
            "Require regular backup and work files.",
        )
        if not backup.exists():
            with path.open("rb") as src, backup.open("xb") as dst:
                while chunk := src.read(1048576):
                    dst.write(chunk)
        with path.open("rb") as src, backup.open("rb") as dst:
            require(
                hashlib.file_digest(src, "sha256").digest()
                == hashlib.file_digest(dst, "sha256").digest(),
                "Backup mismatch.",
            )
        if pending[2] == "build_daz":
            return build_daz(body, rig)
        if pending[2] == "probe_daz":
            return probe()
        if pending[2] == "cycle":
            for _ in range(2):
                items = pose.handles(scene, rig, True)
                try:
                    require(
                        len(items) == 4
                        and sum(o.name.startswith("Tanya IK Solver") for o in scene.objects) == 1,
                        "Unexpected handle count.",
                    )
                    try:
                        pose._check_pose_helpers(scene, rig, body)
                    except ValueError:
                        pass
                    else:
                        raise RecipeError("duplicate_guard", "Missing duplicate guard.")
                finally:
                    pose.release(rig, items)
                bpy.context.view_layer.update()
                require(inventory()[0] == plan, "Transient state leaked.")
            return dict(cycles=2, plan=plan)
        for bone, c in links:
            bone.constraints.remove(c)
        for mod in filters:
            group = mod.node_group
            body.modifiers.remove(mod)
            if not group.users:
                bpy.data.node_groups.remove(group)
        for obj in objects:
            data = obj.data
            kind = obj.type
            bpy.data.objects.remove(obj, do_unlink=True)
            if kind in ("MESH", "POINTCLOUD") and not data.users:
                (bpy.data.meshes if kind == "MESH" else bpy.data.pointclouds).remove(data)
        bpy.context.view_layer.update()
        after = inventory()[0]
        require(
            not any(after[k] for k in ("objects", "constraints", "filters"))
            and after["actions"] == plan["actions"]
            and after["bones"] == plan["bones"],
            "Check backup.",
        )
        return dict(after=after, backup=str(backup), saved=False)
