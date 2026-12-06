from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Coupon
from orders.gateway import FakeGateway, PaymentInfo
from orders.models import Order
from tests.conftest_checkout import checkout_body, make_product, variant_of
from tests.conftest_payments import WEBHOOK_SECRET, start, webhook
from tests.conftest_store import customer_client


def quote(items):
    return APIClient().post("/api/store/cart/quote", {"items": items}, format="json").json()["quote"]


def test_duplicate_lines_are_merged_in_quote():
    p = make_product(stock=5)
    line = {"productId": str(p.pk), "variantId": "m", "quantity": 4}
    q = quote([line, line])
    assert len(q["lines"]) == 1 and q["lines"][0]["quantity"] == 8
    assert q["valid"] is False and q["lines"][0]["issue"] == "Only 5 left."
    big = make_product("big", stock=5000)
    many = {"productId": str(big.pk), "variantId": "m", "quantity": 400}
    assert quote([many, many, many])["lines"][0]["issue"] == "You can order at most 999 of an item."


def test_duplicate_lines_cannot_oversell_at_checkout():
    p = make_product(stock=5)
    client, _ = customer_client()
    line = {"productId": str(p.pk), "variantId": "m", "quantity": 4}
    r = client.post("/api/store/checkout", checkout_body(items=[line, line]), format="json")
    assert r.status_code == 400 and r.json()["error"] == "Only 5 left."
    assert variant_of(p).reserved == 0


def test_new_checkout_releases_my_earlier_hold():
    p = make_product(stock=2)
    Coupon.objects.create(code="ONEUSE", type="percent", value=10, per_user_limit=1)
    client, _ = customer_client()
    first = start(client, p, 1, key="bag-1", couponCode="ONEUSE")
    second = start(client, p, 2, key="bag-2", couponCode="ONEUSE")  # changed quantity → new key
    assert Order.objects.get(pk=first["orderId"]).fulfillment_status == "cancelled"
    assert Order.objects.get(pk=second["orderId"]).coupon_code == "ONEUSE"
    assert variant_of(p).reserved == 2


def test_other_customers_holds_are_untouched():
    p = make_product(stock=5)
    a, _ = customer_client()
    b, _ = customer_client(username="other", email="other@x.com")
    held = start(a, p, 1, key="a")
    start(b, p, 1, key="b", email="other@x.com")
    assert Order.objects.get(pk=held["orderId"]).fulfillment_status == "awaiting_payment"


def test_webhook_captures_authorized_payment(settings):
    settings.RAZORPAY_WEBHOOK_SECRET = WEBHOOK_SECRET
    p = make_product(stock=5)
    client, _ = customer_client()
    s = start(client, p, 1)
    payment = PaymentInfo("pay_auth", s["providerOrderId"], s["amount"], "authorized")
    FakeGateway.payments["pay_auth"] = payment
    try:
        assert webhook("payment.authorized", payment).status_code == 200
        assert FakeGateway.payments["pay_auth"].status == "captured"
        assert Order.objects.get(pk=s["orderId"]).payment_status == "paid"
        assert variant_of(p).stock == 4
    finally:
        FakeGateway.payments.clear()


def test_store_error_message_has_no_field_prefix():
    p = make_product()
    client, _ = customer_client()
    r = client.post("/api/store/cart/quote", {"items": [], "shippingMethodId": "teleport"}, format="json")
    assert r.json()["error"] == "Please choose a delivery option."
    assert r.json()["fields"] == {"shippingMethodId": "Please choose a delivery option."}
