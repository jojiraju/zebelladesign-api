from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from orders.models import Order
from tests.conftest_checkout import make_product, variant_of
from tests.conftest_payments import start
from tests.conftest_store import customer_client


def expire(order_id):
    Order.objects.filter(pk=order_id).update(hold_expires_at=timezone.now() - timedelta(seconds=1))


def run():
    out = StringIO()
    call_command("expire_holds", stdout=out)
    return out.getvalue()


def test_command_releases_only_expired_unpaid():
    p = make_product(stock=10)
    client, _ = customer_client()
    other, _ = customer_client(username="other", email="other@x.com")
    old = start(client, p, 2, key="a")
    fresh = start(other, p, 3, key="b", email="other@x.com")  # A second customer: a shopper's own new bag would replace their first.
    expire(old["orderId"])
    assert run().strip() == "Released 1 expired holds."
    assert Order.objects.get(pk=old["orderId"]).fulfillment_status == "cancelled"
    assert Order.objects.get(pk=old["orderId"]).cancel_reason == "Payment not completed"
    assert Order.objects.get(pk=fresh["orderId"]).fulfillment_status == "awaiting_payment"
    assert variant_of(p).reserved == 3
    assert run().strip() == "Released 0 expired holds."


def test_reading_order_expires_it():
    p = make_product()
    client, _ = customer_client()
    s = start(client, p, 1)
    expire(s["orderId"])
    r = client.get(f"/api/store/orders/{s['orderId']}")
    assert r.json()["fulfillmentStatus"] == "cancelled" and r.json()["paymentStatus"] == "failed"
    assert variant_of(p).reserved == 0


def test_order_list_expires_holds():
    p = make_product()
    client, _ = customer_client()
    s = start(client, p, 1)
    expire(s["orderId"])
    assert client.get("/api/store/orders").json()["orders"][0]["fulfillmentStatus"] == "cancelled"


def test_expired_hold_frees_stock_for_next_shopper():
    p = make_product(stock=1)
    a, _ = customer_client()
    b, _ = customer_client(username="other", email="other@x.com")
    s = start(a, p, 1)
    assert b.post("/api/store/cart/quote", {"items": [{"productId": str(p.pk), "variantId": "m", "quantity": 1}]}, format="json").json()["quote"]["valid"] is False
    expire(s["orderId"])
    run()
    start(b, p, 1, email="other@x.com")
    assert variant_of(p).reserved == 1


def test_expiry_never_touches_paid_orders():
    p = make_product()
    client, _ = customer_client()
    s = start(client, p, 1)
    Order.objects.filter(pk=s["orderId"]).update(payment_status="paid", fulfillment_status="processing", hold_expires_at=timezone.now() - timedelta(hours=1))
    run()
    assert Order.objects.get(pk=s["orderId"]).fulfillment_status == "processing"
    assert variant_of(p).reserved == 1  # mark_paid would have moved it; expiry must not


def test_admin_orders_without_hold_are_ignored(api_as):
    p = make_product()
    client, _ = customer_client()
    s = start(client, p, 1)
    Order.objects.filter(pk=s["orderId"]).update(hold_expires_at=None)
    run()
    assert Order.objects.get(pk=s["orderId"]).fulfillment_status == "awaiting_payment"
