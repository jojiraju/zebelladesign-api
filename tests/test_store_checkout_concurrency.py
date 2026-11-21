import pytest

from accounts.models import User
from catalog.models import Coupon
from orders.models import Order
from store.checkout import start_checkout
from tests.conftest_checkout import checkout_body, make_product, variant_of
from tests.test_concurrency import run_parallel

pytestmark = pytest.mark.django_db(transaction=True)


def customers(n):
    return [User.objects.create_user(email=f"c{i}@x.com", password="rose-garden-2026", username=f"c{i}") for i in range(n)]


def test_two_shoppers_last_unit_one_wins():
    p = make_product(stock=1)
    a, b = customers(2)
    results = run_parallel(lambda: start_checkout(a, checkout_body(p, key="a")), lambda: start_checkout(b, checkout_body(p, key="b")))
    kinds = sorted(k for k, _ in results)
    assert kinds == ["err", "ok"], results
    err = next(v for k, v in results if k == "err")
    assert "Sold out." in str(err.detail)
    assert variant_of(p).reserved == 1
    assert Order.objects.filter(fulfillment_status="awaiting_payment").count() == 1


def test_one_use_coupon_two_concurrent_checkouts():
    p = make_product(stock=10)
    Coupon.objects.create(code="ONLYONE", type="percent", value=10, usage_limit=1)
    a, b = customers(2)
    results = run_parallel(
        lambda: start_checkout(a, checkout_body(p, key="a", couponCode="ONLYONE")),
        lambda: start_checkout(b, checkout_body(p, key="b", couponCode="ONLYONE")),
    )
    assert sorted(k for k, _ in results) == ["err", "ok"], results
    assert Order.objects.filter(coupon_code="ONLYONE").count() == 1
