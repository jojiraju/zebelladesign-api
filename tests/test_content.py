from datetime import timedelta

import pytest
from django.utils import timezone

from audit.models import AuditLog
from content.models import ContentDocument, NewsletterSubscriber


@pytest.fixture
def editor(api_as):
    return api_as("editor")


@pytest.mark.parametrize("url", ["/api/admin/content/homepage", "/api/admin/content/settings"])
def test_empty_document_is_empty_object(editor, url):
    r = editor.get(url)
    assert r.status_code == 200
    assert r.data == {}


def test_homepage_round_trip_stores_paths(editor, settings):
    url = settings.MEDIA_URL + "content/hero/a.webp"
    body = {"hero": {"imageUrl": url, "heading": "Hi", "textInImage": True}, "featuredCollections": [{"title": "T", "imageUrl": url}], "featuredProductIds": ["p1"]}
    r = editor.put("/api/admin/content/homepage", body)
    assert r.status_code == 200, r.data
    assert r.data == body
    assert editor.get("/api/admin/content/homepage").data == body
    stored = ContentDocument.objects.get(key="homepage").data
    assert stored["hero"]["imageUrl"] == "content/hero/a.webp"
    assert stored["featuredCollections"][0]["imageUrl"] == "content/hero/a.webp"


def test_saving_twice_is_stable(editor, settings):
    url = settings.MEDIA_URL + "content/a.webp"
    first = editor.put("/api/admin/content/homepage", {"hero": {"imageUrl": url}}).data
    second = editor.put("/api/admin/content/homepage", first).data
    assert second["hero"]["imageUrl"] == url


def test_settings_keys_survive(editor):
    body = {"shippingMethods": [{"id": "standard", "fee": 9900, "freeAbove": None}], "pincodeCheck": {"enabled": False}, "taxInclusiveRatePercent": 5}
    assert editor.put("/api/admin/content/settings", body).data == body


@pytest.mark.parametrize("body", [[1, 2], "text", 5])
def test_non_object_rejected(editor, body):
    assert editor.put("/api/admin/content/homepage", body).status_code == 400


def test_audit_action_names(editor):
    editor.put("/api/admin/content/homepage", {})
    editor.put("/api/admin/content/settings", {})
    assert AuditLog.objects.get(action="homepageContent.main.update").target == "homepageContent/main"
    assert AuditLog.objects.get(action="settings.store.update").target == "settings/store"


def test_content_permissions(api_as):
    fulfil = api_as("fulfillment")
    assert fulfil.get("/api/admin/content/homepage").status_code == 403
    assert fulfil.put("/api/admin/content/homepage", {}).status_code == 403


BANNER = {"heading": "Sale", "description": "", "ctaLabel": "Shop", "href": "/shop", "desktopImage": "", "mobileImage": "", "status": "draft", "startsAt": None, "endsAt": None, "order": None}


def test_banner_crud(editor, settings):
    url = settings.MEDIA_URL + "content/banners/a.webp"
    r = editor.post("/api/admin/banners", {**BANNER, "desktopImage": url})
    assert r.status_code == 201, r.data
    assert r.data["desktopImage"] == url
    assert r.data["ctaLabel"] == "Shop"
    assert r.data["startsAt"] is None
    assert r.data["order"] == 0
    bid = r.data["id"]
    assert editor.patch(f"/api/admin/banners/{bid}", {"startsAt": 1762500000000}).data["startsAt"] == 1762500000000
    assert editor.delete(f"/api/admin/banners/{bid}").status_code == 204
    assert {"banners.create", "banners.update", "banners.delete"} <= set(AuditLog.objects.values_list("action", flat=True))


def test_banner_needs_heading(editor):
    assert editor.post("/api/admin/banners", {**BANNER, "heading": ""}).status_code == 400


AD = {"title": "Style more, spend less", "desktopImage": "", "mobileImage": "", "href": "/shop", "status": "draft", "startsAt": None, "endsAt": None, "order": None}


def test_advertisement_crud(editor, settings):
    url = settings.MEDIA_URL + "content/ads/a.webp"
    r = editor.post("/api/admin/advertisements", {**AD, "desktopImage": url, "status": "published"})
    assert r.status_code == 201, r.data
    assert r.data["desktopImage"] == url and r.data["mobileImage"] == ""
    assert r.data["order"] == 0
    aid = r.data["id"]
    assert editor.patch(f"/api/admin/advertisements/{aid}", {"href": "/sale"}).data["href"] == "/sale"
    assert editor.delete(f"/api/admin/advertisements/{aid}").status_code == 204
    assert {"advertisements.create", "advertisements.update", "advertisements.delete"} <= set(AuditLog.objects.values_list("action", flat=True))


def test_advertisement_rules(editor):
    assert editor.post("/api/admin/advertisements", {**AD, "title": ""}).status_code == 400
    # Publishing needs a picture; a draft may be saved without one.
    assert editor.post("/api/admin/advertisements", {**AD, "status": "published"}).status_code == 400
    assert editor.post("/api/admin/advertisements", AD).status_code == 201
    assert editor.post("/api/admin/advertisements", {**AD, "startsAt": 1762500000000, "endsAt": 1762400000000}).status_code == 400


def test_testimonial_defaults(editor):
    r = editor.post("/api/admin/testimonials", {"name": "A", "quote": "Nice"})
    assert r.status_code == 201, r.data
    assert r.data["verified"] is False
    assert r.data["status"] == "draft"


def test_newsletter_read_only_newest_first(api_as):
    NewsletterSubscriber.objects.create(email="old@x.com", source="footer", created_at=timezone.now() - timedelta(minutes=1))
    NewsletterSubscriber.objects.create(email="new@x.com")
    client = api_as("admin")
    r = client.get("/api/admin/newsletter")
    assert [s["email"] for s in r.data["results"]] == ["new@x.com", "old@x.com"]
    assert isinstance(r.data["results"][0]["createdAt"], int)
    assert client.post("/api/admin/newsletter", {"email": "a@x.com"}).status_code == 405
    assert api_as("editor").get("/api/admin/newsletter").status_code == 403


def test_load_policies_fills_only_empty_policies():
    from django.core.management import call_command

    ContentDocument.objects.update_or_create(pk="store_settings", defaults={"data": {"policies": {"shipping": "<p>Mine</p>", "returns": "  "}, "footer": {"description": "kept"}}})
    call_command("load_policies")
    data = ContentDocument.objects.get(pk="store_settings").data
    assert data["policies"]["shipping"] == "<p>Mine</p>"
    assert all(data["policies"][k].strip().startswith("<p>") for k in ("returns", "privacy", "terms"))
    assert data["footer"] == {"description": "kept"}
