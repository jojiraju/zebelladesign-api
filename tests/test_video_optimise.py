"""Reels are converted to a phone-friendly 1080p MP4 on upload; the original upload is kept beside it."""
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from catalog.models import Product
from tests.conftest_catalog import category
from uploads import video

URL = "/api/admin/uploads"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100
SMALL = b"\x00\x00\x00\x18ftypisom" + b"small"


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


@pytest.fixture
def converts(monkeypatch):
    """Stands in for ffmpeg: writes a small 'converted' file and records what it was given."""
    calls = []

    def fake(src: Path, dst: Path):
        calls.append(Path(src).read_bytes())
        Path(dst).write_bytes(SMALL)

    monkeypatch.setattr(video, "transcode", fake)
    return calls


@pytest.fixture
def fails(monkeypatch):
    def broken(src, dst):
        raise video.ConvertError("ffmpeg not installed")

    monkeypatch.setattr(video, "transcode", broken)


def upload(client, data=MP4, name="v.mp4"):
    return client.post(URL, {"file": SimpleUploadedFile(name, data, content_type="video/mp4"), "folder": "products/abc", "kind": "video"}, format="multipart")


def read(path):
    with default_storage.open(path) as fh:
        return fh.read()


# --- upload ---

def test_upload_is_converted_and_original_kept(api_as, converts):
    r = upload(api_as("editor"))
    assert r.status_code == 201, r.data
    path = r.data["path"]
    assert path.startswith("products/abc/") and path.endswith("_v1080.mp4")
    assert read(path) == SMALL
    original = video.original_path(path, "mp4")
    assert original.startswith("products/abc/originals/")
    assert read(original) == MP4
    assert converts == [MP4]


def test_webm_upload_becomes_mp4(api_as, converts):
    r = upload(api_as("editor"), b"\x1a\x45\xdf\xa3" + b"\x00" * 50, "v.webm")
    assert r.status_code == 201 and r.data["path"].endswith("_v1080.mp4")
    assert read(video.original_path(r.data["path"], "webm")).startswith(b"\x1a\x45\xdf\xa3")


def test_failed_conversion_still_saves_the_upload(api_as, fails):
    r = upload(api_as("editor"))
    assert r.status_code == 201, r.data
    assert r.data["path"].endswith(".mp4") and "_v1080" not in r.data["path"]
    assert read(r.data["path"]) == MP4
    assert not default_storage.exists("products/abc/originals")


def test_deleting_a_converted_video_removes_its_original(api_as, converts):
    client = api_as("editor")
    path = upload(client).data["path"]
    original = video.original_path(path, "mp4")
    assert client.delete(f"{URL}?path={path}").status_code == 200
    assert not default_storage.exists(path) and not default_storage.exists(original)


def test_ffmpeg_command_targets_1080p_fast_start():
    args = video.ffmpeg_args(Path("in.mp4"), Path("out.mp4"))
    joined = " ".join(args)
    assert "1080" in joined and "+faststart" in joined and "libx264" in joined
    assert args[-1] == "out.mp4"


# --- existing reels ---

def product_with_video(path, name="Rose Gown"):
    default_storage.save(path, ContentFile(MP4))
    return Product.objects.create(name=name, slug=name.lower().replace(" ", "-"), sku=name[:4], category=category(),
                                  price=250000, status="published", video_path=path)


def test_command_converts_existing_reels_once(converts):
    p = product_with_video("products/p1/old.mp4")
    call_command("optimise_reels")
    p.refresh_from_db()
    assert p.video_path.startswith("products/p1/") and p.video_path.endswith("_v1080.mp4")
    assert read(p.video_path) == SMALL
    assert read(video.original_path(p.video_path, "mp4")) == MP4
    assert default_storage.exists("products/p1/old.mp4")  # left for pages cached before the switch
    call_command("optimise_reels")  # already done: left alone
    assert len(converts) == 1


def test_command_dry_run_changes_nothing(converts):
    p = product_with_video("products/p1/old.mp4")
    call_command("optimise_reels", "--dry-run")
    p.refresh_from_db()
    assert p.video_path == "products/p1/old.mp4" and converts == []


def test_command_keeps_reel_when_conversion_fails(fails):
    p = product_with_video("products/p1/old.mp4")
    call_command("optimise_reels")
    p.refresh_from_db()
    assert p.video_path == "products/p1/old.mp4" and read("products/p1/old.mp4") == MP4
