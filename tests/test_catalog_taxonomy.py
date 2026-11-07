import pytest

from audit.models import AuditLog
from catalog.models import Category

URL = "/api/admin/categories"
BASE = {"name": "Festive", "slug": "festive", "description": "", "imageUrl": "", "order": 0, "visible": True, "seoTitle": "", "seoDescription": ""}


@pytest.fixture
def editor(api_as):
    return api_as("editor")


def test_id_is_slug(editor):
    r = editor.post(URL, BASE)
    assert r.status_code == 201, r.data
    assert r.data["id"] == "festive"
    assert r.data["seoTitle"] == ""
    assert isinstance(r.data["createdAt"], int)


def test_duplicate_slug_has_readable_message(editor):
    editor.post(URL, BASE)
    r = editor.post(URL, BASE)
    assert r.status_code == 400
    assert '"festive" already exists' in r.data["message"]


def test_slug_cannot_change(editor):
    editor.post(URL, BASE)
    assert editor.patch(f"{URL}/festive", {"slug": "other"}).status_code == 400
    assert editor.patch(f"{URL}/festive", {"slug": "festive", "name": "New"}).status_code == 200
    assert Category.objects.get(pk="festive").name == "New"


def test_image_url_round_trip_stores_path(editor, settings):
    url = settings.MEDIA_URL + "categories/a.webp"
    r = editor.post(URL, {**BASE, "imageUrl": url})
    assert r.data["imageUrl"] == url
    assert Category.objects.get(pk="festive").image_url == "categories/a.webp"


def test_blank_order_becomes_zero(editor):
    r = editor.post(URL, {**BASE, "order": None})
    assert r.status_code == 201
    assert r.data["order"] == 0


def test_list_follows_order_field(editor):
    editor.post(URL, {**BASE, "slug": "b", "order": 2})
    editor.post(URL, {**BASE, "slug": "a", "order": 1})
    r = editor.get(URL)
    assert r.data["count"] == 2
    assert [x["id"] for x in r.data["results"]] == ["a", "b"]


def test_writes_are_audited(editor):
    editor.post(URL, BASE)
    editor.patch(f"{URL}/festive", {"name": "N"})
    editor.delete(f"{URL}/festive")
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"categories.create", "categories.update", "categories.delete"} <= actions


def test_collection_has_featured(editor):
    r = editor.post("/api/admin/collections", {**BASE, "featured": True})
    assert r.status_code == 201
    assert r.data["featured"] is True
    assert AuditLog.objects.filter(action="collections.create").exists()


def test_all_staff_can_read_but_only_catalog_can_write(api_as, anon):
    fulfil = api_as("fulfillment")
    assert fulfil.get(URL).status_code == 200
    assert fulfil.post(URL, BASE).status_code == 403
    assert api_as(None).get(URL).status_code == 403
    assert anon.get(URL).status_code == 401
