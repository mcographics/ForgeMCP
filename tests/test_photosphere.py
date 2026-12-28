import pytest
from pydantic import ValidationError

from server.core.materials import PhotosphereRecipe

BASE = dict(asset_path="/Game/COSMOS/Sun/M_Sun", action="edit", surface_state="A"*32,
            blackbody_id="B"*32, emissive_id="C"*32)


@pytest.mark.parametrize("change", [
    {"code": "return 1"}, {"asset_path": "/Game/Other"}, {"action": "replace"},
    {"surface_state": ""}, {"emissive_id": "bad"}, {"blackbody_id": "X"*32},
    {"nodes": []}, {"domain": "PostProcess"},
])
def test_refuse_unreviewed_input(change):
    with pytest.raises(ValidationError):
        PhotosphereRecipe(**(BASE | change))


@pytest.mark.parametrize("action", ["edit", "save"])
def test_fixed_native_payload(action):
    data = PhotosphereRecipe(**(BASE | dict(action=action))).native()
    assert data == dict(BASE, action=action, domain="PhotosphereV1",
                        nodes=[], properties=[], updates=[], connections=[])
