from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Coupon, Product, Variant
from content.models import ContentDocument
from orders.models import Order
from accounts.models import User
from tests.conftest_catalog import category
from tests.conftest_store import customer_client

QUOTE_KEYS = {"lines", "subtotal", "discount", "shipping", "taxIncluded", "total", "valid"}


def make_product(slug="rose", price=100000, stock=5, **over):
    p = Product.objects.create(name=slug.title(), slug=slug, sku=slug.upper(), category=category(), price=price, status="published", images=[{"path": "a.webp"}], **over)
    Variant.objects.create(product=p, key="m", sku=f"{slug}-m", size="M", stock=stock)
    return p


def quote(client=None, **body):
    return (client or APIClient()).post("/api/store/cart/quote", body, format="json")


def bag(p, q=1):
    return [{"productId": str(p.pk), "variantId": "m", "quantity": q}]


def test_quote_endpoint_shape():
    p = make_product()
    r = quote(items=bag(p))
    assert r.status_code == 200, r.json()
    assert r.json()["configured"] is True
    assert QUOTE_KEYS <= set(r.json()["quote"])
    assert r.json()["quote"]["total"] == 100000 + 9900


def test_missing_method_uses_first_configured():
    p = make_product()
    ContentDocument.objects.create(key="store_settings", data={"shippingMethods": [{"id": "fast", "label": "Fast", "fee": 20000, "eta": "2 days"}], "taxInclusiveRatePercent": 12})
    q = quote(items=bag(p)).json()["quote"]
    assert q["shipping"] == 20000
    assert q["taxIncluded"] == round(100000 - 100000 / 1.12)
    assert quote(items=bag(p), shippingMethodId="fast").json()["quote"]["shipping"] == 20000


def test_default_methods_when_cms_has_none():
    p = make_product(price=300000)
    assert quote(items=bag(p)).json()["quote"]["shipping"] == 0  # free above ₹2,999


def test_unknown_method_400():
    p = make_product()
    r = quote(items=bag(p), shippingMethodId="teleport")
    assert r.status_code == 400 and r.json()["error"].endswith("Please choose a delivery option.")


def test_quote_rejects_malformed_items():
    for items in ["x", [{"quantity": "2"}], [{"productId": "a", "variantId": "m", "quantity": "2"}], [1, 2], [{"productId": "a", "variantId": "m", "quantity": 1}] * 51]:
        r = quote(items=items)
        assert r.status_code == 400 and r.json()["error"], items
    r = APIClient().post("/api/store/cart/quote", [], format="json")
    assert r.status_code == 400


def test_quote_uses_server_price_not_client():
    p = make_product(price=100000)
    body = bag(p)
    body[0]["unitPrice"] = 1
    assert quote(items=body).json()["quote"]["subtotal"] == 100000


def test_unknown_product_id_is_unavailable_not_error():
    r = quote(items=[{"productId": "not-a-uuid", "variantId": "m", "quantity": 1}])
    assert r.status_code == 200 and r.json()["quote"]["valid"] is False


def test_coupon_applies_case_insensitive():
    p = make_product()
    Coupon.objects.create(code="WELCOME10", type="percent", value=10)
    q = quote(items=bag(p), couponCode="welcome10").json()["quote"]
    assert q["discount"] == 10000 and q["couponCode"] == "WELCOME10"
    assert quote(items=bag(p), couponCode="NOPE").json()["quote"]["couponError"] == "This coupon code is not valid."


def held_order(user, code, minutes=10, status="awaiting_payment", payment="created"):
    return Order.objects.create(
        id=f"ZB-T{Order.objects.count():07d}", user=user, email=user.email, coupon_code=code, fulfillment_status=status,
        payment_status=payment, hold_expires_at=timezone.now() + timedelta(minutes=minutes),
    )


def test_per_customer_limit_counts_live_holds():
    p = make_product()
    Coupon.objects.create(code="ONEUSE", type="percent", value=10, per_user_limit=1)
    client, body = customer_client()
    held_order(User.objects.get(pk=body["user"]["id"]), "ONEUSE")
    q = quote(client, items=bag(p), couponCode="ONEUSE").json()["quote"]
    assert q["couponError"] == "You have already used this coupon."


def test_expired_hold_does_not_count():
    p = make_product()
    Coupon.objects.create(code="ONEUSE", type="percent", value=10, per_user_limit=1, usage_limit=1)
    client, body = customer_client()
    held_order(User.objects.get(pk=body["user"]["id"]), "ONEUSE", minutes=-1)
    assert "couponError" not in quote(client, items=bag(p), couponCode="ONEUSE").json()["quote"]


def test_total_limit_counts_other_shoppers_holds():
    p = make_product()
    Coupon.objects.create(code="ONLYONE", type="percent", value=10, usage_limit=1)
    _, other = customer_client(username="other", email="other@x.com")
    held_order(User.objects.get(pk=other["user"]["id"]), "ONLYONE")
    assert quote(items=bag(p), couponCode="ONLYONE").json()["quote"]["couponError"] == "This coupon has reached its usage limit."


def test_paid_orders_count_for_the_customer():
    p = make_product()
    Coupon.objects.create(code="ONEUSE", type="percent", value=10, per_user_limit=1)
    client, body = customer_client()
    held_order(User.objects.get(pk=body["user"]["id"]), "ONEUSE", minutes=-60, status="processing", payment="paid")
    assert quote(client, items=bag(p), couponCode="ONEUSE").json()["quote"]["couponError"] == "You have already used this coupon."


def test_demo_product_blocked_unless_allowed(settings):
    p = make_product(is_demo=True)
    assert quote(items=bag(p)).json()["quote"]["valid"] is False
    settings.ALLOW_DEMO_PURCHASES = True
    assert quote(items=bag(p)).json()["quote"]["valid"] is True


def test_reserved_stock_limits_quote():
    p = make_product(stock=2)
    Variant.objects.filter(product=p).update(reserved=2)
    assert quote(items=bag(p)).json()["quote"]["lines"][0]["issue"] == "Sold out."
