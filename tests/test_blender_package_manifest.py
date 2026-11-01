"""The installer must carry every source module imported by the add-on."""

import ast
from pathlib import Path

from scripts.package_blender_addon import MODULES, RESOURCES


def test_installer_includes_every_addon_source_module():
    source = Path(__file__).resolve().parents[1] / "blender-addon" / "majestic_forge"
    assert set(MODULES) == {path.name for path in source.glob("*.py")}
    for name in MODULES:
        ast.parse((source / name).read_text(encoding="utf-8"), filename=name)


def test_installer_includes_original_banner_resource_byte_for_byte():
    root = Path(__file__).resolve().parents[1]
    addon = root / "blender-addon" / "majestic_forge"
    assert set(RESOURCES) == {
        f"resources/{path.name}" for path in (addon / "resources").iterdir() if path.is_file()
    }
    assert (addon / "resources" / "banner.png").read_bytes() == (
        root / "assets" / "Banner.png"
    ).read_bytes()
