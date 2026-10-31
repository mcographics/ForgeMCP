"""The installer must carry every source module imported by the add-on."""

import ast
from pathlib import Path

from scripts.package_blender_addon import MODULES


def test_installer_includes_every_addon_source_module():
    source = Path(__file__).resolve().parents[1] / "blender-addon" / "majestic_forge"
    assert set(MODULES) == {path.name for path in source.glob("*.py")}
    for name in MODULES:
        ast.parse((source / name).read_text(encoding="utf-8"), filename=name)
