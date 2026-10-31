import importlib
import io
import os
import sys
import time
from types import ModuleType, SimpleNamespace

import pytest
from PIL import Image
from test_blender_images import ROOT


@pytest.fixture
def creative_module(monkeypatch):
    package = ModuleType("forge_native_test")
    package.__path__ = [str(ROOT / "blender-addon/majestic_forge")]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace())
    module = importlib.import_module("forge_native_test.creative")
    yield module
    for name in list(sys.modules):
        if name.startswith("forge_native_test."):
            del sys.modules[name]


@pytest.fixture
def job(creative_module, tmp_path):
    service = creative_module.CreativeAutomation(tmp_path / "renders")
    identity = "a"*32
    folder = service.root / identity
    folder.mkdir(parents=True)
    with io.BytesIO() as stream:
        Image.new("RGB", (64, 64), (20, 30, 40)).save(stream, format="PNG")
        blob = stream.getvalue()
    path = folder / "frame_0001.png"
    path.write_bytes(blob)
    record = {"process": SimpleNamespace(poll=lambda: 0), "folder": folder,
        "start": 1, "end": 1, "width": 64, "height": 64, "cancelled": False,
        "scene": "Disposable", "created_monotonic": time.monotonic()}
    service.jobs[identity] = record
    return service, identity, record, path


def test_completed_render_owned_image_and_status_unchanged(job):
    service, identity, record, path = job
    before = service.job_info(identity)
    image = service.render_image(identity)
    assert image["job_id"] == identity and image["frame"] == 1
    assert image["capture_method"] == "render_job"
    assert service.job_info(identity) == before
    assert path.exists() and record["process"].poll() == 0


@pytest.mark.parametrize("condition,code", [("running", "render_incomplete"),
    ("failed", "render_failed"), ("cancelled", "render_cancelled"),
    ("missing", "render_incomplete"), ("expired", "job_expired"),
    ("malformed", "invalid_image"), ("cross_session", "job_not_found"),
    ("traversal", "invalid_arguments"), ("out_of_range", "invalid_arguments"),
    ("oversized", "image_too_large")])
def test_render_retrieval_rejects_unavailable_or_invalid_jobs(creative_module, job, condition, code):
    service, identity, record, path = job
    frame = None
    if condition in {"running", "failed"}:
        record["process"] = SimpleNamespace(poll=lambda: None if condition == "running" else 1)
    elif condition == "cancelled":
        record["cancelled"] = True
    elif condition == "expired":
        record["created_monotonic"] -= 86401
    elif condition == "missing":
        path.unlink()
    elif condition == "malformed":
        path.write_bytes(b"not png"*10)
    elif condition == "cross_session":
        identity = "b"*32
    elif condition == "traversal":
        identity = "../frame_0001.png"
    elif condition == "out_of_range":
        frame = 2
    elif condition == "oversized":
        with path.open("wb") as stream:
            stream.truncate(16*1024*1024+1)
    with pytest.raises(creative_module.ImageError) as error:
        service.render_image(identity, frame)
    assert error.value.code == code


def test_render_retrieval_rejects_unrelated_folder_and_hardlinks(creative_module, job, tmp_path):
    service, identity, record, path = job
    original = record["folder"]
    record["folder"] = tmp_path
    with pytest.raises(creative_module.ImageError) as error:
        service.render_image(identity)
    assert error.value.code == "image_access_denied"
    record["folder"] = original
    other = tmp_path / "unrelated.png"
    path.rename(other)
    os.link(other, path)
    with pytest.raises(creative_module.ImageError) as error:
        service.render_image(identity)
    assert error.value.code == "image_access_denied"


def test_render_retrieval_rejects_symlink(creative_module, job, tmp_path):
    service, identity, record, path = job
    other = tmp_path / "unrelated.png"
    path.rename(other)
    try:
        path.symlink_to(other)
    except OSError:
        pytest.skip("Symlink creation is unavailable for this account")
    with pytest.raises(creative_module.ImageError) as error:
        service.render_image(identity)
    assert error.value.code == "image_access_denied"
