# SPDX-License-Identifier: MIT
"""Strict outer contracts for bounded Geometry Nodes inspection and recipes."""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class GeometryNodesModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


NodeType = Literal[
    "NodeGroupInput", "NodeGroupOutput",
    "GeometryNodeMeshToPoints", "GeometryNodeDistributePointsOnFaces",
    "GeometryNodeInstanceOnPoints", "GeometryNodeMeshIcoSphere",
    "GeometryNodeSetMaterial", "GeometryNodeSetPosition", "GeometryNodeSetPointRadius",
    "GeometryNodeDeleteGeometry", "GeometryNodeJoinGeometry", "GeometryNodeSwitch",
    "GeometryNodeIndexSwitch", "GeometryNodeMeshToCurve", "GeometryNodeCurveToMesh",
    "GeometryNodeCurvePrimitiveCircle", "GeometryNodeInputPosition", "GeometryNodeInputNormal",
    "GeometryNodeInputIndex", "GeometryNodeInputID", "FunctionNodeRandomValue",
    "ShaderNodeTexNoise", "GeometryNodeInputSceneTime", "ShaderNodeMath",
    "ShaderNodeVectorMath", "ShaderNodeMapRange", "FunctionNodeCompare",
    "FunctionNodeBooleanMath", "ShaderNodeSeparateXYZ", "ShaderNodeCombineXYZ",
    "GeometryNodeStoreNamedAttribute", "GeometryNodeInputNamedAttribute",
    "GeometryNodeCaptureAttribute", "GeometryNodeObjectInfo", "GeometryNodeSubdivideMesh",
]
SocketType = Literal[
    "NodeSocketGeometry", "NodeSocketFloat", "NodeSocketInt", "NodeSocketBool",
    "NodeSocketVector", "NodeSocketColor", "NodeSocketString", "NodeSocketObject",
    "NodeSocketMaterial", "NodeSocketCollection",
]
FiniteCoordinate = (
    Annotated[int, Field(strict=True, ge=-100000, le=100000)]
    | Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-100000, le=100000)]
)


class CreateGroup(GeometryNodesModel):
    op: Literal["create_group"]


class AddNode(GeometryNodesModel):
    op: Literal["add_node"]
    key: Annotated[str, Field(min_length=1, max_length=64)]
    node_type: NodeType
    location: Annotated[list[FiniteCoordinate], Field(min_length=2, max_length=2)] = [0.0, 0.0]
    properties: Annotated[dict[str, JsonValue], Field(max_length=32)] = Field(default_factory=dict)
    socket_defaults: Annotated[dict[str, JsonValue], Field(max_length=32)] = Field(default_factory=dict)


class SetNodeProperties(GeometryNodesModel):
    op: Literal["set_node_properties"]
    node: Annotated[str, Field(min_length=1, max_length=64)]
    properties: Annotated[dict[str, JsonValue], Field(min_length=1, max_length=32)]


class SetSocketDefault(GeometryNodesModel):
    op: Literal["set_socket_default"]
    node: Annotated[str, Field(min_length=1, max_length=64)]
    socket: Annotated[str, Field(min_length=1, max_length=128)]
    value: JsonValue


class AddInterfaceSocket(GeometryNodesModel):
    op: Literal["add_interface_socket"]
    name: Annotated[str, Field(min_length=1, max_length=64)]
    direction: Literal["INPUT", "OUTPUT"]
    socket_type: SocketType
    description: Annotated[str, Field(max_length=512)] | None = None
    default_value: JsonValue | None = None

    @model_validator(mode="after")
    def reject_null_description(self):
        if "description" in self.model_fields_set and self.description is None:
            raise ValueError("description must be omitted or a string")
        return self


class SetInterfaceSocket(GeometryNodesModel):
    op: Literal["set_interface_socket"]
    identifier: Annotated[str, Field(min_length=1, max_length=128)]
    properties: Annotated[dict[str, JsonValue], Field(min_length=1, max_length=8)]


class Connect(GeometryNodesModel):
    op: Literal["connect"]
    from_node: Annotated[str, Field(min_length=1, max_length=64)]
    from_socket: Annotated[str, Field(min_length=1, max_length=128)]
    to_node: Annotated[str, Field(min_length=1, max_length=64)]
    to_socket: Annotated[str, Field(min_length=1, max_length=128)]


class Disconnect(GeometryNodesModel):
    op: Literal["disconnect"]
    from_node: Annotated[str, Field(min_length=1, max_length=64)]
    from_socket: Annotated[str, Field(min_length=1, max_length=128)]
    to_node: Annotated[str, Field(min_length=1, max_length=64)]
    to_socket: Annotated[str, Field(min_length=1, max_length=128)]


class AssignMaterial(GeometryNodesModel):
    op: Literal["assign_material"]
    node: Annotated[str, Field(min_length=1, max_length=64)]
    material_name: Annotated[str, Field(min_length=1, max_length=128)]


class AddModifier(GeometryNodesModel):
    op: Literal["add_modifier"]
    object_name: Annotated[str, Field(min_length=1, max_length=256)]
    modifier_name: Annotated[str, Field(min_length=1, max_length=64)]
    modifier_index: Annotated[int, Field(strict=True, ge=0, le=1024)] | None = None


class MoveModifier(GeometryNodesModel):
    op: Literal["move_modifier"]
    object_name: Annotated[str, Field(min_length=1, max_length=256)]
    modifier_name: Annotated[str, Field(min_length=1, max_length=64)]
    modifier_index: Annotated[int, Field(strict=True, ge=0, le=1024)]


class SetModifierInput(GeometryNodesModel):
    op: Literal["set_modifier_input"]
    object_name: Annotated[str, Field(min_length=1, max_length=256)]
    modifier_name: Annotated[str, Field(min_length=1, max_length=64)]
    socket_identifier: Annotated[str, Field(min_length=1, max_length=128)]
    value: JsonValue


class SetModifierEnabled(GeometryNodesModel):
    op: Literal["set_modifier_enabled"]
    object_name: Annotated[str, Field(min_length=1, max_length=256)]
    modifier_name: Annotated[str, Field(min_length=1, max_length=64)]
    show_viewport: bool | None = None
    show_render: bool | None = None

    @model_validator(mode="after")
    def require_flag(self):
        if self.show_viewport is None and self.show_render is None:
            raise ValueError("At least one modifier enable flag is required")
        if any(name in self.model_fields_set and getattr(self, name) is None
               for name in ("show_viewport", "show_render")):
            raise ValueError("Modifier enable flags must be omitted or booleans")
        return self


class RemoveModifier(GeometryNodesModel):
    op: Literal["remove_modifier"]
    object_name: Annotated[str, Field(min_length=1, max_length=256)]
    modifier_name: Annotated[str, Field(min_length=1, max_length=64)]


class RemoveGroup(GeometryNodesModel):
    op: Literal["remove_group"]


GeometryNodeOperation = Annotated[
    Union[
        CreateGroup, AddNode, SetNodeProperties, SetSocketDefault, AddInterfaceSocket,
        SetInterfaceSocket, Connect, Disconnect, AssignMaterial, AddModifier, MoveModifier,
        SetModifierInput, SetModifierEnabled, RemoveModifier, RemoveGroup,
    ],
    Field(discriminator="op"),
]


class BlenderGeometryNodeRecipe(GeometryNodesModel):
    group_name: Annotated[str, Field(min_length=1, max_length=128)]
    operations: Annotated[list[GeometryNodeOperation], Field(min_length=1, max_length=128)]


class GeometryNodeGroupPage(GeometryNodesModel):
    group_start: Annotated[int, Field(strict=True, ge=0, le=2048)] = 0
    group_count: Annotated[int, Field(strict=True, ge=1, le=128)] = 64


class GeometryNodeGroupName(GeometryNodesModel):
    name: Annotated[str, Field(min_length=1, max_length=128)]
    modifier_start: Annotated[int, Field(strict=True, ge=0, le=8192)] = 0
    modifier_count: Annotated[int, Field(strict=True, ge=1, le=128)] = 128
