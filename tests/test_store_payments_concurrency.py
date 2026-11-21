import pytest

from accounts.models import User
from catalog.models import InventoryMovement
from orders.gateway import FakeGateway, PaymentInfo
from orders.models import Order
from store.checkout import start_checkout
from store.payments import mark_paid
from tests.conftest_checkout import checkout_body, make_product, variant_of
from tests.test_concurrency import run_parallel

pytestmark = pytest.mark.django_db(transaction=True)


def test_concurrent_verify_and_webhook_take_stock_once():
    p = make_product(stock=5)
    user = User.objects.create_user(email="c@x.com", password="rose-garden-2026", username="c1")
    session = start_checkout(user, checkout_body(p, 2))
    payment = PaymentInfo("pay_1", session["providerOrderId"], session["amount"], "captured")
    FakeGateway.payments["pay_1"] = payment
    results = run_parallel(lambda: mark_paid(session["orderId"], payment), lambda: mark_paid(session["orderId"], payment))
    assert [k for k, _ in results] == ["ok", "ok"], results
    assert variant_of(p).stock == 3 and variant_of(p).reserved == 0
    assert InventoryMovement.objects.filter(order_id=session["orderId"]).count() == 1
    assert Order.objects.get(pk=session["orderId"]).payment_status == "paid"
    FakeGateway.payments.clear()
