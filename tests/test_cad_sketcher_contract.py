"""Schema and native-validator parity; live acceptance is a separate MCP probe."""
import copy
import importlib.util
import sys
import types
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.verify_cad_sketcher_mcp import rectangle
from server.core.blender_cad_sketcher import CADLoftRequest, CADSketchRequest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def native(monkeypatch):
    package = types.ModuleType("cad_test_adapter")
    package.__path__ = [str(ROOT / "blender-addon/majestic_forge")]
    monkeypatch.setitem(sys.modules, "cad_test_adapter", package)
    automation = types.ModuleType("cad_test_adapter.automation")
    class RecipeError(Exception):
        def __init__(self, code, message):
            self.code = code
            super().__init__(message)
    automation.RecipeError = RecipeError
    monkeypatch.setitem(sys.modules, automation.__name__, automation)
    loaded = []
    for name in ("cad_schema", "cad_validation"):
        spec = importlib.util.spec_from_file_location("cad_test_adapter." + name, Path(package.__path__[0]) / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        loaded.append(module)
    return loaded[0], loaded[1], RecipeError


def test_bundled_schemas_match_typed_source(native):
    schema, _, _ = native
    assert schema.SCHEMA == CADSketchRequest.model_json_schema()
    assert schema.LOFT_SCHEMA == CADLoftRequest.model_json_schema()


def test_normalization_matches_native_validator(native):
    _, validator, _ = native
    request = rectangle()
    assert validator.validate_request(request) == CADSketchRequest.model_validate(request).model_dump()
    request = {"action": "set_dimension", "sketch_name": "SmokeRectangle", "dimension_name": "Width", "value": 6.0}
    assert validator.validate_request(request) == CADSketchRequest.model_validate(request).model_dump()


@pytest.mark.parametrize("change", [
    lambda r: r.update(action="eval"),
    lambda r: r.update(code="anything"),
    lambda r: r["points"][0].update(co=[float("nan"), 0.]),
    lambda r: r["points"][0].update(fixed="true"),
    lambda r: r["points"][0].update(name="../escape"),
    lambda r: r["lines"][0].update(start="Missing"),
    lambda r: r["constraints"][0].update(first="A", second="AB"),
    lambda r: r["constraints"][0].update(kind="diameter", first="AB", value=2.0),
    lambda r: r["constraints"][4].update(value=0.0),
    lambda r: r["constraints"][4].update(value=None),
    lambda r: r["constraints"].append(copy.deepcopy(r["constraints"][0])),
    lambda r: r["points"].append(copy.deepcopy(r["points"][0])),
])
def test_invalid_requests_rejected_on_both_sides(native, change):
    _, validator, error = native
    request = rectangle()
    change(request)
    with pytest.raises(ValidationError):
        CADSketchRequest.model_validate(request)
    with pytest.raises(error):
        validator.validate_request(request)


def test_loft_requires_matching_sections():
    with pytest.raises(ValidationError):
        CADLoftRequest.model_validate({"mesh_name": "Bad", "sections": [
            {"sketch_name": "One", "points": ["A", "B", "C"]},
            {"sketch_name": "Two", "circle": "Circle"}]})
