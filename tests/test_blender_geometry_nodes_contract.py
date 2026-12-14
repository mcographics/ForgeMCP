import pytest
from pydantic import ValidationError

from server.core.blender_geometry_nodes import (
    BlenderGeometryNodeRecipe,
    GeometryNodeGroupName,
    GeometryNodeGroupPage,
    SetModifierEnabled,
)
from server.core.connections import COMMANDS


def test_geometry_nodes_recipe_is_typed_bounded_and_accepts_integer_coordinates():
    recipe = BlenderGeometryNodeRecipe.model_validate({
        "group_name": "TanyaHairMotion",
        "operations": [
            {"op": "create_group"},
            {"op": "add_node", "key": "Input", "node_type": "NodeGroupInput", "location": [0, 0]},
            {"op": "add_node", "key": "Output", "node_type": "NodeGroupOutput"},
            {"op": "connect", "from_node": "Input", "from_socket": "Geometry",
             "to_node": "Output", "to_socket": "Geometry"},
        ],
    })

    assert recipe.operations[1].location == [0, 0]
    assert recipe.model_dump(exclude_unset=True)["operations"][0] == {"op": "create_group"}
    assert {
        "geometry_node_groups", "geometry_node_group_info", "geometry_nodes_preview",
        "geometry_nodes_apply", "character_info",
    } <= COMMANDS["blender"]


@pytest.mark.parametrize("payload", [
    {"group_name": "G", "operations": [{"op": "add_node", "key": "X", "node_type": "ShaderNodeScript"}]},
    {"group_name": "G", "operations": [{"op": "create_group", "python": "bpy.ops.wm.save_as_mainfile()"}]},
    {"group_name": "G", "operations": [{"op": "set_modifier_enabled", "object_name": "Body",
                                            "modifier_name": "GN"}]},
    {"group_name": "G", "operations": [{"op": "set_modifier_enabled", "object_name": "Body",
                                            "modifier_name": "GN", "show_viewport": None}]},
    {"group_name": "G", "operations": [{"op": "delete_object", "object_name": "Body"}]},
    {"group_name": "G", "operations": [{"op": "add_interface_socket", "name": "x",
                                            "direction": "INPUT", "socket_type": "NodeSocketGeometry",
                                            "description": None}]},
])
def test_geometry_nodes_rejects_unbounded_or_ill_typed_operations(payload):
    with pytest.raises(ValidationError):
        BlenderGeometryNodeRecipe.model_validate(payload)


def test_group_inspection_requests_reject_extra_fields_and_out_of_range_pages():
    assert GeometryNodeGroupPage(group_start=128, group_count=64).group_start == 128
    assert GeometryNodeGroupName(name="TanyaHairMotion").name == "TanyaHairMotion"
    with pytest.raises(ValidationError):
        GeometryNodeGroupPage(group_start=2049)
    with pytest.raises(ValidationError):
        GeometryNodeGroupPage(group_count=129)
    with pytest.raises(ValidationError):
        GeometryNodeGroupName(name="TanyaHairMotion", expression="bpy.data")


def test_modifier_enable_contract_requires_a_real_boolean_flag():
    assert SetModifierEnabled(
        op="set_modifier_enabled", object_name="Body", modifier_name="GN", show_viewport=False,
    ).show_viewport is False
    with pytest.raises(ValidationError):
        SetModifierEnabled(
            op="set_modifier_enabled", object_name="Body", modifier_name="GN", show_viewport=None,
        )
