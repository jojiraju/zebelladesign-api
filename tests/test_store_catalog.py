from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Category, Collection, Product, Variant
from content import models as content_models
from content.models import Advertisement, Banner, ContentDocument
from tests.conftest_catalog import category, collection

WEBSITE_PRODUCT_KEYS = {
    "id", "slug", "name", "sku", "description", "fabric", "care", "categoryId", "categorySlug", "collectionIds", "images",
    "videoUrl", "price", "salePrice", "variants", "lowStockThreshold", "status", "featured", "newArrival", "bestSeller",
    "soldCount", "sizeGuide", "seo", "isDemo", "createdAt", "updatedAt",
}


def make_product(slug="rose", status="published", stock=5, reserved=0, **over):
    p = Product.objects.create(
        name=slug.title(), slug=slug, sku=slug.upper(), category=category(), price=250000, status=status,
        images=[{"path": "products/a.webp", "alt": ""}], **over,
    )
    Variant.objects.create(product=p, key="m", sku=f"{slug}-m", size="M", stock=stock, reserved=reserved)
    return p


def get(path):
    return APIClient().get(f"/api/store/{path}")


def test_products_lists_published_only_as_plain_array():
    make_product("a")
    make_product("b", status="draft")
    make_product("c", status="archived")
    r = get("catalog/products")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
    assert [p["slug"] for p in r.json()] == ["a"]


def test_product_shape_matches_website_type():
    p = make_product("a")
    p.collections.add(collection("festive"))
    item = get("catalog/products").json()[0]
    assert set(item) == WEBSITE_PRODUCT_KEYS
    assert item["categorySlug"] == item["categoryId"] == "dresses"
    assert item["collectionIds"] == ["festive"]
    assert item["images"][0]["url"].endswith("/media/products/a.webp")
    assert isinstance(item["createdAt"], int)


def test_variant_stock_is_available_units():
    make_product("a", stock=5, reserved=2)
    v = get("catalog/products").json()[0]["variants"][0]
    assert v["id"] == "m" and v["stock"] == 3 and v["reserved"] == 0
    make_product("b", stock=1, reserved=3)
    by_slug = {p["slug"]: p for p in get("catalog/products").json()}
    assert by_slug["b"]["variants"][0]["stock"] == 0


def test_demo_products_listed_with_flag():
    make_product("a", is_demo=True)
    assert get("catalog/products").json()[0]["isDemo"] is True


def test_by_ids():
    a, b = make_product("a"), make_product("b", status="draft")
    r = get(f"products/by-ids?ids={a.pk},{b.pk},nonsense")
    assert r.status_code == 200
    assert [p["id"] for p in r.json()["products"]] == [str(a.pk)]
    assert get("products/by-ids").json() == {"products": []}
    ids = ",".join(str(i) for i in range(101))
    assert get(f"products/by-ids?ids={ids}").status_code == 400


def test_categories_and_collections_visible_ordered():
    Category.objects.create(slug="z", name="Z", order=2)
    Category.objects.create(slug="y", name="Y", order=1)
    Category.objects.create(slug="h", name="Hidden", order=0, visible=False)
    Collection.objects.create(slug="c2", name="C2", order=1, featured=True)
    Collection.objects.create(slug="c1", name="C1", order=0, visible=False)
    cats = get("catalog/categories").json()
    assert [c["slug"] for c in cats] == ["y", "z"]
    assert {"id", "slug", "name", "order", "visible"} <= set(cats[0])
    cols = get("catalog/collections").json()
    assert [c["slug"] for c in cols] == ["c2"] and cols[0]["featured"] is True


def test_content_documents_return_urls_or_empty():
    assert get("content/settings").json() == {}
    assert get("content/homepage").json() == {}
    ContentDocument.objects.create(key="homepage", data={"hero": {"heading": "Hi", "imageUrl": "content/hero.webp"}})
    hero = get("content/homepage").json()["hero"]
    assert hero["heading"] == "Hi" and hero["imageUrl"].endswith("/media/content/hero.webp")


def test_banners_and_testimonials_published_only():
    Banner.objects.create(heading="Live", status="published", desktop_image="b/a.webp")
    Banner.objects.create(heading="Draft", status="draft")
    content_models.Testimonial.objects.create(name="Asha", quote="Lovely", status="published", verified=True)
    content_models.Testimonial.objects.create(name="Hidden", quote="x", status="draft")
    banners = get("content/banners").json()
    assert [b["heading"] for b in banners] == ["Live"]
    assert banners[0]["desktopImage"].endswith("/media/b/a.webp")
    assert [t["name"] for t in get("content/testimonials").json()] == ["Asha"]


def test_advertisements_published_in_date_and_with_a_picture():
    now = timezone.now()
    Advertisement.objects.create(title="Second", status="published", desktop_image="content/ads/b.webp", order=2)
    Advertisement.objects.create(title="First", status="published", mobile_image="content/ads/a.webp", order=1)
    Advertisement.objects.create(title="Draft", status="draft", desktop_image="content/ads/c.webp")
    Advertisement.objects.create(title="No picture", status="published")
    Advertisement.objects.create(title="Later", status="published", desktop_image="content/ads/d.webp", starts_at=now + timedelta(days=1))
    Advertisement.objects.create(title="Over", status="published", desktop_image="content/ads/e.webp", ends_at=now - timedelta(days=1))
    ads = get("content/advertisements").json()
    assert [a["title"] for a in ads] == ["First", "Second"]
    assert ads[0]["mobileImage"].endswith("/media/content/ads/a.webp") and ads[0]["desktopImage"] == ""


def test_catalog_ignores_bad_authorization_header():
    make_product("a")
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Bearer junk")
    assert c.get("/api/store/catalog/products").status_code == 200


def test_blank_variant_options_are_null():
    # The website matches a shopper's size/colour choice with `v.color ?? undefined`, so "" would never match.
    make_product("a")
    v = get("catalog/products").json()[0]["variants"][0]
    assert v["size"] == "M"
    assert v["color"] is None and v["colorHex"] is None
