# SPDX-License-Identifier: MIT
"""Bounded, previewed Geometry Nodes inspection and authoring."""

import hashlib
import json
import math
import secrets
import time

import bpy

from .automation import RecipeError

MAX_GROUPS = 2_048
MAX_GROUP_PAGE = 128
MAX_NODES = 128
MAX_LINKS = 256
MAX_NODE_SOCKETS = 2_048
MAX_INTERFACE_SOCKETS = 64
MAX_GROUP_REFERENCES = 8_192
MAX_GROUP_REFERENCE_OBJECTS = 20_000
MAX_GROUP_REFERENCE_SCAN = 50_000
MAX_GROUP_REFERENCE_PAGE = 128
MAX_OPERATIONS = 128
MAX_PENDING_PREVIEWS = 32
PREVIEW_TTL_SECONDS = 300
OWNER_KEY = "forgemcp_geometry_nodes_owned"
MODIFIER_OWNER_KEY = "forgemcp_owned_geometry_nodes_modifiers"

SUPPORTED_NODES = frozenset({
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
})

SOCKET_TYPES = frozenset({
    "NodeSocketGeometry", "NodeSocketFloat", "NodeSocketInt", "NodeSocketBool",
    "NodeSocketVector", "NodeSocketColor", "NodeSocketString", "NodeSocketObject",
    "NodeSocketMaterial", "NodeSocketCollection",
})

_PROPERTY_BLOCKLIST = frozenset({
    "rna_type", "name", "bl_idname", "node_tree", "id_data", "inputs", "outputs",
    "internal_links", "parent", "type", "dimensions", "location_absolute",
})
_NODE_INTERFACE_PROPERTIES = frozenset({
    "description", "default_value", "min_value", "max_value", "subtype",
    "attribute_domain", "force_non_field",
})


def _fail(code, message):
    raise RecipeError(code, message)


def _bounded_name(value, label, maximum=128):
    if not isinstance(value, str) or not value or len(value) > maximum or "\x00" in value:
        _fail("invalid_arguments", f"{label} must be a non-empty string of at most {maximum} characters.")
    return value


def _json_value(value, label="value", depth=0):
    if depth > 8:
        _fail("invalid_arguments", f"{label} is nested too deeply.")
    if value is None or type(value) in (bool, int, str):
        if isinstance(value, str) and len(value) > 1024:
            _fail("invalid_arguments", f"{label} string exceeds 1024 characters.")
        return
    if type(value) is float:
        if not math.isfinite(value):
            _fail("invalid_arguments", f"{label} must contain only finite numbers.")
        return
    if isinstance(value, list) and len(value) <= 64:
        for item in value:
            _json_value(item, label, depth + 1)
        return
    _fail("invalid_arguments", f"{label} must be a bounded JSON scalar or array.")


def _plain(value):
    if value is None or type(value) in (bool, int, float, str):
        return value
    if hasattr(value, "name") and hasattr(value, "bl_rna"):
        return value.name
    try:
        if len(value) <= 16:
            return [_plain(item) for item in value]
    except (TypeError, AttributeError):
        pass
    return None


def _property_value(prop, value, label):
    _json_value(value, label)
    if prop.is_readonly or prop.identifier in _PROPERTY_BLOCKLIST:
        _fail("property_not_editable", f"{label} is read-only or outside the Geometry Nodes edit policy.")
    if prop.type == "ENUM":
        if not isinstance(value, str):
            _fail("invalid_property_value", f"{label} requires an enum identifier.")
        options = {item.identifier for item in prop.enum_items}
        if value not in options:
            _fail("invalid_property_value", f"{label} is not available in this Blender version.")
        return value
    if prop.type == "BOOLEAN":
        if type(value) is not bool:
            _fail("invalid_property_value", f"{label} requires a boolean.")
        return value
    if getattr(prop, "array_length", 0):
        length = prop.array_length
        if length > 16 or not isinstance(value, list) or len(value) != length:
            _fail("invalid_property_value", f"{label} requires an array of {length} values.")
        if prop.type not in {"INT", "FLOAT"}:
            _fail("unsupported_property", f"{label} has an unsupported array element type.")
        if any(type(item) not in ((int, float) if prop.type == "FLOAT" else (int,)) for item in value):
            _fail("invalid_property_value", f"{label} contains an invalid array item.")
        if prop.type == "FLOAT" and any(not math.isfinite(item) for item in value):
            _fail("invalid_property_value", f"{label} must contain finite values.")
        return value
    if prop.type in {"INT", "FLOAT"}:
        numeric_types = (int, float) if prop.type == "FLOAT" else (int,)
        if type(value) not in numeric_types or (prop.type == "INT" and type(value) is bool):
            _fail("invalid_property_value", f"{label} requires a {prop.type.lower()} value.")
        if prop.type == "FLOAT" and not math.isfinite(value):
            _fail("invalid_property_value", f"{label} must be finite.")
        if hasattr(prop, "hard_min") and value < prop.hard_min:
            _fail("invalid_property_value", f"{label} is below the supported minimum.")
        if hasattr(prop, "hard_max") and value > prop.hard_max:
            _fail("invalid_property_value", f"{label} is above the supported maximum.")
        return value
    if prop.type == "STRING":
        if not isinstance(value, str) or len(value) > 1024 or "\x00" in value:
            _fail("invalid_property_value", f"{label} requires a bounded string.")
        return value
    _fail("unsupported_property", f"{label} is not a supported scalar or small numeric array property.")


def _find_socket(sockets, identifier):
    exact = [socket for socket in sockets if socket.identifier == identifier]
    if not exact:
        exact = [socket for socket in sockets if socket.name == identifier]
    if len(exact) != 1:
        _fail("socket_not_found", "Use one exact socket identifier or unique socket name from inspection.")
    return exact[0]


def _resolve_datablock(socket, value):
    if socket.type not in {"OBJECT", "MATERIAL", "COLLECTION"}:
        return value
    if value is None:
        return None
    if not isinstance(value, str):
        _fail("invalid_property_value", "Datablock sockets require an exact object/material/collection name.")
    collection = {
        "OBJECT": bpy.data.objects,
        "MATERIAL": bpy.data.materials,
        "COLLECTION": bpy.data.collections,
    }[socket.type]
    result = collection.get(value)
    if result is None:
        _fail("datablock_not_found", f"Named {socket.type.lower()} datablock was not found.")
    return result


def _socket_default(socket, value, label):
    if not hasattr(socket, "default_value"):
        _fail("socket_not_editable", f"{label} has no editable default value.")
    if socket.type in {"OBJECT", "MATERIAL", "COLLECTION"}:
        return _resolve_datablock(socket, value)
    if socket.type == "BOOLEAN":
        if type(value) is not bool:
            _fail("invalid_property_value", f"{label} requires a boolean.")
        return value
    if socket.type == "INT":
        if type(value) is not int:
            _fail("invalid_property_value", f"{label} requires an integer.")
        return value
    if socket.type == "VALUE":
        if type(value) not in (int, float) or not math.isfinite(value):
            _fail("invalid_property_value", f"{label} requires a finite number.")
        return float(value)
    if socket.type in {"VECTOR", "RGBA", "ROTATION"}:
        size = len(socket.default_value)
        if not isinstance(value, list) or len(value) != size or any(
            type(item) not in (int, float) or not math.isfinite(item) for item in value
        ):
            _fail("invalid_property_value", f"{label} requires {size} finite numeric values.")
        return value
    if socket.type == "STRING":
        if not isinstance(value, str) or len(value) > 1024 or "\x00" in value:
            _fail("invalid_property_value", f"{label} requires a bounded string.")
        return value
    _fail("unsupported_socket", f"{label} has unsupported socket type {socket.type}.")


def _interface_socket_default(socket, value, label):
    socket_type = socket.socket_type
    if not hasattr(socket, "default_value"):
        _fail("socket_not_editable", f"{label} has no editable default value.")
    if socket_type in {"NodeSocketObject", "NodeSocketMaterial", "NodeSocketCollection"}:
        collection = {
            "NodeSocketObject": bpy.data.objects,
            "NodeSocketMaterial": bpy.data.materials,
            "NodeSocketCollection": bpy.data.collections,
        }[socket_type]
        if value is None:
            return None
        if not isinstance(value, str):
            _fail("invalid_property_value", f"{label} requires an exact datablock name.")
        datablock = collection.get(value)
        if datablock is None:
            _fail("datablock_not_found", f"Named {socket_type} datablock was not found.")
        return datablock
    if socket_type == "NodeSocketBool":
        if type(value) is not bool:
            _fail("invalid_property_value", f"{label} requires a boolean.")
        return value
    if socket_type == "NodeSocketInt":
        if type(value) is not int:
            _fail("invalid_property_value", f"{label} requires an integer.")
        return value
    if socket_type == "NodeSocketFloat":
        if type(value) not in (int, float) or not math.isfinite(value):
            _fail("invalid_property_value", f"{label} requires a finite number.")
        low, high = getattr(socket, "min_value", -math.inf), getattr(socket, "max_value", math.inf)
        if value < low or value > high:
            _fail("invalid_property_value", f"{label} is outside the group socket's declared range.")
        return float(value)
    if socket_type in {"NodeSocketVector", "NodeSocketColor"}:
        size = 3 if socket_type == "NodeSocketVector" else 4
        if (not isinstance(value, list) or len(value) != size
                or any(type(item) not in (int, float) or not math.isfinite(item) for item in value)):
            _fail("invalid_property_value", f"{label} requires {size} finite numeric values.")
        return value
    if socket_type == "NodeSocketString":
        if not isinstance(value, str) or len(value) > 1024 or "\x00" in value:
            _fail("invalid_property_value", f"{label} requires a bounded string.")
        return value
    _fail("unsupported_socket", f"{label} has unsupported group socket type {socket_type}.")


def _interface_sockets(tree):
    return [item for item in tree.interface.items_tree if getattr(item, "item_type", "") == "SOCKET"]


def _interface_socket(tree, identifier):
    found = [item for item in _interface_sockets(tree) if item.identifier == identifier]
    if not found:
        found = [item for item in _interface_sockets(tree) if item.name == identifier]
    if len(found) != 1:
        _fail("socket_not_found", "Use one exact group-interface socket identifier or unique name.")
    return found[0]


def _node(tree, key):
    value = tree.nodes.get(key)
    if value is None:
        _fail("node_not_found", "A named node in the Geometry Nodes group was not found.")
    return value


def _node_properties(node):
    values = {}
    for prop in node.bl_rna.properties:
        if prop.identifier in _PROPERTY_BLOCKLIST or prop.is_readonly or prop.identifier == "rna_type":
            continue
        if prop.type in {"BOOLEAN", "ENUM", "INT", "FLOAT", "STRING"}:
            try:
                values[prop.identifier] = _plain(getattr(node, prop.identifier))
            except (AttributeError, TypeError, ValueError, RuntimeError):
                continue
    return values


def _socket_info(socket):
    value = None
    if hasattr(socket, "default_value"):
        value = _plain(socket.default_value)
    return {
        "name": socket.name,
        "identifier": socket.identifier,
        "type": socket.type,
        "socket_type": getattr(socket, "bl_idname", ""),
        "enabled": bool(getattr(socket, "enabled", True)),
        "linked": bool(getattr(socket, "is_linked", False)),
        "default_value": value,
    }


def _tree_signature(tree):
    if tree is None:
        return None
    if len(tree.nodes) > MAX_NODES or len(tree.links) > MAX_LINKS:
        _fail("operation_too_large", "Geometry Node group exceeds the bounded node/link inspection limit.")
    if len(_interface_sockets(tree)) > MAX_INTERFACE_SOCKETS:
        _fail("operation_too_large", "Geometry Node group exceeds the bounded interface socket inspection limit.")
    socket_total = sum(len(node.inputs) + len(node.outputs) for node in tree.nodes)
    if socket_total > MAX_NODE_SOCKETS:
        _fail("operation_too_large", "Geometry Node group exceeds the bounded node socket inspection limit.")
    payload = {
        "identity": tree.as_pointer(),
        "name": tree.name,
        "nodes": [
            {
                "name": node.name,
                "type": node.bl_idname,
                "properties": _node_properties(node),
                "inputs": [_socket_info(socket) for socket in node.inputs],
                "outputs": [_socket_info(socket) for socket in node.outputs],
            }
            for node in tree.nodes
        ],
        "links": [
            [link.from_node.name, link.from_socket.identifier, link.to_node.name, link.to_socket.identifier]
            for link in tree.links
        ],
        "interface": [
            [item.identifier, item.name, item.in_out, item.socket_type,
             _plain(getattr(item, "default_value", None)), getattr(item, "description", "")]
            for item in _interface_sockets(tree)
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()


def _group_references(tree):
    objects = bpy.data.objects
    if len(objects) > MAX_GROUP_REFERENCE_OBJECTS:
        _fail("operation_too_large", f"Group-use inspection is limited to {MAX_GROUP_REFERENCE_OBJECTS} objects.")
    references = []
    scanned = 0
    for obj in objects:
        for index, mod in enumerate(obj.modifiers):
            scanned += 1
            if scanned > MAX_GROUP_REFERENCE_SCAN:
                _fail("operation_too_large", f"Group-use inspection is limited to {MAX_GROUP_REFERENCE_SCAN} modifiers.")
            if mod.type == "NODES" and mod.node_group == tree:
                references.append({
                    "object": obj.name,
                    "modifier": mod.name,
                    "index": index,
                    "show_viewport": bool(mod.show_viewport),
                    "show_render": bool(mod.show_render),
                    "owned_by_forgemcp": _modifier_is_owned(obj, mod),
                    "inputs": _modifier_input_snapshot(mod, tree, plain=True),
                })
                if len(references) > MAX_GROUP_REFERENCES:
                    _fail("operation_too_large", f"Group-use inspection is limited to {MAX_GROUP_REFERENCES} modifiers per group.")
    return references


def _group_info(tree, modifier_start=0, modifier_count=MAX_GROUP_REFERENCE_PAGE):
    if tree.bl_idname != "GeometryNodeTree":
        _fail("not_geometry_nodes", "Named node group is not a Geometry Nodes tree.")
    if len(tree.nodes) > MAX_NODES or len(tree.links) > MAX_LINKS:
        _fail("operation_too_large", "Geometry Node group exceeds the bounded inspection limit.")
    if len(_interface_sockets(tree)) > MAX_INTERFACE_SOCKETS:
        _fail("operation_too_large", "Geometry Node group exceeds the 64-socket interface inspection bound.")
    socket_total = sum(len(node.inputs) + len(node.outputs) for node in tree.nodes)
    if socket_total > MAX_NODE_SOCKETS:
        _fail("operation_too_large", "Geometry Node group exceeds the bounded node socket inspection limit.")
    nodes = []
    for node in tree.nodes:
        nodes.append({
            "name": node.name,
            "type": node.bl_idname,
            "label": node.label,
            "location": [float(node.location.x), float(node.location.y)],
            "properties": _node_properties(node),
            "inputs": [_socket_info(socket) for socket in node.inputs],
            "outputs": [_socket_info(socket) for socket in node.outputs],
        })
    links = [
        {"from_node": link.from_node.name, "from_socket": link.from_socket.identifier,
         "to_node": link.to_node.name, "to_socket": link.to_socket.identifier}
        for link in tree.links
    ]
    sockets = [
        {"name": item.name, "identifier": item.identifier, "direction": item.in_out,
         "socket_type": item.socket_type, "description": getattr(item, "description", ""),
         "default_value": _plain(getattr(item, "default_value", None))}
        for item in _interface_sockets(tree)
    ]
    if (type(modifier_start) is not int or modifier_start < 0
            or type(modifier_count) is not int or not 1 <= modifier_count <= MAX_GROUP_REFERENCE_PAGE):
        _fail("invalid_arguments", "Use a non-negative modifier offset and a page size from 1 to 128.")
    references = _group_references(tree)
    if modifier_start > len(references):
        _fail("invalid_arguments", "modifier_start must not exceed the group-user total.")
    modifiers = references[modifier_start:modifier_start + modifier_count]
    next_modifier = modifier_start + len(modifiers) if modifier_start + len(modifiers) < len(references) else None
    return {
        "name": tree.name,
        "node_count": len(nodes),
        "link_count": len(links),
        "owned_by_forgemcp": bool(tree.get(OWNER_KEY, False)),
        "users": tree.users,
        "interface": sockets,
        "nodes": nodes,
        "links": links,
        "modifiers": modifiers,
        "modifier_total": len(references),
        "modifier_start": modifier_start,
        "modifiers_truncated": next_modifier is not None,
        "next_modifier_start": next_modifier,
        "library_linked": bool(tree.library),
    }


def list_geometry_node_groups(group_start=0, group_count=64):
    if (type(group_start) is not int or group_start < 0 or type(group_count) is not int
            or not 1 <= group_count <= MAX_GROUP_PAGE or group_start > MAX_GROUPS):
        _fail("invalid_arguments", "Use a non-negative offset and a page size from 1 to 128.")
    groups = sorted(
        (tree for tree in bpy.data.node_groups if tree.bl_idname == "GeometryNodeTree"),
        key=lambda tree: tree.name.casefold(),
    )
    if len(groups) > MAX_GROUPS:
        _fail("operation_too_large", f"Geometry Node inventory exceeds {MAX_GROUPS} groups.")
    page = groups[group_start : group_start + group_count]
    entries = [{
        "name": tree.name,
        "nodes": len(tree.nodes),
        "links": len(tree.links),
        "users": tree.users,
        "owned_by_forgemcp": bool(tree.get(OWNER_KEY, False)),
        "library_linked": bool(tree.library),
    } for tree in page]
    next_start = group_start + len(page) if group_start + len(page) < len(groups) else None
    return {"group_total": len(groups), "group_start": group_start, "groups": entries,
            "truncated": next_start is not None, "next_group_start": next_start}


def inspect_geometry_node_group(name, modifier_start=0, modifier_count=MAX_GROUP_REFERENCE_PAGE):
    _bounded_name(name, "group name")
    tree = bpy.data.node_groups.get(name)
    if tree is None:
        _fail("group_not_found", "Named node group was not found.")
    return _group_info(tree, modifier_start, modifier_count)


def _target_object(name):
    _bounded_name(name, "object name")
    scene = bpy.context.scene
    obj = scene.objects.get(name) if scene else None
    if obj is None:
        _fail("object_not_found", "Named object was not found in the active scene.")
    if obj.library or obj.is_library_indirect:
        _fail("unsupported_source", "Linked objects are not editable through Geometry Nodes recipes.")
    return obj


def _owned_modifier_names(obj):
    raw = obj.get(MODIFIER_OWNER_KEY, "[]")
    if not isinstance(raw, str) or len(raw) > 16_384:
        _fail("invalid_scene_data", "Geometry Nodes ownership metadata is malformed.")
    try:
        names = json.loads(raw)
    except (TypeError, ValueError):
        _fail("invalid_scene_data", "Geometry Nodes ownership metadata is malformed.")
    if (not isinstance(names, list) or len(names) > 256
            or any(not isinstance(name, str) or not name or len(name) > 64 for name in names)
            or len(set(names)) != len(names)):
        _fail("invalid_scene_data", "Geometry Nodes ownership metadata is malformed.")
    return set(names)


def _modifier_is_owned(obj, modifier):
    return modifier.name in _owned_modifier_names(obj)


def _modifier_owner_marker(obj):
    return MODIFIER_OWNER_KEY in obj, obj.get(MODIFIER_OWNER_KEY)


def _restore_modifier_owner_marker(obj, marker):
    existed, previous = marker
    if existed:
        obj[MODIFIER_OWNER_KEY] = previous
    elif MODIFIER_OWNER_KEY in obj:
        del obj[MODIFIER_OWNER_KEY]


def _mark_modifier_owned(obj, name, owned):
    names = _owned_modifier_names(obj)
    if owned:
        names.add(name)
    else:
        names.discard(name)
    if names:
        obj[MODIFIER_OWNER_KEY] = json.dumps(sorted(names), separators=(",", ":"))
    elif MODIFIER_OWNER_KEY in obj:
        del obj[MODIFIER_OWNER_KEY]


def _find_modifier(obj, name):
    _bounded_name(name, "modifier name")
    mod = obj.modifiers.get(name)
    if mod is None:
        _fail("modifier_not_found", "Named modifier was not found on the object.")
    return mod


def _node_property(node, identifier, value):
    prop = node.bl_rna.properties.get(identifier)
    if prop is None:
        _fail("property_not_found", "Named property is not available on this node in the installed Blender version.")
    return _property_value(prop, value, f"node property {identifier}")


def _interface_property(item, identifier, value):
    if identifier not in _NODE_INTERFACE_PROPERTIES:
        _fail("unsupported_property", "Only bounded group-interface socket properties are supported.")
    prop = item.bl_rna.properties.get(identifier)
    if prop is None:
        _fail("property_not_found", "Group socket property is not available in this Blender version.")
    if identifier == "default_value":
        return _interface_socket_default(item, value, "group socket default")
    return _property_value(prop, value, f"group socket property {identifier}")


def _create_interface_socket(tree, op):
    if len(_interface_sockets(tree)) >= MAX_INTERFACE_SOCKETS:
        _fail("operation_too_large", "Geometry Node groups support at most 64 interface sockets.")
    socket_type = op.get("socket_type")
    if socket_type not in SOCKET_TYPES:
        _fail("unsupported_socket", "Group socket type is not in the supported allowlist.")
    socket = tree.interface.new_socket(name=op["name"], in_out=op["direction"], socket_type=socket_type)
    return socket


def _configure_interface_socket(socket, op):
    if "description" in op:
        socket.description = op["description"]
    if "default_value" in op:
        if not hasattr(socket, "default_value"):
            _fail("socket_not_editable", "This group socket type has no default value.")
        value = _interface_socket_default(socket, op["default_value"], "group socket default")
        socket.default_value = value
    return socket


def _link(tree, op):
    from_node = _node(tree, op["from_node"])
    to_node = _node(tree, op["to_node"])
    output = _find_socket(from_node.outputs, op["from_socket"])
    input_socket = _find_socket(to_node.inputs, op["to_socket"])
    return output, input_socket


def _modifier_socket(tree, identifier):
    return _interface_socket(tree, identifier)


def _modifier_value(mod, socket, value):
    if socket.socket_type not in SOCKET_TYPES:
        _fail("unsupported_socket", "Modifier input socket type is not supported.")
    if socket.socket_type in {"NodeSocketObject", "NodeSocketMaterial", "NodeSocketCollection"}:
        collection = {
            "NodeSocketObject": bpy.data.objects,
            "NodeSocketMaterial": bpy.data.materials,
            "NodeSocketCollection": bpy.data.collections,
        }[socket.socket_type]
        if value is not None and (not isinstance(value, str) or collection.get(value) is None):
            _fail("datablock_not_found", "Modifier input requires an exact existing datablock name.")
        return collection.get(value) if value is not None else None
    scalar_rules = {
        "NodeSocketBool": lambda item: type(item) is bool,
        "NodeSocketInt": lambda item: type(item) is int,
        "NodeSocketFloat": lambda item: type(item) in (int, float) and math.isfinite(item),
        "NodeSocketString": lambda item: isinstance(item, str) and len(item) <= 1024 and "\x00" not in item,
    }
    if socket.socket_type in scalar_rules:
        if not scalar_rules[socket.socket_type](value):
            _fail("invalid_property_value", f"Modifier socket requires a valid {socket.socket_type} value.")
        return float(value) if socket.socket_type == "NodeSocketFloat" else value
    vector_size = {"NodeSocketVector": 3, "NodeSocketColor": 4}.get(socket.socket_type)
    if vector_size is not None:
        if (not isinstance(value, list) or len(value) != vector_size
                or any(type(item) not in (int, float) or not math.isfinite(item) for item in value)):
            _fail("invalid_property_value", f"Modifier socket requires {vector_size} finite numeric values.")
        return value
    if socket.socket_type in {"NodeSocketGeometry", "NodeSocketCollection"}:
        _fail("unsupported_socket", "Geometry and collection modifier inputs cannot be assigned through this operation.")
    _json_value(value, "modifier input")
    return value


def _modifier_input_property(mod, identifier):
    interface = getattr(mod, "properties", None)
    inputs = getattr(interface, "inputs", None) if interface is not None else None
    if inputs is None:
        return None
    prop = getattr(inputs, identifier, None)
    return prop if prop is not None and hasattr(prop, "value") else None


def _modifier_input_read(mod, identifier):
    prop = _modifier_input_property(mod, identifier)
    if prop is not None:
        return True, prop, prop.value
    try:
        exists = identifier in mod
        return exists, None, mod.get(identifier)
    except (AttributeError, TypeError):
        _fail("unsupported_modifier", "This Blender version does not expose Geometry Nodes modifier inputs.")


def _modifier_input_write(mod, identifier, value, prop=None):
    target = prop if prop is not None else _modifier_input_property(mod, identifier)
    if target is not None:
        target.value = value
        return
    try:
        mod[identifier] = value
    except (AttributeError, TypeError, ValueError) as exc:
        _fail("unsupported_modifier", f"Geometry Nodes modifier input cannot be assigned: {str(exc)[:128]}")


def _modifier_input_snapshot(mod, tree, *, plain=False):
    result = {}
    for socket in _interface_sockets(tree):
        if socket.in_out != "INPUT":
            continue
        prop = _modifier_input_property(mod, socket.identifier)
        if prop is not None:
            value = prop.value
            if isinstance(value, (list, tuple)):
                value = list(value)
            result[socket.identifier] = _plain(value) if plain else value
        else:
            try:
                if socket.identifier in mod:
                    value = mod[socket.identifier]
                    value = list(value) if isinstance(value, (list, tuple)) else value
                    result[socket.identifier] = _plain(value) if plain else value
            except (AttributeError, TypeError):
                continue
    return result


def _target_fingerprint(group_name, target_names):
    scene = bpy.context.scene
    objects = []
    for name in sorted(set(target_names)):
        obj = _target_object(name)
        objects.append({
            "name": obj.name,
            "identity": obj.as_pointer(),
            "data_identity": obj.data.as_pointer() if obj.data else None,
            "modifiers": [[mod.name, mod.type, mod.as_pointer(), mod.show_viewport, mod.show_render,
                           mod.node_group.as_pointer() if mod.type == "NODES" and mod.node_group else None,
                           _modifier_input_snapshot(mod, mod.node_group, plain=True)
                           if mod.type == "NODES" and mod.node_group else None]
                          for mod in obj.modifiers],
            "owned_geometry_nodes_modifiers": obj.get(MODIFIER_OWNER_KEY, "[]"),
        })
    tree = bpy.data.node_groups.get(group_name)
    references = _group_references(tree) if tree else []
    reference_digest = hashlib.sha256(
        json.dumps(references, sort_keys=True, allow_nan=False).encode("utf-8")
    ).hexdigest()
    return hashlib.sha256(json.dumps({
        "scene": scene.as_pointer() if scene else None,
        "scene_name": scene.name if scene else None,
        "active_file": bpy.data.filepath,
        "group": _tree_signature(tree) if tree else None,
        "group_users": tree.users if tree else 0,
        "group_reference_count": len(references),
        "group_reference_digest": reference_digest,
        "objects": objects,
    }, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()


def _validate_operation_shape(op):
    if not isinstance(op, dict) or not isinstance(op.get("op"), str):
        _fail("invalid_arguments", "Each Geometry Nodes operation requires an exact op identifier.")
    shapes = {
        "create_group": {"op"},
        "add_node": {"op", "key", "node_type", "location", "properties", "socket_defaults"},
        "set_node_properties": {"op", "node", "properties"},
        "set_socket_default": {"op", "node", "socket", "value"},
        "add_interface_socket": {"op", "name", "direction", "socket_type", "description", "default_value"},
        "set_interface_socket": {"op", "identifier", "properties"},
        "connect": {"op", "from_node", "from_socket", "to_node", "to_socket"},
        "disconnect": {"op", "from_node", "from_socket", "to_node", "to_socket"},
        "assign_material": {"op", "node", "material_name"},
        "add_modifier": {"op", "object_name", "modifier_name", "modifier_index"},
        "move_modifier": {"op", "object_name", "modifier_name", "modifier_index"},
        "set_modifier_input": {"op", "object_name", "modifier_name", "socket_identifier", "value"},
        "set_modifier_enabled": {"op", "object_name", "modifier_name", "show_viewport", "show_render"},
        "remove_modifier": {"op", "object_name", "modifier_name"},
        "remove_group": {"op"},
    }
    allowed = shapes.get(op["op"])
    if allowed is None or set(op) - allowed or "op" not in op:
        _fail("invalid_arguments", "Unknown Geometry Nodes operation or unexpected fields.")
    return op


class GeometryNodeAutomation:
    def __init__(self):
        self.previews = {}
        self._removed_group_backup = None

    def _validate(self, request):
        if not isinstance(request, dict) or set(request) != {"group_name", "operations"}:
            _fail("invalid_arguments", "Expected only group_name and bounded operations.")
        group_name = _bounded_name(request["group_name"], "group name")
        operations = request["operations"]
        if not isinstance(operations, list) or not 1 <= len(operations) <= MAX_OPERATIONS:
            _fail("invalid_arguments", "Use 1 to 128 Geometry Nodes operations per transaction.")
        ops = [_validate_operation_shape(op) for op in operations]
        creates = [i for i, op in enumerate(ops) if op["op"] == "create_group"]
        removes = [i for i, op in enumerate(ops) if op["op"] == "remove_group"]
        tree = bpy.data.node_groups.get(group_name)
        if len(creates) > 1 or (creates and creates[0] != 0):
            _fail("invalid_arguments", "create_group must appear once as the first operation.")
        if creates and tree is not None:
            _fail("name_conflict", "Geometry Nodes group already exists; choose an unused exact name.")
        if not creates and tree is None:
            _fail("group_not_found", "Create the named Geometry Nodes group before editing it.")
        if tree is not None and tree.bl_idname != "GeometryNodeTree":
            _fail("not_geometry_nodes", "Named group is not a Geometry Nodes tree.")
        if tree is not None and (tree.library or tree.is_library_indirect):
            _fail("unsupported_source", "Linked Geometry Nodes groups are read-only.")
        if len(removes) > 1 or (removes and removes[0] != len(ops) - 1):
            _fail("invalid_arguments", "remove_group must be the final and only group-removal operation.")
        node_keys = set(node.name for node in tree.nodes) if tree else set()
        interface_names = {item.name for item in _interface_sockets(tree)} if tree else set()
        object_names = set()
        new_nodes = 0
        for op in ops:
            kind = op["op"]
            if kind == "add_node":
                key = _bounded_name(op.get("key"), "node key", 64)
                node_type = op.get("node_type")
                if node_type not in SUPPORTED_NODES:
                    _fail("unsupported_node", "Node type is not in the installed ForgeMCP Geometry Nodes allowlist.")
                if key in node_keys:
                    _fail("name_conflict", "Geometry Node key already exists in the group.")
                node_keys.add(key)
                new_nodes += 1
                location = op.get("location", [0.0, 0.0])
                if (not isinstance(location, (list, tuple)) or len(location) != 2
                        or any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 100000 for v in location)):
                    _fail("invalid_arguments", "Node location requires two finite coordinates within 100000.")
                for field in ("properties", "socket_defaults"):
                    if field in op and not isinstance(op[field], dict):
                        _fail("invalid_arguments", f"{field} must be a bounded object.")
            elif kind in {"set_node_properties", "set_socket_default", "connect", "disconnect", "assign_material"}:
                for field in ("node", "from_node", "to_node"):
                    if field in op:
                        key = _bounded_name(op[field], field, 64)
                        if key not in node_keys:
                            _fail("node_not_found", "Operation references a node not present in the group.")
                if kind == "set_node_properties" and (not isinstance(op.get("properties"), dict) or not 1 <= len(op["properties"]) <= 32):
                    _fail("invalid_arguments", "Set 1 to 32 explicit node properties.")
                if kind == "set_socket_default":
                    _bounded_name(op.get("socket"), "socket identifier", 128)
                    _json_value(op.get("value"))
                if kind in {"connect", "disconnect"}:
                    for field in ("from_socket", "to_socket"):
                        _bounded_name(op.get(field), field, 128)
            elif kind == "set_interface_socket":
                _bounded_name(op.get("identifier"), "interface socket identifier", 128)
                if not isinstance(op.get("properties"), dict) or not 1 <= len(op["properties"]) <= 8:
                    _fail("invalid_arguments", "Set 1 to 8 explicit interface socket properties.")
            elif kind == "add_interface_socket":
                _bounded_name(op.get("name"), "interface socket name", 64)
                if op.get("direction") not in {"INPUT", "OUTPUT"} or op.get("socket_type") not in SOCKET_TYPES:
                    _fail("unsupported_socket", "Use an allowlisted Geometry Nodes interface direction and socket type.")
                if op["name"] in interface_names:
                    _fail("name_conflict", "Group interface socket name already exists.")
                interface_names.add(op["name"])
                if "default_value" in op:
                    _json_value(op["default_value"], "interface default")
                if "description" in op and (not isinstance(op["description"], str) or len(op["description"]) > 512):
                    _fail("invalid_arguments", "Socket description is limited to 512 characters.")
            if kind in {"add_modifier", "move_modifier", "set_modifier_input", "set_modifier_enabled", "remove_modifier"}:
                object_name = _bounded_name(op.get("object_name"), "object name")
                object_names.add(object_name)
                _target_object(object_name)
                _bounded_name(op.get("modifier_name"), "modifier name", 64)
            if kind == "add_modifier":
                index = op.get("modifier_index")
                if index is not None and (type(index) is not int or not 0 <= index <= 1024):
                    _fail("invalid_arguments", "modifier_index must be between 0 and 1024.")
            if kind == "move_modifier":
                index = op.get("modifier_index")
                if type(index) is not int or not 0 <= index <= 1024:
                    _fail("invalid_arguments", "move_modifier requires a bounded modifier_index.")
            if kind == "set_modifier_input":
                _bounded_name(op.get("socket_identifier"), "modifier socket identifier", 128)
                _json_value(op.get("value"), "modifier input")
            if kind == "set_modifier_enabled":
                if not any(field in op for field in ("show_viewport", "show_render")):
                    _fail("invalid_arguments", "set_modifier_enabled requires show_viewport and/or show_render.")
                if any(type(op[field]) is not bool for field in ("show_viewport", "show_render") if field in op):
                    _fail("invalid_arguments", "Modifier enabled flags must be booleans.")
            if kind == "assign_material":
                material_name = _bounded_name(op.get("material_name"), "material name")
                if bpy.data.materials.get(material_name) is None:
                    _fail("material_not_found", "Named material was not found.")
            if kind == "remove_group" and tree is None:
                _fail("group_not_found", "Group to remove was not found.")
        if tree is not None and len(tree.nodes) + new_nodes > MAX_NODES:
            _fail("operation_too_large", f"Geometry Nodes groups are bounded to {MAX_NODES} nodes.")
        if tree is not None and "remove_group" in [op["op"] for op in ops]:
            if not tree.get(OWNER_KEY, False):
                _fail("ownership_required", "Only Geometry Nodes groups created by ForgeMCP can be removed.")
        request = json.loads(json.dumps(request, allow_nan=False))
        return request, object_names

    def _scratch_validate(self, request):
        group_name = request["group_name"]
        source = bpy.data.node_groups.get(group_name)
        scratch = source.copy() if source else bpy.data.node_groups.new("__FORGEMCP_GN_PREVIEW__", "GeometryNodeTree")
        try:
            scratch.name = "__FORGEMCP_GN_PREVIEW__"
            scratch.is_modifier = True
            modifier_stack_sizes = {}
            modifier_names = {}
            for op in request["operations"]:
                self._apply_tree_operation(
                    scratch, op, [], preview=True,
                    modifier_stack_sizes=modifier_stack_sizes,
                    modifier_names=modifier_names,
                )
                if len(scratch.nodes) > MAX_NODES or len(scratch.links) > MAX_LINKS:
                    _fail("operation_too_large", "Preview exceeds the node or link limit.")
            interface = [{"name": item.name, "identifier": item.identifier,
                          "direction": item.in_out, "socket_type": item.socket_type}
                         for item in _interface_sockets(scratch)]
            return _tree_signature(scratch), interface
        finally:
            bpy.data.node_groups.remove(scratch, do_unlink=True)

    def preview(self, request):
        request, object_names = self._validate(request)
        _, validated_interface = self._scratch_validate(request)
        now = time.monotonic()
        self.previews = {key: plan for key, plan in self.previews.items() if plan["expires"] > now}
        if len(self.previews) >= MAX_PENDING_PREVIEWS:
            _fail("preview_limit", "Too many pending Geometry Nodes previews.")
        preview_id = secrets.token_hex(16)
        baseline = _target_fingerprint(request["group_name"], object_names)
        self.previews[preview_id] = {
            "request": request,
            "baseline": baseline,
            "scene_pointer": bpy.context.scene.as_pointer(),
            "expires": now + PREVIEW_TTL_SECONDS,
        }
        return {
            "preview_id": preview_id,
            "expires_in_seconds": PREVIEW_TTL_SECONDS,
            "group_name": request["group_name"],
            "operations": request["operations"],
            "validated_nodes": sorted({op.get("node_type") for op in request["operations"] if op["op"] == "add_node"}),
            "validated_interface": validated_interface,
            "rollback": "All successful mutations in this transaction are reversed if a later operation fails.",
            "saves_file": False,
        }

    def apply(self, preview_id, confirmation):
        if not isinstance(preview_id, str) or confirmation != preview_id:
            _fail("confirmation_required", "confirmation must equal the reviewed preview_id.")
        plan = self.previews.pop(preview_id, None)
        if plan is None or plan["expires"] <= time.monotonic():
            _fail("preview_not_found", "Geometry Nodes preview expired, was consumed, or belongs to another session.")
        request, object_names = self._validate(plan["request"])
        scene = bpy.context.scene
        if not scene or scene.as_pointer() != plan["scene_pointer"]:
            _fail("stale_preview", "Active scene changed after the Geometry Nodes preview.")
        if _target_fingerprint(request["group_name"], object_names) != plan["baseline"]:
            _fail("stale_preview", "A target object or Geometry Nodes group changed after preview.")

        created_group = None
        group = bpy.data.node_groups.get(request["group_name"])
        undo = []
        self._removed_group_backup = None
        try:
            if any(op["op"] == "create_group" for op in request["operations"]):
                group = bpy.data.node_groups.new(request["group_name"], "GeometryNodeTree")
                created_group = group
                group.is_modifier = True
                group[OWNER_KEY] = True
            for op in request["operations"]:
                if op["op"] == "create_group":
                    continue
                self._apply_tree_operation(group, op, undo, preview=False)
            bpy.context.view_layer.update()
            state = _group_info(group) if bpy.data.node_groups.get(request["group_name"]) else {
                "name": request["group_name"], "removed": True,
            }
            if self._removed_group_backup is not None:
                bpy.data.node_groups.remove(self._removed_group_backup, do_unlink=True)
                self._removed_group_backup = None
            return {"state": "applied", "scene_saved": False, "group": state,
                    "affected_objects": sorted(object_names), "rollback": "not_required"}
        except Exception as exc:
            rollback_failures = []
            for revert in reversed(undo):
                try:
                    revert()
                except Exception as rollback_error:
                    rollback_failures.append(str(rollback_error)[:256])
            if created_group is not None and bpy.data.node_groups.get(created_group.name):
                try:
                    bpy.data.node_groups.remove(created_group, do_unlink=True)
                except Exception as rollback_error:
                    rollback_failures.append(str(rollback_error)[:256])
            if isinstance(exc, RecipeError):
                raise
            suffix = "" if not rollback_failures else " Rollback errors: " + "; ".join(rollback_failures)
            _fail("native_execution_failed", "Geometry Nodes apply failed and was rolled back." + suffix)
        finally:
            self._removed_group_backup = None

    def _apply_tree_operation(
        self, tree, op, undo, preview=False, modifier_stack_sizes=None, modifier_names=None,
    ):
        kind = op["op"]
        if kind in {"create_group", "add_modifier", "move_modifier", "set_modifier_input", "set_modifier_enabled", "remove_modifier", "remove_group"}:
            if not preview:
                self._apply_modifier_operation(tree, op, undo)
            else:
                self._validate_modifier_operation(tree, op, modifier_stack_sizes, modifier_names)
            return
        if kind == "add_node":
            node_type = op["node_type"]
            if node_type not in SUPPORTED_NODES:
                _fail("unsupported_node", "Node type is not in the supported allowlist.")
            try:
                node = tree.nodes.new(node_type)
            except Exception as exc:
                _fail("node_unavailable", f"Node is unavailable in this Blender version: {node_type} ({str(exc)[:128]}).")
            if not preview:
                undo.append(lambda created=node, target=tree: target.nodes.remove(created))
            node.name = op["key"]
            node.label = op["key"]
            node.location = op.get("location", [0.0, 0.0])
            for identifier, value in op.get("properties", {}).items():
                setattr(node, identifier, _node_property(node, identifier, value))
            for identifier, value in op.get("socket_defaults", {}).items():
                socket = _find_socket(node.inputs, identifier)
                socket.default_value = _socket_default(socket, value, f"{op['key']}.{identifier}")
            return
        if kind == "set_node_properties":
            node = _node(tree, op["node"])
            old = {identifier: _plain(getattr(node, identifier)) for identifier in op["properties"]}
            if not preview:
                undo.append(lambda target=node, values=old: [setattr(target, key, value) for key, value in values.items()])
            for identifier, value in op["properties"].items():
                setattr(node, identifier, _node_property(node, identifier, value))
            return
        if kind == "set_socket_default":
            node = _node(tree, op["node"])
            socket = _find_socket(node.inputs, op["socket"])
            old = _plain(socket.default_value) if hasattr(socket, "default_value") else None
            value = _socket_default(socket, op["value"], f"{op['node']}.{op['socket']}")
            socket.default_value = value
            if not preview:
                undo.append(lambda target=socket, previous=old: setattr(target, "default_value", previous))
            return
        if kind == "add_interface_socket":
            socket = _create_interface_socket(tree, op)
            if not preview:
                undo.append(lambda target=tree, item=socket: target.interface.remove(item))
            _configure_interface_socket(socket, op)
            return
        if kind == "set_interface_socket":
            item = _interface_socket(tree, op["identifier"])
            old = {identifier: _plain(getattr(item, identifier)) for identifier in op["properties"]}
            if not preview:
                undo.append(lambda target=item, values=old: [setattr(target, key, value) for key, value in values.items()])
            for identifier, value in op["properties"].items():
                setattr(item, identifier, _interface_property(item, identifier, value))
            return
        if kind in {"connect", "disconnect"}:
            output, input_socket = _link(tree, op)
            existing = next((link for link in tree.links if link.from_socket == output and link.to_socket == input_socket), None)
            if kind == "connect":
                if existing:
                    _fail("link_exists", "Requested Geometry Nodes link already exists.")
                replacement = next((link for link in tree.links if link.to_socket == input_socket), None)
                if replacement is not None and not getattr(input_socket, "is_multi_input", False):
                    _fail("input_already_connected", "Disconnect the existing input link before connecting a different source.")
                link = tree.links.new(output, input_socket)
                if not preview:
                    undo.append(lambda target=tree, created=link: target.links.remove(created))
            else:
                if existing is None:
                    _fail("link_not_found", "Requested Geometry Nodes link does not exist.")
                tree.links.remove(existing)
                if not preview:
                    undo.append(lambda target=tree, source=output, dest=input_socket: target.links.new(source, dest))
            return
        if kind == "assign_material":
            node = _node(tree, op["node"])
            if node.bl_idname != "GeometryNodeSetMaterial":
                _fail("unsupported_operation", "Materials can only be assigned through GeometryNodeSetMaterial.")
            socket = _find_socket(node.inputs, "Material")
            material = bpy.data.materials.get(op["material_name"])
            if material is None:
                _fail("material_not_found", "Named material was not found.")
            old = socket.default_value
            socket.default_value = material
            if not preview:
                undo.append(lambda target=socket, previous=old: setattr(target, "default_value", previous))
            return
        _fail("unsupported_operation", "Unknown Geometry Nodes operation.")

    def _validate_modifier_operation(self, tree, op, modifier_stack_sizes=None, modifier_names=None):
        kind = op["op"]
        if kind == "create_group":
            return
        if kind == "remove_group":
            if tree is None or not tree.get(OWNER_KEY, False):
                _fail("ownership_required", "Only Geometry Nodes groups created by ForgeMCP can be removed.")
            if tree.users:
                _fail("group_in_use", "Remove Geometry Nodes modifiers in a separate transaction before removing the group.")
            return
        obj = _target_object(op["object_name"])
        mod = obj.modifiers.get(op["modifier_name"])
        known_names = None
        if modifier_names is not None:
            known_names = modifier_names.setdefault(obj.name, {item.name for item in obj.modifiers})
        stack_size = len(obj.modifiers)
        if modifier_stack_sizes is not None:
            stack_size = modifier_stack_sizes.setdefault(obj.name, len(obj.modifiers))
        if kind == "add_modifier":
            if op["modifier_name"] in (known_names if known_names is not None else {item.name for item in obj.modifiers}):
                _fail("name_conflict", "Modifier name already exists on target object.")
            if stack_size >= 256:
                _fail("operation_too_large", "Object modifier stack exceeds 256 entries.")
            index = op.get("modifier_index")
            if index is not None and index > stack_size:
                _fail("invalid_arguments", "modifier_index exceeds the current modifier stack.")
            if known_names is not None:
                known_names.add(op["modifier_name"])
            if modifier_stack_sizes is not None:
                modifier_stack_sizes[obj.name] = stack_size + 1
            return
        if known_names is not None and op["modifier_name"] not in known_names:
            _fail("modifier_not_found", "Named modifier was not found on target object.")
        if mod is None:
            _fail("modifier_not_found", "Named modifier was not found on target object.")
        if kind in {"set_modifier_input", "set_modifier_enabled", "remove_modifier"} and mod.type != "NODES":
            _fail("unsupported_modifier", "This operation requires a Geometry Nodes modifier.")
        if kind == "set_modifier_input":
            if mod.node_group is None or mod.node_group.bl_idname != "GeometryNodeTree":
                _fail("unsupported_modifier", "Geometry Nodes modifier has no compatible node group.")
            socket = _modifier_socket(mod.node_group, op["socket_identifier"])
            if socket.in_out != "INPUT":
                _fail("socket_not_found", "Modifier inputs require an input group socket.")
            _modifier_value(mod, socket, op["value"])
        if kind == "remove_modifier" and not _modifier_is_owned(obj, mod):
            _fail("ownership_required", "Only Geometry Nodes modifiers created by ForgeMCP can be removed.")
        if kind == "move_modifier":
            if mod.type != "NODES":
                _fail("unsupported_modifier", "Only Geometry Nodes modifiers may be reordered by this operation.")
            if op["modifier_index"] >= stack_size:
                _fail("invalid_arguments", "modifier_index must identify an existing stack position.")
        if kind == "remove_modifier":
            if known_names is not None:
                known_names.remove(op["modifier_name"])
            if modifier_stack_sizes is not None:
                modifier_stack_sizes[obj.name] = max(0, stack_size - 1)

    def _apply_modifier_operation(self, tree, op, undo):
        kind = op["op"]
        if kind == "create_group":
            return
        if kind == "remove_group":
            if tree.users:
                _fail("group_in_use", "Remove all Geometry Nodes modifiers before removing the owned group.")
            backup = tree.copy()
            backup.name = "__FORGEMCP_GN_ROLLBACK__"
            original_name = tree.name
            bpy.data.node_groups.remove(tree)
            undo.append(lambda target=backup, name=original_name: setattr(target, "name", name))
            self._removed_group_backup = backup
            return
        obj = _target_object(op["object_name"])
        mod = obj.modifiers.get(op["modifier_name"])
        if kind == "add_modifier":
            if mod is not None:
                _fail("name_conflict", "Modifier name already exists on target object.")
            marker = _modifier_owner_marker(obj)
            created = obj.modifiers.new(op["modifier_name"], "NODES")
            def remove_created(target=obj, item=created, previous_marker=marker):
                target.modifiers.remove(item)
                _restore_modifier_owner_marker(target, previous_marker)
            undo.append(remove_created)
            created.node_group = tree
            _mark_modifier_owned(obj, created.name, True)
            target_index = op.get("modifier_index", len(obj.modifiers) - 1)
            if target_index < len(obj.modifiers) - 1:
                obj.modifiers.move(len(obj.modifiers) - 1, target_index)
            return
        if mod is None:
            _fail("modifier_not_found", "Named modifier was not found on target object.")
        if kind == "move_modifier":
            if mod.type != "NODES":
                _fail("unsupported_modifier", "Only Geometry Nodes modifiers may be reordered by this operation.")
            old_index = list(obj.modifiers).index(mod)
            obj.modifiers.move(old_index, op["modifier_index"])
            undo.append(lambda target=obj, item=mod, previous=old_index: target.modifiers.move(list(target.modifiers).index(item), previous))
            return
        if kind == "set_modifier_input":
            if mod.type != "NODES" or mod.node_group is None:
                _fail("unsupported_modifier", "Modifier input assignment requires an active Geometry Nodes group.")
            socket = _modifier_socket(mod.node_group, op["socket_identifier"])
            if socket.in_out != "INPUT":
                _fail("socket_not_found", "Modifier inputs require an input group socket.")
            identifier = socket.identifier
            value = _modifier_value(mod, socket, op["value"])
            had_value, input_prop, old = _modifier_input_read(mod, identifier)
            _modifier_input_write(mod, identifier, value, input_prop)
            def restore_input(target=mod, key=identifier, prop=input_prop, existed=had_value, previous=old):
                if prop is not None:
                    if existed:
                        prop.value = previous
                    return
                if existed:
                    target[key] = previous
                elif key in target:
                    del target[key]
            undo.append(restore_input)
            return
        if kind == "set_modifier_enabled":
            old_viewport, old_render = mod.show_viewport, mod.show_render
            if "show_viewport" in op:
                mod.show_viewport = op["show_viewport"]
            if "show_render" in op:
                mod.show_render = op["show_render"]
            undo.append(lambda target=mod, viewport=old_viewport, render=old_render:
                        (setattr(target, "show_viewport", viewport), setattr(target, "show_render", render)))
            return
        if kind == "remove_modifier":
            if mod.type != "NODES" or not _modifier_is_owned(obj, mod):
                _fail("ownership_required", "Only Geometry Nodes modifiers created by ForgeMCP can be removed.")
            old_index = list(obj.modifiers).index(mod)
            tree_ref = mod.node_group
            owner_marker = _modifier_owner_marker(obj)
            input_values = _modifier_input_snapshot(mod, tree_ref)
            values = {prop.identifier: _plain(getattr(mod, prop.identifier))
                      for prop in mod.bl_rna.properties
                      if prop.identifier not in {"rna_type", "name", "type", "node_group"}
                      and not prop.is_readonly and prop.type in {"BOOLEAN", "ENUM", "INT", "FLOAT", "STRING"}}
            obj.modifiers.remove(mod)
            _mark_modifier_owned(obj, op["modifier_name"], False)
            def restore_modifier(target=obj, name=op["modifier_name"], group=tree_ref, index=old_index,
                                 props=values, marker=owner_marker, inputs=input_values):
                restored = target.modifiers.new(name, "NODES")
                restored.node_group = group
                for key, value in props.items():
                    try:
                        setattr(restored, key, value)
                    except (AttributeError, TypeError, ValueError):
                        continue
                for key, value in inputs.items():
                    try:
                        _modifier_input_write(restored, key, value)
                    except RecipeError:
                        continue
                target.modifiers.move(len(target.modifiers) - 1, min(index, len(target.modifiers) - 1))
                _restore_modifier_owner_marker(target, marker)
            undo.append(restore_modifier)


def validate_recipe(request):
    """Public contract helper used by offline request validation tests."""
    if not isinstance(request, dict) or set(request) != {"group_name", "operations"}:
        _fail("invalid_arguments", "Expected only group_name and bounded operations.")
    _bounded_name(request["group_name"], "group name")
    if not isinstance(request["operations"], list) or not 1 <= len(request["operations"]) <= MAX_OPERATIONS:
        _fail("invalid_arguments", "Use 1 to 128 Geometry Nodes operations per transaction.")
    for op in request["operations"]:
        _validate_operation_shape(op)
    return True
