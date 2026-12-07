from datetime import timedelta

import pytest
from django.utils import timezone

from catalog.models import Coupon, InventoryMovement, Product
from orders.gateway import FakeGateway, PaymentInfo
from orders.models import Order
from store.checkout import release_hold
from store.models import Cart
from tests.conftest_checkout import make_product, variant_of
from tests.conftest_payments import WEBHOOK_SECRET, razorpay_paid, start, verify, webhook
from tests.conftest_store import customer_client


@pytest.fixture(autouse=True)
def _webhook_secret(settings):
    settings.RAZORPAY_WEBHOOK_SECRET = WEBHOOK_SECRET
    FakeGateway.payments.clear()
    yield
    FakeGateway.payments.clear()


def paid_setup(stock=5, q=2, coupon=None):
    p = make_product(price=100000, stock=stock)
    client, _ = customer_client()
    extra = {"couponCode": coupon} if coupon else {}
    session = start(client, p, q, **extra)
    return p, client, session


def test_verify_marks_paid_and_takes_stock(mailoutbox, django_capture_on_commit_callbacks):
    Coupon.objects.create(code="TEN", type="percent", value=10)
    p, client, session = paid_setup(q=2, coupon="TEN")
    client.put("/api/store/cart", {"items": [{"productId": str(p.pk), "variantId": "m", "quantity": 3}, {"productId": "other", "variantId": "x", "quantity": 1}]}, format="json")
    with django_capture_on_commit_callbacks(execute=True):
        r = verify(client, razorpay_paid(session))
    assert r.status_code == 200 and r.json() == {"state": "paid"}
    o = Order.objects.get(pk=session["orderId"])
    assert (o.payment_status, o.fulfillment_status, o.provider_payment_id) == ("paid", "processing", "pay_1")
    assert o.paid_at is not None
    v = variant_of(p)
    assert (v.stock, v.reserved) == (3, 0)
    m = InventoryMovement.objects.get(order_id=o.pk)
    assert (m.delta, m.reason, m.actor) == (-2, "order paid", "store")
    assert Product.objects.get(pk=p.pk).sold_count == 2
    assert Coupon.objects.get(code="TEN").used_count == 1
    assert Cart.objects.get().items == [{"productId": str(p.pk), "variantId": "m", "quantity": 1}, {"productId": "other", "variantId": "x", "quantity": 1}]
    assert len(mailoutbox) == 1 and o.pk in mailoutbox[0].subject
    html = [c for c, kind in mailoutbox[0].alternatives if kind == "text/html"]
    assert html and "Thank you for your order" in html[0]


def test_verify_twice_is_one_payment():
    p, client, session = paid_setup()
    body = razorpay_paid(session)
    assert verify(client, body).json() == {"state": "paid"}
    assert verify(client, body).json() == {"state": "paid"}
    assert variant_of(p).stock == 3 and InventoryMovement.objects.count() == 1


def test_verify_bad_signature_400_nothing_changes():
    p, client, session = paid_setup()
    body = {**razorpay_paid(session), "razorpay_signature": "forged"}
    r = verify(client, body)
    assert r.status_code == 400 and r.json()["error"] == "We couldn't confirm this payment."
    assert Order.objects.get(pk=session["orderId"]).payment_status == "created"
    assert variant_of(p).reserved == 2


def test_verify_amount_mismatch_400():
    _, client, session = paid_setup()
    r = verify(client, razorpay_paid(session, amount=1))
    assert r.status_code == 400
    assert Order.objects.get(pk=session["orderId"]).payment_status == "created"


def test_verify_wrong_razorpay_order_400():
    _, client, session = paid_setup()
    body = razorpay_paid(session)
    FakeGateway.payments["pay_1"] = PaymentInfo("pay_1", "order_someone_else", session["amount"], "captured")
    assert verify(client, body).status_code == 400


def test_verify_other_customer_404():
    _, _, session = paid_setup()
    other, _ = customer_client(username="other", email="other@x.com")
    assert verify(other, razorpay_paid(session)).status_code == 404


def test_verify_authorized_payment_is_captured():
    _, client, session = paid_setup()
    assert verify(client, razorpay_paid(session, status="authorized")).json() == {"state": "paid"}
    assert FakeGateway.payments["pay_1"].status == "captured"


def test_verify_pending_payment_returns_pending():
    _, client, session = paid_setup()
    assert verify(client, razorpay_paid(session, status="created")).json() == {"state": "pending"}
    assert Order.objects.get(pk=session["orderId"]).payment_status == "created"


def test_verify_malformed_body_400():
    _, client, session = paid_setup()
    assert verify(client, {"orderId": session["orderId"]}).status_code == 400
    assert verify(client, ["x"]).status_code == 400


def test_webhook_bad_signature_400():
    _, _, session = paid_setup()
    razorpay_paid(session)
    r = webhook("payment.captured", FakeGateway.payments["pay_1"], signature="forged")
    assert r.status_code == 400
    assert Order.objects.get(pk=session["orderId"]).payment_status == "created"


def test_webhook_marks_paid():
    p, _, session = paid_setup()
    razorpay_paid(session)
    assert webhook("payment.captured", FakeGateway.payments["pay_1"]).status_code == 200
    assert Order.objects.get(pk=session["orderId"]).payment_status == "paid"
    assert variant_of(p).stock == 3


def test_webhook_order_paid_event_and_unknown_events():
    _, _, session = paid_setup()
    razorpay_paid(session)
    assert webhook("refund.processed", FakeGateway.payments["pay_1"]).status_code == 200
    assert Order.objects.get(pk=session["orderId"]).payment_status == "created"
    assert webhook("order.paid", FakeGateway.payments["pay_1"]).status_code == 200
    assert Order.objects.get(pk=session["orderId"]).payment_status == "paid"


def test_webhook_unknown_order_ignored():
    assert webhook("payment.captured", PaymentInfo("pay_9", "order_unknown", 100, "captured")).status_code == 200


def test_webhook_amount_mismatch_ignored():
    _, _, session = paid_setup()
    webhook("payment.captured", PaymentInfo("pay_1", session["providerOrderId"], 1, "captured"))
    assert Order.objects.get(pk=session["orderId"]).payment_status == "created"


def test_verify_then_webhook_is_one_payment():
    p, client, session = paid_setup()
    verify(client, razorpay_paid(session))
    webhook("payment.captured", FakeGateway.payments["pay_1"])
    assert variant_of(p).stock == 3 and InventoryMovement.objects.count() == 1


def test_webhook_then_verify_is_one_payment():
    p, client, session = paid_setup()
    body = razorpay_paid(session)
    webhook("payment.captured", FakeGateway.payments["pay_1"])
    assert verify(client, body).json() == {"state": "paid"}
    assert variant_of(p).stock == 3 and Product.objects.get(pk=p.pk).sold_count == 2


def test_payment_failed_webhook_keeps_hold():
    p, client, session = paid_setup()
    razorpay_paid(session, status="failed")
    webhook("payment.failed", FakeGateway.payments["pay_1"])
    o = Order.objects.get(pk=session["orderId"])
    assert (o.payment_status, o.fulfillment_status) == ("failed", "awaiting_payment")
    assert variant_of(p).reserved == 2
    assert client.post("/api/store/checkout/retry", {"orderId": o.pk}, format="json").status_code == 200


def test_late_payment_with_stock_available_is_fulfilled():
    p, client, session = paid_setup(stock=5, q=2)
    release_hold(Order.objects.get(pk=session["orderId"]), "Payment not completed")
    assert verify(client, razorpay_paid(session)).json() == {"state": "paid"}
    o = Order.objects.get(pk=session["orderId"])
    assert (o.payment_status, o.fulfillment_status) == ("paid", "processing")
    v = variant_of(p)
    assert (v.stock, v.reserved) == (3, 0)


def test_late_payment_without_stock_gets_staff_note():
    p, client, session = paid_setup(stock=2, q=2)
    release_hold(Order.objects.get(pk=session["orderId"]), "Payment not completed")
    other, _ = customer_client(username="other", email="other@x.com")
    start(other, p, 2, email="other@x.com")  # someone else holds the stock now
    assert verify(client, razorpay_paid(session)).json() == {"state": "paid"}
    o = Order.objects.get(pk=session["orderId"])
    assert (o.payment_status, o.fulfillment_status) == ("paid", "cancelled")
    assert o.notes.get().text == "Paid after the hold expired and stock ran out — refund or restock."
    v = variant_of(p)
    assert (v.stock, v.reserved) == (2, 2)


def test_admin_cancel_paid_store_order_restocks(api_as):
    p, client, session = paid_setup(stock=5, q=2)
    verify(client, razorpay_paid(session))
    r = api_as("admin").patch(f"/api/admin/orders/{session['orderId']}", {"action": "status", "status": "cancelled"}, format="json")
    assert r.status_code == 200, r.json()
    assert variant_of(p).stock == 5
