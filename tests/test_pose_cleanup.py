"""Exercise the native recipe gate without editing Blender data."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def recipe(monkeypatch):
    package = "_forge_pose_test"
    automation = ModuleType(package + ".automation")
    automation.RecipeError = ValueError
    monkeypatch.setitem(sys.modules, automation.__name__, automation)
    scene = SimpleNamespace(as_pointer=lambda: 5)
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace(context=SimpleNamespace(scene=scene)))
    path = Path(__file__).parents[1] / "blender-addon/majestic_forge/pose_cleanup.py"
    spec = importlib.util.spec_from_file_location(package + ".pose_cleanup", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("mode", ["delete", "eval", None])
def test_reject_unknown_mode_before_access(recipe, mode):
    with pytest.raises(ValueError):
        recipe.PoseCleanup().preview({"mode": mode})


def test_no_cycle_or_build_on_dirty_rig(recipe, monkeypatch):
    monkeypatch.setattr(recipe, "inventory", lambda: ({}, ["link"], [], []))
    for mode in ("cycle", "build_daz", "probe_daz"):
        with pytest.raises(ValueError):
            recipe.PoseCleanup().preview({"mode": mode})


def test_one_use_and_stale_preview(recipe, monkeypatch):
    task = recipe.PoseCleanup()
    frame = 1
    monkeypatch.setattr(recipe, "inventory", lambda: ({"frame": frame}, [], [], []))
    monkeypatch.setattr(
        recipe.bpy,
        "data",
        SimpleNamespace(filepath="Tanya_PoseMaintenance_Test.blend"),
        raising=False,
    )
    key = task.preview({"mode": "cleanup"})["preview_id"]
    with pytest.raises(ValueError):
        task.apply(dict(preview_id=key, confirmation="other"))
    with pytest.raises(ValueError):
        task.apply(dict(preview_id=key, confirmation=key))
    key = task.preview({"mode": "cleanup"})["preview_id"]
    frame = 2
    with pytest.raises(ValueError, match="Stale plan"):
        task.apply(dict(preview_id=key, confirmation=key))


def test_exact_workspace_filter_name(recipe):
    assert recipe.FILTER == "Pose Tanya " + chr(183) + " points only"


def test_interactive_session_never_authorized(recipe, monkeypatch):
    monkeypatch.setattr(recipe.bpy, "app", SimpleNamespace(background=False), raising=False)
    monkeypatch.setattr(
        recipe.bpy,
        "data",
        SimpleNamespace(filepath="Tanya_PoseMaintenance_Test.blend"),
        raising=False,
    )
    with pytest.raises(ValueError, match="background"):
        recipe.context()
