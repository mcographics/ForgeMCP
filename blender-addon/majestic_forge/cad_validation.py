"""Validate the bundled CAD request schema without external Blender dependencies."""
import copy
import json
import math
import re

from .automation import RecipeError
from .cad_schema import SCHEMA


def validate_schema(value, root_schema):
    def error():
        raise RecipeError("invalid_arguments", "Request does not match the bounded CAD Sketcher schema")

    def check(data, schema):
        if "$ref" in schema:
            schema = root_schema["$defs"][schema["$ref"].split("/")[-1]]
        if "anyOf" in schema:
            for option in schema["anyOf"]:
                try:
                    return check(data, option)
                except RecipeError:
                    pass
            error()
        kind = schema.get("type")
        if kind == "null":
            if data is not None:
                error()
        elif kind == "object":
            if not isinstance(data, dict) or set(data) - set(schema["properties"]):
                error()
            if not set(schema.get("required", [])) <= set(data):
                error()
            data = dict(data)
            for key, field in schema["properties"].items():
                if key not in data and "default" in field:
                    data[key] = copy.deepcopy(field["default"])
                if key in data:
                    data[key] = check(data[key], field)
        elif kind == "array":
            if not isinstance(data, list) or not schema.get("minItems", 0) <= len(data) <= schema.get("maxItems", 10000):
                error()
            data = [check(v, schema["items"]) for v in data]
        elif kind == "string":
            if not isinstance(data, str) or ("pattern" in schema and not re.fullmatch(schema["pattern"], data)):
                error()
        elif kind == "boolean":
            if type(data) is not bool:
                error()
        elif kind == "number":
            if type(data) not in (int, float) or not math.isfinite(data):
                error()
            if data < schema.get("minimum", -math.inf) or data > schema.get("maximum", math.inf):
                error()
            if data <= schema.get("exclusiveMinimum", -math.inf):
                error()
        elif kind == "integer":
            if type(data) is not int or not schema.get("minimum", -math.inf) <= data <= schema.get("maximum", math.inf):
                error()
        if "enum" in schema and data not in schema["enum"]:
            error()
        return data

    try:
        result = check(json.loads(json.dumps(value, allow_nan=False)), root_schema)
    except (ValueError, TypeError):
        error()
    return result


def validate_request(value):
    result = validate_schema(value, SCHEMA)
    def error():
        raise RecipeError("invalid_arguments", "Invalid CAD Sketcher entity graph")

    # Mirror Pydantic's graph validator; shared fixtures check both validators.
    points = {p["name"] for p in result["points"]}
    entities = {p["name"]: "point" for p in result["points"]}
    if result["action"] != "create":
        if any(result[k] for k in ("points", "lines", "circles", "constraints")):
            error()
        if result["action"] == "set_dimension":
            if result["dimension_name"] is None or result["value"] is None:
                error()
        elif result["dimension_name"] is not None or result["value"] is not None:
            error()
        return result
    if not points or len(points) != len(result["points"]) or result["dimension_name"] is not None or result["value"] is not None:
        error()
    for key, kind in (("lines", "line"), ("circles", "circle")):
        for item in result[key]:
            if item["name"] in entities:
                error()
            entities[item["name"]] = kind
            if kind == "line":
                if item["start"] not in points or item["end"] not in points or item["start"] == item["end"]:
                    error()
            elif item["center"] not in points:
                error()
    names = set()
    for c in result["constraints"]:
        if c["name"] in names:
            error()
        names.add(c["name"])
        a, b = entities.get(c["first"]), entities.get(c["second"])
        kind = c["kind"]
        valid = ((a == "line" and c["second"] is None) or a == b == "point") if kind in {"horizontal", "vertical"} else (
            a == b == "point" if kind in {"coincident", "distance"} else a == "circle" and c["second"] is None)
        if not valid or ((kind in {"distance", "diameter"}) != (c["value"] is not None)):
            error()
        if kind != "distance" and c["alignment"] != "NONE":
            error()
    return result
