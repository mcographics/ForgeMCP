"""Bounded native CAD Sketcher 0.32.1 request contracts."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,95}$")]
Number = Annotated[float, Field(allow_inf_nan=False, ge=-10000, le=10000)]


class CADModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CADPoint(CADModel):
    name: Name
    co: Annotated[list[Number], Field(min_length=2, max_length=2)]
    fixed: bool = False


class CADLine(CADModel):
    name: Name
    start: Name
    end: Name


class CADCircle(CADModel):
    name: Name
    center: Name
    radius: Annotated[float, Field(gt=0, le=1000, allow_inf_nan=False)]


class CADConstraint(CADModel):
    name: Name
    kind: Literal["horizontal", "vertical", "coincident", "distance", "diameter"]
    first: Name
    second: Name | None = None
    value: Annotated[float, Field(gt=0, le=10000, allow_inf_nan=False)] | None = None
    alignment: Literal["NONE", "HORIZONTAL", "VERTICAL"] = "NONE"


class CADSketchRequest(CADModel):
    action: Literal["create", "set_dimension", "solve"]
    sketch_name: Name
    collection_name: Name = "FORGE_CAD_Sketches"
    plane: Literal["XY", "XZ", "YZ"] = "XY"
    origin: Annotated[list[Number], Field(min_length=3, max_length=3)] = [0.0, 0.0, 0.0]
    points: Annotated[list[CADPoint], Field(max_length=128)] = []
    lines: Annotated[list[CADLine], Field(max_length=128)] = []
    circles: Annotated[list[CADCircle], Field(max_length=32)] = []
    constraints: Annotated[list[CADConstraint], Field(max_length=256)] = []
    dimension_name: Name | None = None
    value: Annotated[float, Field(gt=0, le=10000, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def check_graph(self):
        if self.action != "create":
            if self.points or self.lines or self.circles or self.constraints:
                raise ValueError("Only create accepts geometry and constraints")
            if (self.action == "set_dimension") != (self.dimension_name is not None and self.value is not None):
                raise ValueError("set_dimension requires dimension_name and value")
            if self.action == "solve" and (self.dimension_name is not None or self.value is not None):
                raise ValueError("solve does not accept a dimension")
            return self
        if self.dimension_name is not None or self.value is not None:
            raise ValueError("create uses values inside constraints")
        if not self.points:
            raise ValueError("At least one explicit point is required")
        kinds = {}
        for items, kind in ((self.points, "point"), (self.lines, "line"), (self.circles, "circle")):
            for item in items:
                if item.name in kinds:
                    raise ValueError("Geometry names must be unique")
                kinds[item.name] = kind
        pnames = {p.name for p in self.points}
        for line in self.lines:
            if line.start not in pnames or line.end not in pnames or line.start == line.end:
                raise ValueError("Line endpoints must name distinct points")
        for circle in self.circles:
            if circle.center not in pnames:
                raise ValueError("Circle center must name a point")
        seen = set()
        for c in self.constraints:
            if c.name in seen:
                raise ValueError("Constraint names must be unique")
            seen.add(c.name)
            a, b = kinds.get(c.first), kinds.get(c.second)
            if c.kind in {"horizontal", "vertical"}:
                valid = (a == "line" and c.second is None) or (a == b == "point")
            elif c.kind in {"coincident", "distance"}:
                valid = a == b == "point"
            else:
                valid = a == "circle" and c.second is None
            if not valid:
                raise ValueError("Unsupported constraint entity signature")
            if (c.kind in {"distance", "diameter"}) != (c.value is not None):
                raise ValueError("Only dimensional constraints require a value")
            if c.kind != "distance" and c.alignment != "NONE":
                raise ValueError("Only distance accepts alignment")
        return self


class CADLoftSection(CADModel):
    sketch_name: Name
    points: Annotated[list[Name], Field(max_length=128)] = []
    circle: Name | None = None
    profile_width_point: Name | None = None
    profile_side_sketch: Name | None = None
    profile_bottom_point: Name | None = None
    profile_top_point: Name | None = None

    @model_validator(mode="after")
    def check_section(self):
        profile = [self.profile_width_point, self.profile_side_sketch, self.profile_bottom_point, self.profile_top_point]
        if any(profile) and not all(profile):
            raise ValueError("A plan/side ellipse requires all four profile references")
        if sum([bool(self.circle), bool(self.points), all(profile)]) != 1 or (self.points and len(self.points) < 3):
            raise ValueError("A section requires either at least three points or one circle")
        if len(set(self.points)) != len(self.points):
            raise ValueError("Section points must be unique")
        return self


class CADLoftRequest(CADModel):
    mesh_name: Name
    collection_name: Name = "FORGE_CAD_Bodies"
    sections: Annotated[list[CADLoftSection], Field(min_length=2, max_length=32)]
    circle_segments: Annotated[int, Field(ge=8, le=64)] = 12
    mirror_x: bool = False
    cap_ends: bool = True

    @model_validator(mode="after")
    def matching_rings(self):
        counts = {self.circle_segments if (s.circle or s.profile_width_point) else len(s.points) for s in self.sections}
        if len(counts) != 1:
            raise ValueError("Every loft section must have the same vertex count")
        return self
