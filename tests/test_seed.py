from io import StringIO

import pytest
from django.core.files.storage import default_storage
from django.core.management import CommandError, call_command

from accounts.models import User
from catalog.models import Category, Collection, Coupon, InventoryMovement, Product, Variant
from content.models import Banner, ContentDocument, NewsletterSubscriber
from content import models as content_models
from orders.models import Order
from reports.models import ProductEvent
from reports.services import daily_stats


@pytest.fixture(autouse=True)
def _debug_on(settings):
    settings.DEBUG = True  # pytest-django turns it off by default, and the command refuses without it.


def seed(**kw):
    out = StringIO()
    call_command("seed_demo", password="seed-pass-for-tests-1", stdout=out, **kw)
    return out.getvalue()


def test_seed_produces_a_complete_dataset():
    seed()
    assert set(User.objects.exclude(role=None).values_list("role", flat=True)) == {"admin", "editor", "fulfillment"}
    assert set(Order.objects.values_list("fulfillment_status", flat=True)) == {
        "awaiting_payment", "processing", "packed", "shipped", "delivered", "cancelled",
    }
    assert ProductEvent.objects.count() >= 3000
    assert Product.objects.count() >= 20
    assert Variant.objects.filter(reserved__gt=0).exists()
    assert InventoryMovement.objects.exists()
    assert Category.objects.exists() and Collection.objects.filter(featured=True).exists()
    assert Coupon.objects.filter(code="WELCOME10").exists()
    assert Banner.objects.count() == 4 and content_models.Testimonial.objects.count() == 6
    assert NewsletterSubscriber.objects.exists()
    assert ContentDocument.objects.filter(pk="store_settings").exists()
    assert ContentDocument.objects.get(pk="homepage").data["hero"]["heading"]
    assert daily_stats(30)
    assert Product.objects.filter(is_demo=True).count() == Product.objects.count()
    assert Order.objects.filter(is_demo=True).count() == Order.objects.count()


def test_seeded_staff_can_log_in(anon):
    seed()
    r = anon.post("/api/auth/login", {"email": "admin@zebelladesigns.example", "password": "seed-pass-for-tests-1"})
    assert r.status_code == 200
    assert r.data["user"]["role"] == "admin"


def test_seeded_customers_cannot_log_in(anon):
    seed()
    customer = User.objects.filter(role=None).first()
    assert not customer.has_usable_password()


def test_order_totals_add_up():
    seed()
    for order in Order.objects.prefetch_related("items")[:50]:
        assert order.subtotal == sum(i.line_total for i in order.items.all())
        assert order.total == order.subtotal - order.discount + order.shipping


def test_running_twice_does_not_duplicate():
    seed()
    counts = (Product.objects.count(), User.objects.count(), Banner.objects.count(), Coupon.objects.count(), NewsletterSubscriber.objects.count())
    seed()
    assert counts == (Product.objects.count(), User.objects.count(), Banner.objects.count(), Coupon.objects.count(), NewsletterSubscriber.objects.count())


def test_refuses_without_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="--force"):
        seed()
    assert Product.objects.count() == 0


def test_force_overrides_refusal(settings):
    settings.DEBUG = False
    seed(force=True)
    assert Product.objects.exists()


def test_password_not_printed():
    assert "seed-pass-for-tests-1" not in seed()


def test_sample_images_copied_to_media():
    seed()
    product = Product.objects.exclude(images=[]).first()
    assert default_storage.exists(product.images[0]["path"])


def test_api_serves_seeded_data(api_as, settings):
    seed()
    client = api_as("admin")
    product = client.get("/api/admin/products", {"limit": 1}).data["results"][0]
    assert product["images"][0]["url"].startswith(settings.MEDIA_URL)
    assert client.get("/api/admin/content/homepage").data["hero"]["imageUrl"].startswith(settings.MEDIA_URL)
    assert client.get("/api/admin/orders", {"limit": 1}).data["count"] > 100
