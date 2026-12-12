import pytest

from audit.models import AuditLog
from catalog.models import InventoryMovement, Product, Variant
from tests.conftest_catalog import category, collection, product_body

URL = "/api/admin/products"
IMG = {"url": "https://api.example/media/products/a.webp", "path": "products/a.webp", "alt": "front"}


@pytest.fixture
def editor(api_as):
    return api_as("editor")


def create(client, **over):
    r = client.post(URL, product_body(**over))
    assert r.status_code == 201, r.data
    return r.data


@pytest.mark.parametrize(
    "over,fragment",
    [
        ({"name": "  "}, "Name is required"),
        ({"sku": ""}, "SKU is required"),
        ({"categoryId": ""}, "Choose a category"),
        ({"categoryId": "missing"}, "Choose a category"),
        ({"price": 0}, "price above zero"),
        ({"price": 1000, "salePrice": 1000}, "Sale price must be lower"),
        ({"variants": []}, "at least one"),
        ({"status": "published", "images": []}, "at least one image"),
        ({"collectionIds": ["nope"]}, "collection"),
        ({"variants": [{"id": "m", "sku": "a"}, {"id": "m", "sku": "b"}]}, "same"),
    ],
)
def test_validation_messages(editor, over, fragment):
    r = editor.post(URL, product_body(**over))
    assert r.status_code == 400
    assert fragment in r.data["message"]


def test_create_response_shape(editor):
    collection()
    d = create(editor, collectionIds=["festive"], images=[IMG], videoUrl="")
    assert d["categoryId"] == "dresses" and d["categorySlug"] == "dresses"
    assert d["collectionIds"] == ["festive"]
    assert d["variants"][0]["id"] == "m"
    assert d["variants"][0]["reserved"] == 0
    assert d["images"][0]["path"] == "products/a.webp"
    assert d["soldCount"] == 0
    assert isinstance(d["id"], str)
    assert isinstance(d["createdAt"], int)


def test_images_store_paths_only(editor):
    d = create(editor, images=[IMG])
    assert Product.objects.get(pk=d["id"]).images == [{"path": "products/a.webp", "alt": "front"}]


def test_blank_slug_is_generated(editor):
    assert create(editor, name="Rose Gown Red")["slug"] == "rose-gown-red"


def test_duplicate_slug_is_rejected(editor):
    create(editor, slug="rose")
    r = editor.post(URL, product_body(slug="rose"))
    assert r.status_code == 400
    assert "rose" in r.data["message"]


def test_create_logs_initial_stock_only_for_stocked_variants(editor):
    d = create(editor, variants=[{"id": "m", "sku": "a", "stock": 5}, {"id": "l", "sku": "b", "stock": 0}])
    moves = list(InventoryMovement.objects.filter(product_id=d["id"]))
    assert [(m.variant_key, m.delta, m.reason) for m in moves] == [("m", 5, "initial stock")]


def test_create_ignores_reserved_and_sold(editor):
    d = create(editor, soldCount=44, variants=[{"id": "m", "sku": "a", "stock": 1, "reserved": 9}])
    assert d["soldCount"] == 0
    assert d["variants"][0]["reserved"] == 0


def test_stale_form_cannot_overwrite_live_stock(editor):
    d = create(editor)
    Variant.objects.filter(product_id=d["id"], key="m").update(stock=3, reserved=1)
    Product.objects.filter(pk=d["id"]).update(sold_count=7)
    body = product_body(slug=d["slug"], soldCount=999, variants=[{"id": "m", "sku": "NEW", "stock": 50, "reserved": 0}])
    r = editor.put(f"{URL}/{d['id']}", body)
    assert r.status_code == 200, r.data
    assert r.data["variants"][0] == {**r.data["variants"][0], "sku": "NEW", "stock": 3, "reserved": 1}
    assert r.data["soldCount"] == 7


def test_new_variant_on_update_starts_at_zero(editor):
    d = create(editor)
    body = product_body(slug=d["slug"], variants=[{"id": "m", "sku": "a"}, {"id": "l", "sku": "b", "stock": 50}])
    r = editor.put(f"{URL}/{d['id']}", body)
    assert [(v["id"], v["stock"]) for v in r.data["variants"]] == [("m", 5), ("l", 0)]


def test_removing_held_variant_is_rejected(editor):
    d = create(editor)
    Variant.objects.filter(product_id=d["id"], key="m").update(reserved=1)
    r = editor.put(f"{URL}/{d['id']}", product_body(slug=d["slug"], variants=[{"id": "l", "sku": "b"}]))
    assert r.status_code == 400
    assert Variant.objects.filter(product_id=d["id"], key="m").exists()


def test_removing_free_variant_works(editor):
    d = create(editor)
    r = editor.put(f"{URL}/{d['id']}", product_body(slug=d["slug"], variants=[{"id": "l", "sku": "b"}]))
    assert [v["id"] for v in r.data["variants"]] == ["l"]


def test_patch_status_audited(editor):
    d = create(editor)
    r = editor.patch(f"{URL}/{d['id']}", {"status": "archived"})
    assert r.status_code == 200
    log = AuditLog.objects.get(action="product.status")
    assert log.target == d["id"] and log.detail == {"next": "archived"}


def test_patch_cannot_publish_without_images(editor):
    d = create(editor)
    r = editor.patch(f"{URL}/{d['id']}", {"status": "published"})
    assert r.status_code == 400
    assert Product.objects.get(pk=d["id"]).status == "draft"


def test_update_is_audited(editor):
    d = create(editor)
    editor.put(f"{URL}/{d['id']}", product_body(slug=d["slug"]))
    assert AuditLog.objects.filter(action="product.create").exists()
    assert AuditLog.objects.filter(action="product.update").exists()


def test_deleting_category_in_use_is_409(editor):
    create(editor)
    r = editor.delete("/api/admin/categories/dresses")
    assert r.status_code == 409
    assert r.data["message"]


def test_live_product_must_be_archived_before_delete(editor):
    d = create(editor)
    r = editor.delete(f"{URL}/{d['id']}")
    assert r.status_code == 409 and "Archive" in r.data["message"]
    assert Product.objects.filter(pk=d["id"]).exists()


def test_archived_never_ordered_product_is_deleted_for_good(editor):
    d = create(editor, status="archived")
    r = editor.delete(f"{URL}/{d['id']}")
    assert r.status_code == 204
    assert not Product.objects.filter(pk=d["id"]).exists() and not Variant.objects.filter(product_id=d["id"]).exists()
    assert AuditLog.objects.filter(action="product.delete", target=d["id"]).exists()


@pytest.mark.parametrize("payment", ["paid", "pending", "failed"])
def test_ordered_product_is_never_deleted(editor, payment):
    from tests.conftest_orders import make_order

    product = make_order(payment=payment).items.get().product
    Product.objects.filter(pk=product.pk).update(status="archived")
    r = editor.delete(f"{URL}/{product.pk}")
    assert r.status_code == 409 and "order" in r.data["message"]
    assert Product.objects.filter(pk=product.pk).exists()


def test_viewer_cannot_delete(api_as, editor):
    d = create(editor, status="archived")
    assert api_as("fulfillment").delete(f"{URL}/{d['id']}").status_code == 403


def test_large_limit_allowed_and_count_available(editor):
    create(editor)
    r = editor.get(URL, {"limit": 2000})
    assert r.status_code == 200 and r.data["count"] == 1


def test_unknown_product_is_404(editor):
    assert editor.get(f"{URL}/7b1f3a52-0000-4000-8000-000000000000").status_code == 404
    assert editor.get(f"{URL}/not-a-uuid").status_code == 404


def test_all_staff_read_only_catalog_writes(api_as):
    category()
    fulfil = api_as("fulfillment")
    assert fulfil.get(URL).status_code == 200
    assert fulfil.post(URL, product_body()).status_code == 403


def test_sku_must_be_unique_ignoring_case(editor):
    create(editor, name="Rose Gown", sku="ZB-01")
    r = editor.post(URL, product_body(name="Lily Frock", sku="zb-01 "))
    assert r.status_code == 400 and "Another product already uses the SKU ZB-01" in r.data["message"]


def test_sku_of_archived_product_stays_taken(editor):
    create(editor, name="Old Gown", sku="ZB-02", status="archived")
    assert editor.post(URL, product_body(name="New Gown", sku="ZB-02")).status_code == 400


def test_editing_keeps_own_sku_but_cannot_take_another(editor):
    a = create(editor, name="Rose Gown", sku="ZB-03")
    create(editor, name="Lily Frock", sku="ZB-04")
    assert editor.put(f"{URL}/{a['id']}", product_body(name="Rose Gown", slug=a["slug"], sku="ZB-03")).status_code == 200
    r = editor.patch(f"{URL}/{a['id']}", {"sku": "ZB-04"})
    assert r.status_code == 400 and "ZB-04" in r.data["message"]
