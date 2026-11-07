from io import BytesIO

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

URL = "/api/admin/uploads"


def png(w=100, h=100, exif=False, name="Family Photo.PNG"):
    buf = BytesIO()
    img = Image.new("RGB", (w, h), "red")
    if exif:
        ex = Image.Exif()
        ex[0x010E] = "secret description"
        img.save(buf, "JPEG", exif=ex)
        return SimpleUploadedFile("cam.jpg", buf.getvalue(), content_type="image/jpeg")
    img.save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def send(client, f, folder="products/abc", kind=None):
    data = {"file": f, "folder": folder}
    if kind:
        data["kind"] = kind
    return client.post(URL, data, format="multipart")


def stored(path):
    with default_storage.open(path) as fh:
        img = Image.open(fh)
        img.load()
        return img


def test_image_is_converted_to_webp(api_as):
    r = send(api_as("editor"), png())
    assert r.status_code == 201, r.data
    assert r.data["path"].startswith("products/abc/") and r.data["path"].endswith(".webp")
    assert r.data["url"].endswith(r.data["path"])
    assert stored(r.data["path"]).format == "WEBP"


def test_stored_name_ignores_client_filename(api_as):
    r = send(api_as("editor"), png(name="../../evil.png"))
    assert r.status_code == 201
    assert "evil" not in r.data["path"] and "family" not in r.data["path"].lower()


def test_large_image_limited_to_2000px(api_as):
    r = send(api_as("editor"), png(3000, 1500))
    assert stored(r.data["path"]).size == (2000, 1000)


def test_small_image_not_enlarged(api_as):
    r = send(api_as("editor"), png(300, 200))
    assert stored(r.data["path"]).size == (300, 200)


def test_metadata_is_stripped(api_as):
    r = send(api_as("editor"), png(exif=True))
    assert r.status_code == 201
    assert not dict(stored(r.data["path"]).getexif())


@pytest.mark.parametrize(
    "name,content,ctype",
    [
        ("empty.jpg", b"", "image/jpeg"),
        ("fake.jpg", b"this is just text, not a picture", "image/jpeg"),
        ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml"),
        ("big.jpg", b"0" * (8 * 1024 * 1024 + 1), "image/jpeg"),
    ],
)
def test_bad_images_rejected_with_message(api_as, name, content, ctype):
    r = send(api_as("editor"), SimpleUploadedFile(name, content, content_type=ctype))
    assert r.status_code == 400
    assert r.data["message"]


def test_gif_rejected(api_as):
    buf = BytesIO()
    Image.new("RGB", (5, 5)).save(buf, "GIF")
    r = send(api_as("editor"), SimpleUploadedFile("a.gif", buf.getvalue(), content_type="image/gif"))
    assert r.status_code == 400


def test_truncated_image_rejected(api_as):
    buf = BytesIO()
    Image.effect_noise((500, 500), 50).convert("RGB").save(buf, "PNG")
    r = send(api_as("editor"), SimpleUploadedFile("t.png", buf.getvalue()[:2000], content_type="image/png"))
    assert r.status_code == 400
    assert r.data["message"]


def test_decompression_bomb_rejected(api_as):
    r = send(api_as("editor"), png(8000, 8000))
    assert r.status_code == 400
    assert "too large" in r.data["message"].lower()


def test_missing_file_is_400(api_as):
    assert api_as("editor").post(URL, {"folder": "products/a"}, format="multipart").status_code == 400


MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100


def test_mp4_stored_unchanged(api_as):
    r = send(api_as("editor"), SimpleUploadedFile("v.mp4", MP4, content_type="video/mp4"), kind="video")
    assert r.status_code == 201
    assert r.data["path"].endswith(".mp4")
    with default_storage.open(r.data["path"]) as fh:
        assert fh.read() == MP4


def test_webm_signature_accepted(api_as):
    f = SimpleUploadedFile("v.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 50, content_type="video/webm")
    r = send(api_as("editor"), f, kind="video")
    assert r.status_code == 201 and r.data["path"].endswith(".webm")


def test_fake_video_rejected(api_as):
    r = send(api_as("editor"), SimpleUploadedFile("v.mp4", b"not a video at all", content_type="video/mp4"), kind="video")
    assert r.status_code == 400


def test_oversize_video_rejected(api_as):
    f = SimpleUploadedFile("v.mp4", MP4 + b"\x00" * (50 * 1024 * 1024), content_type="video/mp4")
    assert send(api_as("editor"), f, kind="video").status_code == 400


@pytest.mark.parametrize("folder", ["../x", "/etc", "secrets/x", "products/../../x", "", "products\\x"])
def test_bad_folders_rejected(api_as, folder):
    assert send(api_as("editor"), png(), folder=folder).status_code == 400


@pytest.mark.parametrize("folder", ["products/9f8e-1", "categories", "collections", "content/banners", "content/hero"])
def test_used_folders_accepted(api_as, folder):
    assert send(api_as("editor"), png(), folder=folder).status_code == 201


def test_delete_removes_file(api_as):
    client = api_as("editor")
    path = send(client, png()).data["path"]
    assert default_storage.exists(path)
    assert client.delete(URL + "?path=" + path).status_code == 200
    assert not default_storage.exists(path)


def test_delete_missing_file_is_ok(api_as):
    assert api_as("editor").delete(URL + "?path=products/abc/gone.webp").status_code == 200


@pytest.mark.parametrize("path", ["../settings.py", "/etc/passwd", "products/../../x.webp", "secrets/a.webp", ""])
def test_delete_bad_path_rejected(api_as, path):
    assert api_as("editor").delete(URL + "?path=" + path).status_code == 400


def test_permissions(api_as, anon):
    assert send(api_as("fulfillment"), png()).status_code == 403
    assert send(api_as(None), png()).status_code == 403
    assert send(anon, png()).status_code == 401
