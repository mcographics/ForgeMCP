# SPDX-License-Identifier: MIT
"""Validated resource limits for read-only Blender geometry inspection."""

from __future__ import annotations

from dataclasses import dataclass

MAX_GEOMETRY_ELEMENTS = 5_000_000
MAX_SOURCE_TRIANGLES = 5_000_000
MAX_MESH_CORNERS = 15_000_000
MAX_PAGE_ITEMS = 256
MAX_PAGE_FACE_CORNERS = 32_768
MAX_DIAGNOSTIC_MEMORY_MIB = 4_096
MIN_DIAGNOSTIC_MEMORY_MIB = 256
DEFAULT_DIAGNOSTIC_MEMORY_MIB = 1_024
MAX_DIAGNOSTIC_SECONDS = 1_200
MAX_ACTIVE_DIAGNOSTIC_JOBS = 1
MAX_RETAINED_DIAGNOSTIC_JOBS = 16
DIAGNOSTIC_JOB_RETENTION_SECONDS = 600
MAX_DUPLICATE_DETECTION_VERTICES = 100_000


@dataclass(frozen=True)
class GeometryLimits:
    """Independent category limits with a hard five-million element ceiling."""

    vertices: int = MAX_GEOMETRY_ELEMENTS
    edges: int = MAX_GEOMETRY_ELEMENTS
    faces: int = MAX_GEOMETRY_ELEMENTS
    evaluated_triangles: int = MAX_GEOMETRY_ELEMENTS
    memory_mib: int = DEFAULT_DIAGNOSTIC_MEMORY_MIB
    time_seconds: int = MAX_DIAGNOSTIC_SECONDS

    def __post_init__(self) -> None:
        for category in ("vertices", "edges", "faces", "evaluated_triangles"):
            value = getattr(self, category)
            if type(value) is not int or not 1 <= value <= MAX_GEOMETRY_ELEMENTS:
                raise ValueError(f"{category} capacity must be from 1 to {MAX_GEOMETRY_ELEMENTS}")
        if type(self.memory_mib) is not int or not MIN_DIAGNOSTIC_MEMORY_MIB <= self.memory_mib <= MAX_DIAGNOSTIC_MEMORY_MIB:
            raise ValueError(
                f"diagnostic memory must be from {MIN_DIAGNOSTIC_MEMORY_MIB} to "
                f"{MAX_DIAGNOSTIC_MEMORY_MIB} MiB"
            )
        if type(self.time_seconds) is not int or not 1 <= self.time_seconds <= MAX_DIAGNOSTIC_SECONDS:
            raise ValueError(f"diagnostic time must be from 1 to {MAX_DIAGNOSTIC_SECONDS} seconds")

    @classmethod
    def from_preferences(cls, preferences=None) -> GeometryLimits:
        if preferences is None:
            return cls()
        return cls(
            vertices=getattr(preferences, "geometry_max_vertices", MAX_GEOMETRY_ELEMENTS),
            edges=getattr(preferences, "geometry_max_edges", MAX_GEOMETRY_ELEMENTS),
            faces=getattr(preferences, "geometry_max_faces", MAX_GEOMETRY_ELEMENTS),
            evaluated_triangles=getattr(
                preferences, "geometry_max_evaluated_triangles", MAX_GEOMETRY_ELEMENTS
            ),
            memory_mib=getattr(
                preferences, "geometry_diagnostic_memory_mib", DEFAULT_DIAGNOSTIC_MEMORY_MIB
            ),
            time_seconds=getattr(
                preferences, "geometry_diagnostic_time_seconds", MAX_DIAGNOSTIC_SECONDS
            ),
        )

    def category_limit(self, category: str) -> int:
        if category not in {"vertices", "edges", "faces", "evaluated_triangles"}:
            raise ValueError("unknown geometry category")
        return getattr(self, category)

    def check_counts(self, *, vertices: int, edges: int, faces: int) -> None:
        for category, count in (
            ("vertices", vertices),
            ("edges", edges),
            ("faces", faces),
        ):
            if count > self.category_limit(category):
                raise ValueError(
                    f"{category} count {count} exceeds configured limit "
                    f"{self.category_limit(category)}"
                )


def active_geometry_limits() -> GeometryLimits:
    """Read limits from this add-on's user preferences, falling back to safe defaults."""
    try:
        import bpy

        addon = bpy.context.preferences.addons.get("majestic_forge")
        return GeometryLimits.from_preferences(addon.preferences if addon else None)
    except (AttributeError, RuntimeError):
        return GeometryLimits()


def estimate_diagnostic_memory_mib(
    *, vertices: int, edges: int, faces: int, corners: int, triangles: int = 0,
    duplicate_detection: bool = False
) -> int:
    """Conservative transient-memory estimate for packed snapshots and analysis arrays."""
    # Snapshot buffers: float32 coordinates, edge endpoint indices, loop vertex/edge
    # indices, polygon starts/counts/areas/material/smooth flags. Analysis buffers:
    # union-find, degrees, incidence, winding, component face counts and face stamps.
    snapshot_bytes = 12 * vertices + 8 * edges + 8 * corners + 17 * faces + 12 * triangles
    # Union-find, face incidence, boundary components, and closed-shell orientation sums.
    analysis_bytes = 47 * vertices + 2 * edges + 4 * faces
    # Duplicate candidates use Python tuples and a dictionary; that path is separately
    # capped at MAX_DUPLICATE_DETECTION_VERTICES and receives a large per-vertex budget.
    # The bounded exact-face/edge candidate tables reserve up to 96 MiB even when
    # optional vertex duplicate scans are disabled.
    duplicate_bytes = (384 * vertices + 96 * 1024 * 1024) if duplicate_detection else 0
    safety_bytes = 224 * 1024 * 1024
    # One packed source snapshot and one set of analysis arrays coexist in the job.
    # Repair adds its separate mesh/BMesh estimate in estimate_repair_memory_mib.
    return (safety_bytes + snapshot_bytes + analysis_bytes + duplicate_bytes + 1024 * 1024 - 1) // (1024 * 1024)
