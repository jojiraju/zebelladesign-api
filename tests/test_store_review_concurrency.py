import pytest

from accounts.models import User
from orders.models import Order
from store.checkout import start_checkout
from tests.conftest_checkout import checkout_body, make_product, variant_of
from tests.test_concurrency import run_parallel

pytestmark = pytest.mark.django_db(transaction=True)


def test_same_key_twice_at_once_creates_one_order():
    p = make_product(stock=5)
    u = User.objects.create_user(email="c@x.com", password="rose-garden-2026", username="c1")
    results = run_parallel(lambda: start_checkout(u, checkout_body(p, key="same")), lambda: start_checkout(u, checkout_body(p, key="same")))
    assert [k for k, _ in results] == ["ok", "ok"], results
    assert results[0][1]["orderId"] == results[1][1]["orderId"]
    assert Order.objects.count() == 1 and variant_of(p).reserved == 1
