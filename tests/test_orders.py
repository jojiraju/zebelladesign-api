import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from audit.models import AuditLog
from catalog.models import InventoryMovement, Product, Variant
from orders.models import Order
from tests.conftest_orders import make_order

URL = "/api/admin/orders"


@pytest.fixture
def staff(api_as, make_user):
    return api_as(user=make_user(role="fulfillment", email="d@x.com"))


def set_status(client, order, status):
    return client.patch(f"{URL}/{order.pk}", {"action": "status", "status": status})


STATES = ["awaiting_payment", "processing", "packed", "shipped", "delivered", "cancelled"]
ALLOWED = {
    ("awaiting_payment", "cancelled"), ("processing", "packed"), ("processing", "cancelled"),
    ("packed", "shipped"), ("packed", "cancelled"), ("shipped", "delivered"),
}


@pytest.mark.parametrize("src", STATES)
@pytest.mark.parametrize("dst", STATES)
def test_transition_table(staff, src, dst):
    order = make_order(status=src, stock=10, reserved=5)
    r = set_status(staff, order, dst)
    assert r.status_code == (200 if (src, dst) in ALLOWED else 400), r.data
    order.refresh_from_db()
    assert order.fulfillment_status == (dst if (src, dst) in ALLOWED else src)


def test_unknown_status_is_400(staff):
    assert set_status(staff, make_order(), "teleported").status_code == 400


def test_non_cancel_move_needs_payment(staff):
    assert set_status(staff, make_order(status="processing", payment="pending"), "packed").status_code == 400


def test_cancel_awaiting_payment_releases_hold(staff):
    order = make_order(status="awaiting_payment", payment="pending", qty=2, stock=5, reserved=2)
    assert set_status(staff, order, "cancelled").status_code == 200
    v = Variant.objects.get(key="m", product=order.items.first().product)
    assert (v.stock, v.reserved) == (5, 0)
    assert not InventoryMovement.objects.filter(order_id=order.pk).exists()


def test_cancel_processing_restores_stock(staff):
    order = make_order(status="processing", qty=2, stock=5)
    assert set_status(staff, order, "cancelled").status_code == 200
    v = Variant.objects.get(key="m", product=order.items.first().product)
    assert v.stock == 7
    m = InventoryMovement.objects.get(order_id=order.pk)
    assert (m.delta, m.variant_key) == (2, "m")


def test_cancel_paid_order_needs_refund(staff):
    order = make_order(status="packed", payment="paid")
    r = set_status(staff, order, "cancelled")
    assert r.data["paymentStatus"] == "refund_pending"
    assert r.data["cancelReason"]


def test_cancel_unpaid_keeps_payment_status(staff):
    order = make_order(status="awaiting_payment", payment="pending", reserved=2)
    assert set_status(staff, order, "cancelled").data["paymentStatus"] == "pending"


def test_double_cancel_does_not_restore_twice(staff):
    order = make_order(status="processing", qty=2, stock=5)
    set_status(staff, order, "cancelled")
    assert set_status(staff, order, "cancelled").status_code == 400
    assert Variant.objects.get(key="m", product=order.items.first().product).stock == 7


def test_cancel_survives_a_deleted_product(staff):
    order = make_order(status="processing")
    Product.objects.filter(pk=order.items.first().product_id).delete()
    assert set_status(staff, order, "cancelled").status_code == 200


def test_note_records_author(staff):
    order = make_order()
    r = staff.patch(f"{URL}/{order.pk}", {"action": "note", "text": "Gift wrap"})
    assert r.status_code == 200
    note = r.data["notes"][0]
    assert note["text"] == "Gift wrap" and note["by"] == "d@x.com" and isinstance(note["at"], int)


def test_blank_note_is_400(staff):
    assert staff.patch(f"{URL}/{make_order().pk}", {"action": "note", "text": "   "}).status_code == 400


def test_tracking_on_packed_ships_order(staff):
    order = make_order(status="packed")
    r = staff.patch(f"{URL}/{order.pk}", {"action": "tracking", "carrier": "DTDC", "trackingNumber": "T1", "url": ""})
    assert r.status_code == 200, r.data
    assert r.data["fulfillmentStatus"] == "shipped"
    assert r.data["tracking"]["carrier"] == "DTDC"
    assert r.data["tracking"]["trackingNumber"] == "T1"
    assert isinstance(r.data["tracking"]["shippedAt"], int)


def test_tracking_on_processing_keeps_status(staff):
    r = staff.patch(f"{URL}/{make_order(status='processing').pk}", {"action": "tracking", "carrier": "D", "trackingNumber": "T"})
    assert r.data["fulfillmentStatus"] == "processing"


def test_tracking_on_unpaid_is_400(staff):
    order = make_order(status="awaiting_payment", payment="pending")
    assert staff.patch(f"{URL}/{order.pk}", {"action": "tracking", "carrier": "D", "trackingNumber": "T"}).status_code == 400


def test_tracking_needs_carrier_and_number(staff):
    assert staff.patch(f"{URL}/{make_order().pk}", {"action": "tracking", "carrier": "", "trackingNumber": "T"}).status_code == 400


def test_unknown_action_is_400(staff):
    assert staff.patch(f"{URL}/{make_order().pk}", {"action": "explode"}).status_code == 400


def test_actions_are_audited(staff):
    order = make_order(status="packed")
    set_status(staff, order, "shipped")
    staff.patch(f"{URL}/{order.pk}", {"action": "note", "text": "n"})
    staff.patch(f"{URL}/{order.pk}", {"action": "tracking", "carrier": "D", "trackingNumber": "T"})
    assert {"order.status", "order.note", "order.tracking"} <= set(AuditLog.objects.values_list("action", flat=True))


def test_detail_shape_matches_panel(staff):
    r = staff.get(f"{URL}/{make_order(total=100000).pk}")
    assert r.status_code == 200
    for key in ["id", "userId", "email", "phone", "shippingAddress", "items", "subtotal", "discount", "couponCode", "shipping", "taxIncluded", "total", "paymentMode", "paymentStatus", "fulfillmentStatus", "providerOrderId", "providerPaymentId", "paidAt", "tracking", "refund", "notes", "isDemo", "cancelReason", "createdAt"]:
        assert key in r.data, key
    item = r.data["items"][0]
    assert {"productId", "variantId", "name", "sku", "image", "size", "color", "quantity", "unitPrice", "lineTotal"} <= set(item)
    assert item["variantId"] == "m"
    assert r.data["shippingAddress"]["fullName"] == "C"


def test_unknown_order_is_404(staff):
    assert staff.get(f"{URL}/ZB-0").status_code == 404
    assert staff.patch(f"{URL}/ZB-0", {"action": "note", "text": "x"}).status_code == 404


def test_list_filters(api_as, make_user):
    client = api_as("admin")
    buyer = make_user()
    a = make_order(status="processing", user=buyer)
    make_order(status="packed")
    assert [o["id"] for o in client.get(URL, {"fulfillmentStatus": "processing"}).data["results"]] == [a.pk]
    assert [o["id"] for o in client.get(URL, {"userId": str(buyer.pk)}).data["results"]] == [a.pk]
    assert client.get(URL, {"userId": "bad"}).data["count"] == 0
    assert client.get(URL, {"fulfillmentStatus": "processing", "limit": 1}).data["count"] == 1


def test_list_date_range_and_order(api_as):
    from datetime import datetime, timedelta, timezone as tz

    client = api_as("admin")
    t = datetime(2026, 1, 10, tzinfo=tz.utc)
    old = make_order(created_at=t - timedelta(days=5))
    new = make_order(created_at=t)
    ms = int(t.timestamp() * 1000)
    assert [o["id"] for o in client.get(URL).data["results"]] == [new.pk, old.pk]
    assert [o["id"] for o in client.get(URL, {"from": ms - 1000}).data["results"]] == [new.pk]
    assert [o["id"] for o in client.get(URL, {"to": ms - 1000}).data["results"]] == [old.pk]
    assert client.get(URL, {"from": "soon"}).status_code == 400


def test_list_query_count_does_not_grow(api_as):
    client = api_as("admin")
    make_order()
    with CaptureQueriesContext(connection) as one:
        client.get(URL)
    for _ in range(5):
        make_order()
    with CaptureQueriesContext(connection) as many:
        client.get(URL)
    assert len(many) == len(one)


def test_deleted_product_keeps_snapshot(staff):
    order = make_order()
    name = order.items.first().name
    Product.objects.filter(pk=order.items.first().product_id).delete()
    r = staff.get(f"{URL}/{order.pk}")
    assert r.data["items"][0]["name"] == name
    assert r.data["items"][0]["productId"]


def test_permissions(api_as):
    order = make_order()
    editor = api_as("editor")
    assert editor.get(URL).status_code == 200
    assert editor.patch(f"{URL}/{order.pk}", {"action": "note", "text": "x"}).status_code == 403
    assert Order.objects.get(pk=order.pk).notes.count() == 0
