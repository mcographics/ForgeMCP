"""Strict request contract for the Tanya photo studio."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PhotoStudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal[
        "stream_build", "stream_preview", "nucleus_build", "nucleus_subset", "nucleus_preview",
        "build", "configure", "portrait_backing_on", "portrait_backing_off",
        "portrait_backing_visible", "portrait_verify_cached", "portrait_remove_backing", "portrait_solid_dot_overlay",
        "portrait_darken_solid", "portrait_enable_microdots", "portrait_body_density",
        "portrait_offset_dots", "portrait_offset_dots_2mm", "materialize", "materialize_preview",
    ] = "build"
    camera: str | None = Field(default=None, max_length=96)
    point_density: Literal["preview", "full"] | None = None
    resolution: Literal["landscape_preview", "landscape", "portrait", "portrait_4k"] | None = None
    engine: Literal["eevee", "cycles"] | None = None
    solid_blue: bool = False
    cycles_samples: int | None = Field(default=None, ge=1, le=4096)
    source: Literal["auto", "original", "cached"] | None = None
    frame: int | None = Field(default=None, ge=2, le=76)
    pose: Literal["current", "ik_hand_lift"] = "current"
    lighting_intensity: float | None = Field(default=None, ge=0.0, le=4.0)
    background_color: list[float] | None = None


class PhotoStudioApply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    preview_id: str
    confirmation: str
