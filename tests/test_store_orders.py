import re
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from orders.ids import new_order_id
from orders.models import Order, OrderItem, OrderNote, Refund
from tests.conftest_store import address, customer_client

WEBSITE_ORDER_KEYS = {
    "id", "userId", "email", "phone", "shippingAddress", "billingAddress", "items", "subtotal", "discount", "couponCode",
    "shipping", "taxIncluded", "total", "currency", "shippingMethodId", "paymentProvider", "paymentMode", "paymentStatus",
    "fulfillmentStatus", "providerOrderId", "providerPaymentId", "paidAt", "tracking", "refund", "isDemo", "createdAt", "updatedAt",
}
WEBSITE_ITEM_KEYS = {"productId", "variantId", "name", "sku", "image", "size", "color", "quantity", "unitPrice", "listPrice", "lineTotal"}


def make_order(user, email=None, **over):
    o = Order.objects.create(
        id=new_order_id(), user=user, email=email or user.email, phone="9876543210", shipping_address=address(),
        subtotal=200000, total=209900, shipping=9900, fulfillment_status="processing", payment_status="paid", **over,
    )
    OrderItem.objects.create(order=o, product_ref="p1", variant_key="m", name="Rose Gown", sku="R-M", size="M", color="Red", quantity=2, unit_price=100000, list_price=120000, line_total=200000)
    return o


def signed_in(**kw):
    client, body = customer_client(**kw)
    return client, User.objects.get(pk=body["user"]["id"])


def test_new_order_id_format():
    ids = {new_order_id() for _ in range(50)}
    assert len(ids) == 50
    assert all(re.fullmatch(r"ZB-[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}", i) for i in ids)


def test_order_list_own_only():
    client, me = signed_in()
    _, other = signed_in(username="other", email="other@x.com")
    mine = make_order(me)
    make_order(other)
    r = client.get("/api/store/orders")
    assert r.status_code == 200
    assert [o["id"] for o in r.json()["orders"]] == [mine.pk]


def test_order_list_requires_sign_in():
    assert APIClient().get("/api/store/orders").status_code == 401


def test_order_detail_shape_matches_website_type():
    client, me = signed_in()
    o = make_order(me, provider_order_id="order_x", payment_mode="test", shipping_method_id="standard")
    OrderNote.objects.create(order=o, text="internal", by="staff@x.com")
    r = client.get(f"/api/store/orders/{o.pk}")
    assert r.status_code == 200
    b = r.json()
    assert set(b) == WEBSITE_ORDER_KEYS
    assert set(b["items"][0]) == WEBSITE_ITEM_KEYS
    assert b["items"][0]["listPrice"] == 120000
    assert b["billingAddress"] == b["shippingAddress"]  # falls back when no separate billing address
    assert (b["currency"], b["paymentProvider"], b["shippingMethodId"]) == ("INR", "razorpay", "standard")
    assert "notes" not in b
    assert b["refund"] is None


def test_order_detail_other_customer_404():
    client, _ = signed_in()
    _, other = signed_in(username="other", email="other@x.com")
    o = make_order(other)
    r = client.get(f"/api/store/orders/{o.pk}")
    assert r.status_code == 404 and r.json()["error"] == "Order not found."
    assert client.get("/api/store/orders/ZB-NOPE0000").status_code == 404


def test_refund_summary_matches_panel():
    client, me = signed_in()
    o = make_order(me)
    Refund.objects.create(order=o, amount=50000, status="processed", provider_refund_id="rf1", at=timezone.now() - timedelta(minutes=2))
    Refund.objects.create(order=o, amount=99999, status="failed", provider_refund_id="rf2", at=timezone.now() - timedelta(minutes=1))
    Refund.objects.create(order=o, amount=30000, status="pending", provider_refund_id="rf3", at=timezone.now())
    refund = client.get(f"/api/store/orders/{o.pk}").json()["refund"]
    assert refund["amount"] == 80000 and refund["status"] == "pending" and refund["id"] == "rf3"


def test_track_matches_case_insensitive_email():
    _, me = signed_in()
    o = make_order(me, tracking={"carrier": "Delhivery", "trackingNumber": "DL1", "shippedAt": 1})
    r = APIClient().post("/api/store/orders/track", {"orderId": o.pk.lower(), "email": " PRIYA@Example.com "}, format="json")
    assert r.status_code == 200
    b = r.json()
    assert b["orderId"] == o.pk and b["status"] == "processing" and isinstance(b["placedAt"], int)
    assert b["items"] == [{"name": "Rose Gown", "size": "M", "color": "Red", "quantity": 2}]
    assert b["tracking"]["trackingNumber"] == "DL1"


def test_track_wrong_email_and_wrong_id_same_404():
    _, me = signed_in()
    o = make_order(me)
    c = APIClient()
    wrong_email = c.post("/api/store/orders/track", {"orderId": o.pk, "email": "x@x.com"}, format="json")
    wrong_id = c.post("/api/store/orders/track", {"orderId": "ZB-XXXXXXXX", "email": me.email}, format="json")
    assert wrong_email.status_code == wrong_id.status_code == 404
    assert wrong_email.json() == wrong_id.json()
    assert c.post("/api/store/orders/track", ["x"], format="json").status_code == 400


def test_admin_order_endpoints_unchanged(api_as, make_user):
    _, me = signed_in()
    o = make_order(me)
    OrderNote.objects.create(order=o, text="internal", by="staff@x.com")
    r = api_as("admin").get(f"/api/admin/orders/{o.pk}")
    assert r.status_code == 200 and r.json()["notes"][0]["text"] == "internal"
