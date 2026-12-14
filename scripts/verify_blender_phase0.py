"""Disposable Blender-runtime smoke checks for the Phase 0 adapter extension.

Run this only in a separate Blender process with --background --factory-startup.
It never opens or saves the user's active Tanya project.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "blender-addon"))

import bpy  # noqa: E402
from majestic_forge import character_inspection, geometry_nodes  # noqa: E402
from majestic_forge.automation import RecipeError  # noqa: E402
from majestic_forge.creative import CreativeAutomation, scene_revision  # noqa: E402
from majestic_forge.rigging import rig_info  # noqa: E402


def ensure(condition, message):
    if not condition:
        raise AssertionError(message)


def create_mesh_object(name="FG_Phase0_Cube"):
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(
        [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)],
        [],
        [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
         (2, 3, 7, 6), (3, 0, 4, 7)],
    )
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def test_rig_pagination():
    data = bpy.data.armatures.new("FG_Phase0_ArmatureData")
    rig = bpy.data.objects.new("FG_Phase0_Armature", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    previous = None
    for index in range(513):
        bone = data.edit_bones.new(f"bone_{index:04d}")
        bone.head = (0.0, 0.0, float(index) * 0.01)
        bone.tail = (0.0, 0.0, float(index) * 0.01 + 0.005)
        if previous is not None:
            bone.parent = previous
        previous = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    first = rig_info(rig.name, max_bones=1024, bone_start=0, bone_count=256)
    second = rig_info(rig.name, max_bones=1024, bone_start=256, bone_count=256)
    third = rig_info(rig.name, max_bones=1024, bone_start=512, bone_count=256)
    ensure(first["bone_count"] == 513 and first["bone_page_count"] == 256, "first bone page incorrect")
    ensure(first["next_bone_start"] == 256 and second["next_bone_start"] == 512, "bone page offsets incorrect")
    ensure(third["bone_page_count"] == 1 and third["next_bone_start"] is None, "last bone page incorrect")
    try:
        rig_info(rig.name, max_bones=512)
    except RecipeError as error:
        ensure(error.code == "operation_too_large", "wrong error for configured rig limit")
    else:
        raise AssertionError("configured maximum did not reject the 513-bone rig")
    revision = scene_revision(include_mesh_geometry=False)
    ensure(len(revision) == 64, "scene snapshot did not accept a rig larger than 256 bones")
    rig.select_set(False)

    upper_data = bpy.data.armatures.new("FG_Phase0_UpperLimitData")
    upper = bpy.data.objects.new("FG_Phase0_UpperLimit", upper_data)
    bpy.context.scene.collection.objects.link(upper)
    bpy.context.view_layer.objects.active = upper
    upper.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index in range(2048):
        bone = upper_data.edit_bones.new(f"limit_{index:04d}")
        bone.head = (1.0, 0.0, float(index) * 0.01)
        bone.tail = (1.0, 0.0, float(index) * 0.01 + 0.005)
    bpy.ops.object.mode_set(mode="OBJECT")
    last = rig_info(upper.name, max_bones=2048, bone_start=1792, bone_count=256)
    ensure(last["bone_count"] == 2048 and last["bone_page_count"] == 256
           and last["next_bone_start"] is None, "2048-bone maximum failed")
    upper.select_set(False)
    return rig


def test_character_inspection():
    obj = create_mesh_object("FG_Phase0_CharacterMesh")
    obj.shape_key_add(name="Basis")
    driven = obj.shape_key_add(name="FG_Smile")
    driver = driven.driver_add("value").driver
    driver.type = "AVERAGE"
    action = bpy.data.actions.new("FG_Phase0_Walk")
    obj.animation_data_create().action = action
    track = obj.animation_data.nla_tracks.new()
    strip = track.strips.new("FG_Phase0_NLA", 1, action)
    strip.frame_end = 10.0
    result = character_inspection.inspect_character(
        obj.name, include_visibility=True, include_evaluated=True,
    )
    ensure(result["shape_keys"]["total"] == 2, "shape keys not inventoried")
    ensure(result["drivers"]["total"] == 1, "shape-key driver not inventoried")
    ensure(result["active_actions"][0]["name"] == action.name, "active Action not inventoried")
    ensure(result["action_inventory"]["total"] >= 1, "global Action inventory missing")
    ensure(result["nla_tracks"]["total"] == 1, "NLA track not inventoried")
    ensure(result["visibility"]["hide_render"] is False, "visibility state missing")
    ensure(result["evaluated_mesh"]["status"] == "complete", "bounded evaluated mesh counts failed")


def geometry_recipe():
    return {
        "group_name": "FG_Phase0_Geometry",
        "operations": [
            {"op": "create_group"},
            {"op": "add_interface_socket", "name": "GeometryIn", "direction": "INPUT",
             "socket_type": "NodeSocketGeometry"},
            {"op": "add_interface_socket", "name": "GeometryOut", "direction": "OUTPUT",
             "socket_type": "NodeSocketGeometry"},
            {"op": "add_interface_socket", "name": "Amplitude", "direction": "INPUT",
             "socket_type": "NodeSocketFloat", "default_value": 0.25},
            {"op": "add_node", "key": "Input", "node_type": "NodeGroupInput", "location": [0, 0]},
            {"op": "add_node", "key": "Output", "node_type": "NodeGroupOutput"},
            {"op": "connect", "from_node": "Input", "from_socket": "GeometryIn",
             "to_node": "Output", "to_socket": "GeometryOut"},
        ],
    }


def test_geometry_nodes_preview_apply_and_modifier_order():
    obj = create_mesh_object()
    automation = geometry_nodes.GeometryNodeAutomation()
    preview = automation.preview(geometry_recipe())
    result = automation.apply(preview["preview_id"], preview["preview_id"])
    ensure(result["state"] == "applied" and result["group"]["link_count"] == 1, "group apply failed")
    inspected = geometry_nodes.inspect_geometry_node_group("FG_Phase0_Geometry")
    ensure(inspected["node_count"] == 2 and inspected["link_count"] == 1, "group readback incorrect")
    amplitude = next(item for item in inspected["interface"] if item["name"] == "Amplitude")
    try:
        automation.preview({
            "group_name": "FG_Phase0_Geometry",
            "operations": [
                {"op": "add_node", "key": "Alternative", "node_type": "NodeGroupInput"},
                {"op": "connect", "from_node": "Alternative", "from_socket": "GeometryIn",
                 "to_node": "Output", "to_socket": "GeometryOut"},
            ],
        })
    except RecipeError as error:
        ensure(error.code == "input_already_connected", "conflicting link was not rejected clearly")
    else:
        raise AssertionError("a conflicting single-input link was silently replaced")

    add_preview = automation.preview({
        "group_name": "FG_Phase0_Geometry",
        "operations": [
            {"op": "add_modifier", "object_name": obj.name, "modifier_name": "GN_A", "modifier_index": 0},
            {"op": "add_modifier", "object_name": obj.name, "modifier_name": "GN_B", "modifier_index": 1},
        ],
    })
    automation.apply(add_preview["preview_id"], add_preview["preview_id"])
    move_preview = automation.preview({
        "group_name": "FG_Phase0_Geometry",
        "operations": [{"op": "move_modifier", "object_name": obj.name,
                        "modifier_name": "GN_B", "modifier_index": 0}],
    })
    automation.apply(move_preview["preview_id"], move_preview["preview_id"])
    ensure([mod.name for mod in obj.modifiers] == ["GN_B", "GN_A"], "modifier reorder failed")

    input_preview = automation.preview({
        "group_name": "FG_Phase0_Geometry",
        "operations": [{"op": "set_modifier_input", "object_name": obj.name,
                        "modifier_name": "GN_A", "socket_identifier": amplitude["identifier"],
                        "value": 0.75}],
    })
    automation.apply(input_preview["preview_id"], input_preview["preview_id"])
    input_value = getattr(obj.modifiers["GN_A"].properties.inputs, amplitude["identifier"]).value
    ensure(abs(float(input_value) - 0.75) < 1e-6,
           "modifier input was not written")
    inspected = geometry_nodes.inspect_geometry_node_group("FG_Phase0_Geometry")
    readback = next(item for item in inspected["modifiers"] if item["modifier"] == "GN_A")["inputs"][amplitude["identifier"]]
    ensure(abs(float(readback) - 0.75) < 1e-6, "modifier input was not included in inspection")

    original_apply = automation._apply_tree_operation
    remove_then_fail = automation.preview({
        "group_name": "FG_Phase0_Geometry",
        "operations": [
            {"op": "remove_modifier", "object_name": obj.name, "modifier_name": "GN_A"},
            {"op": "set_modifier_enabled", "object_name": obj.name, "modifier_name": "GN_B",
             "show_viewport": False},
        ],
    })

    def inject_after_remove(tree, op, undo, preview=False, **kwargs):
        if not preview and op["op"] == "set_modifier_enabled":
            raise RuntimeError("injected failure after modifier removal")
        return original_apply(tree, op, undo, preview, **kwargs)

    automation._apply_tree_operation = inject_after_remove
    try:
        automation.apply(remove_then_fail["preview_id"], remove_then_fail["preview_id"])
    except RecipeError as error:
        ensure(error.code == "native_execution_failed", "wrong modifier rollback error")
    else:
        raise AssertionError("modifier rollback failure injection did not occur")
    finally:
        automation._apply_tree_operation = original_apply
    ensure([mod.name for mod in obj.modifiers] == ["GN_B", "GN_A"], "modifier removal rollback lost stack order")
    restored_input = getattr(obj.modifiers["GN_A"].properties.inputs, amplitude["identifier"]).value
    ensure(abs(float(restored_input) - 0.75) < 1e-6, "modifier removal rollback lost its input value")

    remove_preview = automation.preview({
        "group_name": "FG_Phase0_Geometry",
        "operations": [
            {"op": "remove_modifier", "object_name": obj.name, "modifier_name": "GN_B"},
            {"op": "remove_modifier", "object_name": obj.name, "modifier_name": "GN_A"},
        ],
    })
    automation.apply(remove_preview["preview_id"], remove_preview["preview_id"])
    ensure(len(obj.modifiers) == 0 and geometry_nodes.MODIFIER_OWNER_KEY not in obj,
           "owned modifier removal or ownership cleanup failed")
    group_remove = automation.preview({
        "group_name": "FG_Phase0_Geometry", "operations": [{"op": "remove_group"}],
    })
    removed = automation.apply(group_remove["preview_id"], group_remove["preview_id"])
    ensure(removed["group"]["removed"] and bpy.data.node_groups.get("FG_Phase0_Geometry") is None,
           "owned group removal failed")
    ensure(not any(tree.name.startswith("__FORGEMCP_GN_ROLLBACK__") for tree in bpy.data.node_groups),
           "successful group removal left rollback debris")


def test_apply_failure_rolls_back_new_group_and_nodes():
    automation = geometry_nodes.GeometryNodeAutomation()
    request = {
        "group_name": "FG_Phase0_Rollback",
        "operations": [
            {"op": "create_group"},
            {"op": "add_node", "key": "First", "node_type": "NodeGroupInput"},
            {"op": "add_node", "key": "Second", "node_type": "NodeGroupOutput"},
        ],
    }
    preview = automation.preview(request)
    original = automation._apply_tree_operation

    def fail_after_first(tree, op, undo, preview=False):
        if not preview and op.get("key") == "Second":
            raise RuntimeError("injected test failure")
        return original(tree, op, undo, preview)

    automation._apply_tree_operation = fail_after_first
    try:
        automation.apply(preview["preview_id"], preview["preview_id"])
    except RecipeError as error:
        ensure(error.code == "native_execution_failed", "wrong rollback error")
    else:
        raise AssertionError("injected apply failure did not occur")
    ensure(bpy.data.node_groups.get(request["group_name"]) is None, "new group survived rollback")


def test_save_copy_captures_unsaved_memory_without_changing_path():
    with tempfile.TemporaryDirectory(prefix="forgemcp-phase0-") as folder:
        destination = Path(folder) / "unsaved_copy.blend"
        obj = create_mesh_object("FG_Phase0_Unsaved")
        obj["phase0_unsaved_marker"] = "captured"
        automation = CreativeAutomation(Path(folder) / "renders")
        original_path = bpy.data.filepath
        preview = automation.preview({"action": "save_copy", "path": str(destination)})
        saved = automation.apply(preview["preview_id"], preview["preview_id"])
        ensure(saved["state"] == "saved" and saved["captured_in_memory_scene"], "save-copy result incorrect")
        ensure(bpy.data.filepath == original_path and saved["active_file_unchanged"], "active filepath changed")
        ensure(destination.is_file() and destination.read_bytes().startswith(b"BLENDER"), "copy file invalid")
        ensure(saved["reopen_verified"] is False, "save-copy claimed an unrun reopen test")
        probe_code = (
            "import bpy; obj=bpy.data.objects.get('FG_Phase0_Unsaved'); "
            "assert obj and obj.get('phase0_unsaved_marker') == 'captured'; "
            "print('PHASE0_COPY_VERIFIED')"
        )
        reopened = subprocess.run(
            [bpy.app.binary_path, "--background", "--factory-startup", str(destination), "--python-exit-code", "1",
             "--python-expr", probe_code],
            capture_output=True, text=True, timeout=60, check=False,
        )
        ensure(reopened.returncode == 0 and "PHASE0_COPY_VERIFIED" in reopened.stdout,
               f"saved copy did not reopen with unsaved content: {reopened.stderr[-512:]}")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    test_rig_pagination()
    test_character_inspection()
    test_geometry_nodes_preview_apply_and_modifier_order()
    test_apply_failure_rolls_back_new_group_and_nodes()
    test_save_copy_captures_unsaved_memory_without_changing_path()
    print(json.dumps({
        "result": "PASS",
        "blender_version": bpy.app.version_string,
        "checks": [
            "513 bone rig pagination and explicit max limit",
            "2048-bone maximum and final page",
            "scene snapshot accepts rigs above the former 256-bone limit",
            "shape key, driver, action, NLA, visibility and evaluated inspection",
            "Geometry Nodes preview/apply/create/inspect/connect",
            "Geometry Nodes modifier add/input/order",
            "modifier and group removal, rollback, and ownership cleanup",
            "failed recipe rollback",
            "save-copy captures unsaved memory, leaves active filepath unchanged, and reopens with the marker",
        ],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
