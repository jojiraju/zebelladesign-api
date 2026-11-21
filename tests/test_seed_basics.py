from io import StringIO

from django.core.management import call_command

from catalog.models import Category, Collection, Product
from orders.models import Order
from tests.conftest_catalog import product_body

CATEGORIES = {"anarkalis", "frocks", "salwar-sets", "cord-sets", "gowns"}
COLLECTIONS = {"christmas-collection", "top-bottom-sets", "frocks", "salwar-sets", "festive-wear", "signature-collection"}


def seed():
    call_command("seed_basics", stdout=StringIO())


def test_creates_categories_and_collections_only():
    seed()
    assert set(Category.objects.values_list("pk", flat=True)) == CATEGORIES
    assert set(Collection.objects.values_list("pk", flat=True)) == COLLECTIONS
    assert Product.objects.count() == 0
    assert Order.objects.count() == 0


def test_order_and_visibility_are_set():
    seed()
    assert list(Category.objects.values_list("pk", flat=True)) == ["anarkalis", "frocks", "salwar-sets", "cord-sets", "gowns"]
    assert not Category.objects.filter(visible=False).exists()
    assert Collection.objects.filter(featured=True).count() == 3


def test_no_images_are_referenced():
    seed()
    assert not Category.objects.exclude(image_url="").exists()
    assert not Collection.objects.exclude(image_url="").exists()


def test_running_twice_keeps_your_edits_and_adds_no_duplicates():
    seed()
    Category.objects.filter(pk="gowns").update(name="Evening Gowns", order=99)
    Category.objects.filter(pk="frocks").delete()
    seed()
    assert Category.objects.count() == 5
    gowns = Category.objects.get(pk="gowns")
    assert (gowns.name, gowns.order) == ("Evening Gowns", 99)


def test_works_with_debug_off(settings):
    settings.DEBUG = False
    seed()
    assert Category.objects.exists()


def test_a_product_can_be_created_right_after(api_as):
    seed()
    r = api_as("admin").post("/api/admin/products", product_body(categoryId="anarkalis", collectionIds=["festive-wear"]))
    assert r.status_code == 201, r.data
    assert r.data["categoryId"] == "anarkalis"
    assert r.data["collectionIds"] == ["festive-wear"]


def test_seed_basics_adds_shipping_defaults_once():
    from content.models import ContentDocument

    seed()
    data = ContentDocument.objects.get(pk="store_settings").data
    assert data["shippingMethods"][0] == {"id": "standard", "label": "Standard Delivery", "fee": 9900, "freeAbove": 299900, "eta": "5–8 business days"}
    assert data["taxInclusiveRatePercent"] == 5
    ContentDocument.objects.filter(pk="store_settings").update(data={"shippingMethods": [{"id": "x", "label": "X", "fee": 1, "eta": ""}], "footer": {"description": "mine"}})
    seed()
    data = ContentDocument.objects.get(pk="store_settings").data
    assert data["shippingMethods"][0]["id"] == "x" and data["footer"] == {"description": "mine"} and data["taxInclusiveRatePercent"] == 5
