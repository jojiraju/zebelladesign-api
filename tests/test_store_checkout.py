from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework.test import APIClient

from catalog.models import Coupon, Product
from orders.gateway import FakeGateway, GatewayError, GatewayRejected
from orders.models import Order
from tests.conftest_checkout import bag, checkout_body, make_product, variant_of
from tests.conftest_store import address, customer_client

SESSION_KEYS = {"orderId", "providerOrderId", "amount", "currency", "publicKey", "mode", "email"}


def checkout(client, body):
    return client.post("/api/store/checkout", body, format="json")


def test_checkout_creates_held_order_and_session():
    p = make_product(price=100000, stock=5)
    client, _ = customer_client()
    r = checkout(client, checkout_body(p, 2))
    assert r.status_code == 200, r.json()
    s = r.json()
    assert set(s) == SESSION_KEYS
    assert s["amount"] == 209900 and s["currency"] == "INR" and s["mode"] == "test" and s["providerOrderId"].startswith("order_fake_")
    o = Order.objects.get(pk=s["orderId"])
    assert (o.fulfillment_status, o.payment_status, o.total, o.provider_order_id) == ("awaiting_payment", "created", 209900, s["providerOrderId"])
    assert o.hold_expires_at > timezone.now() + timedelta(minutes=29)
    assert o.items.get().list_price == 100000 and o.items.get().unit_price == 100000
    v = variant_of(p)
    assert (v.stock, v.reserved) == (5, 2)


def test_checkout_requires_sign_in():
    p = make_product()
    assert APIClient().post("/api/store/checkout", checkout_body(p), format="json").status_code == 401


def test_checkout_uses_current_price_not_earlier_quote():
    p = make_product(price=250000)
    client, _ = customer_client()
    assert client.post("/api/store/cart/quote", {"items": bag(p)}, format="json").json()["quote"]["total"] == 250000 + 9900
    Product.objects.filter(pk=p.pk).update(price=300000)
    r = checkout(client, checkout_body(p, total=1, amount=1))
    assert r.json()["amount"] == 300000  # free shipping above ₹2,999 now applies too


def test_same_key_returns_same_order():
    p = make_product()
    client, _ = customer_client()
    a = checkout(client, checkout_body(p)).json()
    b = checkout(client, checkout_body(p)).json()
    assert a["orderId"] == b["orderId"] and Order.objects.count() == 1
    assert variant_of(p).reserved == 1


def test_same_key_after_expiry_creates_new_order():
    p = make_product()
    client, _ = customer_client()
    a = checkout(client, checkout_body(p)).json()
    Order.objects.filter(pk=a["orderId"]).update(hold_expires_at=timezone.now() - timedelta(seconds=1))
    b = checkout(client, checkout_body(p)).json()
    assert b["orderId"] != a["orderId"]
    assert Order.objects.get(pk=a["orderId"]).fulfillment_status == "cancelled"
    assert variant_of(p).reserved == 1


def test_same_key_from_another_customer_is_independent():
    p = make_product()
    a_client, _ = customer_client()
    b_client, _ = customer_client(username="other", email="other@x.com")
    a = checkout(a_client, checkout_body(p)).json()
    b = checkout(b_client, checkout_body(p, email="other@x.com")).json()
    assert a["orderId"] != b["orderId"]


def test_checkout_refuses_invalid_bag():
    p = make_product(stock=1)
    client, _ = customer_client()
    r = checkout(client, checkout_body(p, 2))
    assert r.status_code == 400 and r.json()["error"] == "Only 1 left."
    assert checkout(client, checkout_body(items=[], key="k2")).status_code == 400
    assert Order.objects.count() == 0 and variant_of(p).reserved == 0


def test_checkout_refuses_coupon_error():
    p = make_product()
    client, _ = customer_client()
    r = checkout(client, checkout_body(p, couponCode="NOPE"))
    assert r.status_code == 400 and r.json()["error"] == "This coupon code is not valid."


def test_checkout_applies_coupon():
    p = make_product(price=100000)
    Coupon.objects.create(code="TEN", type="percent", value=10)
    client, _ = customer_client()
    s = checkout(client, checkout_body(p, couponCode="ten")).json()
    o = Order.objects.get(pk=s["orderId"])
    assert (o.discount, o.coupon_code, o.total) == (10000, "TEN", 90000 + 9900)


def test_checkout_rejects_bad_address_and_email():
    p = make_product()
    client, _ = customer_client()
    r = checkout(client, checkout_body(p, shippingAddress=address(pincode="1")))
    assert r.status_code == 400 and "pincode" in r.json()["fields"]
    assert checkout(client, checkout_body(p, email="nope")).status_code == 400
    assert checkout(client, checkout_body(p, billingAddress=address(phone="1"))).status_code == 400
    for key in ["", "x" * 65, "bad key!"]:
        assert checkout(client, checkout_body(p, key=key)).status_code == 400
    assert checkout(client, checkout_body(p, shippingMethodId="teleport")).status_code == 400
    assert Order.objects.count() == 0


def test_checkout_stores_billing_address_and_method():
    p = make_product()
    client, _ = customer_client()
    s = checkout(client, checkout_body(p, billingAddress=address(city="Delhi"))).json()
    o = Order.objects.get(pk=s["orderId"])
    assert o.billing_address["city"] == "Delhi" and o.shipping_method_id == "standard" and o.email == "priya@example.com"


def test_gateway_rejection_releases_hold():
    p = make_product()
    client, _ = customer_client()
    with mock.patch.object(FakeGateway, "create_order", side_effect=GatewayRejected("no")):
        r = checkout(client, checkout_body(p))
    assert r.status_code == 502 and r.json()["error"] == "We couldn't start your payment. Please try again."
    o = Order.objects.get()
    assert o.fulfillment_status == "cancelled" and variant_of(p).reserved == 0


def test_gateway_unknown_keeps_hold():
    p = make_product()
    client, _ = customer_client()
    with mock.patch.object(FakeGateway, "create_order", side_effect=GatewayError("timeout")):
        r = checkout(client, checkout_body(p))
    assert r.status_code == 502
    o = Order.objects.get()
    assert o.fulfillment_status == "awaiting_payment" and o.provider_order_id == "" and variant_of(p).reserved == 1


def test_retry_returns_session_and_creates_missing_provider_order():
    p = make_product()
    client, _ = customer_client()
    with mock.patch.object(FakeGateway, "create_order", side_effect=GatewayError("timeout")):
        checkout(client, checkout_body(p))
    o = Order.objects.get()
    r = client.post("/api/store/checkout/retry", {"orderId": o.pk}, format="json")
    assert r.status_code == 200 and set(r.json()) == SESSION_KEYS
    o.refresh_from_db()
    assert o.provider_order_id == r.json()["providerOrderId"]
    again = client.post("/api/store/checkout/retry", {"orderId": o.pk}, format="json").json()
    assert again["providerOrderId"] == o.provider_order_id  # same Razorpay order reused


def test_same_key_retries_missing_provider_order():
    p = make_product()
    client, _ = customer_client()
    with mock.patch.object(FakeGateway, "create_order", side_effect=GatewayError("timeout")):
        checkout(client, checkout_body(p))
    r = checkout(client, checkout_body(p))
    assert r.status_code == 200 and r.json()["providerOrderId"].startswith("order_fake_")
    assert Order.objects.count() == 1


def test_retry_refused_after_expiry_or_when_paid():
    p = make_product()
    client, _ = customer_client()
    s = checkout(client, checkout_body(p)).json()
    Order.objects.filter(pk=s["orderId"]).update(payment_status="paid", fulfillment_status="processing")
    r = client.post("/api/store/checkout/retry", {"orderId": s["orderId"]}, format="json")
    assert r.status_code == 400 and r.json()["error"] == "This order can no longer be paid. Please place a new order."
    s2 = checkout(client, checkout_body(p, key="k2")).json()
    Order.objects.filter(pk=s2["orderId"]).update(hold_expires_at=timezone.now() - timedelta(seconds=1))
    assert client.post("/api/store/checkout/retry", {"orderId": s2["orderId"]}, format="json").status_code == 400


def test_retry_other_customer_404():
    p = make_product()
    a, _ = customer_client()
    b, _ = customer_client(username="other", email="other@x.com")
    s = checkout(a, checkout_body(p)).json()
    assert b.post("/api/store/checkout/retry", {"orderId": s["orderId"]}, format="json").status_code == 404
