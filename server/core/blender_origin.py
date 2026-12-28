# SPDX-License-Identifier: MIT
"""Typed one-object contract for Origin to Geometry."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class BlenderOriginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Annotated[str, Field(min_length=1, max_length=256)]
