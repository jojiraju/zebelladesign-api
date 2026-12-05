from io import StringIO
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import CommandError, call_command

from accounts.models import User
from audit.models import AuditLog
from catalog.models import Category, Collection, Coupon, InventoryMovement, Product, Variant
from content.models import Banner, ContentDocument, NewsletterSubscriber
from content import models as content_models
from orders.models import Order, OrderItem, Refund
from reports.models import ProductEvent

PASSWORD = "seed-pass-for-tests-1"
ALL_CONTENT = [
    Category, Collection, Coupon, InventoryMovement, Product, Variant, Banner, ContentDocument, NewsletterSubscriber,
    content_models.Testimonial, Order, OrderItem, Refund, ProductEvent, AuditLog,
]


@pytest.fixture(autouse=True)
def _debug_on(settings):
    settings.DEBUG = True


@pytest.fixture
def seeded():
    call_command("seed_demo", password=PASSWORD, stdout=StringIO())


def reset(**kw):
    out = StringIO()
    call_command("reset_content", stdout=out, **kw)
    return out.getvalue()


def test_all_content_is_removed(seeded):
    assert all(model.objects.exists() for model in ALL_CONTENT if model is not Refund)
    reset(yes=True)
    assert {m.__name__: m.objects.count() for m in ALL_CONTENT} == {m.__name__: 0 for m in ALL_CONTENT}


def test_content_added_by_hand_is_removed_too(seeded, api_as):
    from tests.conftest_catalog import product_body

    assert api_as("admin").post("/api/admin/products", product_body(slug="mine", name="Mine")).status_code == 201
    reset(yes=True)
    assert Product.objects.count() == 0


def test_customers_go_but_staff_logins_stay(seeded, anon):
    reset(yes=True)
    assert not User.objects.filter(role=None).exists()
    assert set(User.objects.values_list("role", flat=True)) == {"admin", "editor", "fulfillment"}
    r = anon.post("/api/auth/login", {"email": "admin@zebelladesigns.example", "password": PASSWORD})
    assert r.status_code == 200


def test_uploaded_and_sample_files_are_removed(seeded):
    name = default_storage.save("products/x/a.webp", ContentFile(b"x"))
    assert default_storage.exists(name)
    reset(yes=True)
    assert not default_storage.exists(name)
    assert not default_storage.exists("demo/art/hero-banner.webp")


def test_only_files_inside_media_are_touched(seeded, settings, tmp_path):
    outside = Path(settings.MEDIA_ROOT).parent / "zebella-outside-media.txt"
    outside.write_text("keep")
    try:
        reset(yes=True)
        assert outside.read_text() == "keep"
    finally:
        outside.unlink()


def test_needs_confirmation(seeded):
    with pytest.raises(CommandError, match="--yes"):
        reset()
    assert Product.objects.exists()


def test_refuses_without_debug(seeded, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="--force"):
        reset(yes=True)
    assert Product.objects.exists()


def test_refuses_on_cloud_storage(seeded, settings):
    settings.STORAGE_BACKEND = "s3"
    with pytest.raises(CommandError, match="S3"):
        reset(yes=True)
    assert Product.objects.exists()


def test_empty_system_still_serves_the_panel(seeded, api_as):
    reset(yes=True)
    client = api_as("admin")
    for path in ["products", "categories", "collections", "coupons", "banners", "advertisements", "testimonials", "orders", "inventory/movements", "events", "newsletter", "audit-logs"]:
        r = client.get(f"/api/admin/{path}")
        assert r.status_code == 200, path
        assert r.data["count"] == 0, path
    assert client.get("/api/admin/content/homepage").data == {}
    assert client.get("/api/admin/content/settings").data == {}
    assert client.get("/api/admin/stats/daily").data == []
    assert len(client.get("/api/admin/users").data["users"]) == 4


def test_seed_can_run_again_afterwards(seeded):
    reset(yes=True)
    call_command("seed_demo", password=PASSWORD, stdout=StringIO())
    assert Product.objects.exists()
