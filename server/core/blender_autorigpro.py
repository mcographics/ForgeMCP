# SPDX-License-Identifier: MIT
"""Narrow typed request contracts for the optional Auto-Rig Pro bridge."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AutoRigProRequest(BaseModel):
    """One explicitly reviewed Auto-Rig Pro operation against exact scene objects."""

    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["add_limb", "guess_fingers", "match_to_rig", "bind_to_rig"]
    armature_name: Annotated[str, Field(min_length=1, max_length=256)]
    mesh_names: Annotated[list[Annotated[str, Field(min_length=1, max_length=256)]], Field(max_length=8)] = Field(default_factory=list)
    limb_preset: Annotated[str, Field(max_length=64)] = ""
    state_proxy_picker: bool = False
    state_xmirror: bool = False
    scale_actions: bool = False

    @model_validator(mode="after")
    def validate_request(self):
        if self.action == "bind_to_rig" and not self.mesh_names:
            raise ValueError("bind_to_rig requires at least one exact mesh name")
        if self.action != "bind_to_rig" and self.mesh_names:
            raise ValueError("mesh_names are supported only for bind_to_rig")
        if self.action == "add_limb" and not self.limb_preset:
            raise ValueError("add_limb requires the Auto-Rig Pro limb preset identifier")
        if self.action != "add_limb" and self.limb_preset:
            raise ValueError("limb_preset is supported only for add_limb")
        if self.action != "match_to_rig" and any((
            self.state_proxy_picker, self.state_xmirror, self.scale_actions
        )):
            raise ValueError("match_to_rig flags are supported only for match_to_rig")
        if len({name.casefold() for name in self.mesh_names}) != len(self.mesh_names):
            raise ValueError("mesh_names must be unique")
        return self
