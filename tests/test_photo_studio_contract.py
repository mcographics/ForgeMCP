"""Typed boundary tests for Tanya photo-studio configuration."""

import pytest
from pydantic import ValidationError

from server.core.photo_studio import PhotoStudioRequest


def test_cycles_preview_settings_are_typed_and_bounded():
    request = PhotoStudioRequest.model_validate(
        {
            "action": "configure",
            "resolution": "landscape_preview",
            "engine": "cycles",
            "cycles_samples": 8,
        }
    )
    assert request.resolution == "landscape_preview"
    assert request.engine == "cycles"
    assert request.cycles_samples == 8


@pytest.mark.parametrize("value", [0, 4097, True, "8"])
def test_cycles_samples_reject_invalid_values(value):
    with pytest.raises(ValidationError):
        PhotoStudioRequest.model_validate(
            {"action": "configure", "cycles_samples": value}
        )


def test_cycles_sample_value_is_optional_for_existing_requests():
    request = PhotoStudioRequest.model_validate({"action": "configure", "engine": "eevee"})
    assert request.cycles_samples is None
