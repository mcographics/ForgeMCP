"""Exact allowlist for the native Blueprint automation test bridge."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

BlueprintTestId = Literal["large_graph_inspection", "scoped_patch_journal"]


class BlueprintTestPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    test_id: BlueprintTestId


class BlueprintTestPreviewId(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    preview_id: Annotated[str, Field(pattern=r"^[0-9A-Fa-f]{32}$")]
    confirmation: Annotated[str, Field(pattern=r"^[0-9A-Fa-f]{32}$")]

    @model_validator(mode="after")
    def require_matching_confirmation(self) -> "BlueprintTestPreviewId":
        if self.preview_id != self.confirmation:
            raise ValueError("confirmation must equal preview_id")
        return self


class BlueprintTestRunId(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    run_id: Annotated[str, Field(pattern=r"^[0-9A-Fa-f]{32}$")]
