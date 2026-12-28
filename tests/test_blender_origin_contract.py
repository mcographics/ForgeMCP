import pytest
from pydantic import ValidationError

from server.core.blender_origin import BlenderOriginRequest


def test_origin_request_requires_one_exact_mesh_name():
    assert BlenderOriginRequest(name="ShipPart.001").model_dump() == {"name": "ShipPart.001"}


@pytest.mark.parametrize("payload", [{}, {"name": ""}, {"name": 42}, {"name": "Cube", "objects": ["Cube"]}])
def test_origin_request_rejects_missing_or_bulk_targets(payload):
    with pytest.raises(ValidationError):
        BlenderOriginRequest(**payload)
