from catalog.models import Product, Variant
from tests.conftest_catalog import category
from tests.conftest_store import address


def make_product(slug="rose", price=100000, stock=5, **over):
    p = Product.objects.create(
        name=slug.title(), slug=slug, sku=slug.upper(), category=category(), price=price, status="published",
        images=[{"path": "products/a.webp"}], **over,
    )
    Variant.objects.create(product=p, key="m", sku=f"{slug}-m", size="M", stock=stock)
    return p


def bag(p, q=1):
    return [{"productId": str(p.pk), "variantId": "m", "quantity": q}]


def checkout_body(p=None, q=1, key="key-1", items=None, **over):
    body = {
        "items": items if items is not None else bag(p, q),
        "idempotencyKey": key,
        "email": "priya@example.com",
        "shippingAddress": address(),
        "shippingMethodId": "standard",
    }
    body.update(over)
    return body


def variant_of(p) -> Variant:
    return Variant.objects.get(product=p, key="m")
