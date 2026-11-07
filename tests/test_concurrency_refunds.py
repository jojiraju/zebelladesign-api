import pytest
from django.db import connection

from tests.conftest_orders import make_order
from tests.test_concurrency import run_parallel

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]


@pytest.fixture(autouse=True)
def _postgres_only():
    if connection.vendor != "postgresql":
        pytest.skip("Needs PostgreSQL row locks")


def test_simultaneous_full_refunds(make_user, settings):
    from orders.models import Refund
    from orders.services import issue_refund

    settings.PAYMENTS_BACKEND = "fake"
    actor = make_user(role="admin")
    order = make_order(total=1000)
    results = run_parallel(lambda: issue_refund(actor, order.pk, 1000, "x", "attempt-aaa"), lambda: issue_refund(actor, order.pk, 1000, "x", "attempt-bbb"))
    assert sorted(k for k, _ in results) == ["err", "ok"]
    assert Refund.objects.filter(order=order).count() == 1


def test_simultaneous_double_submit_of_one_attempt(make_user, settings):
    from orders.models import Refund
    from orders.services import issue_refund

    settings.PAYMENTS_BACKEND = "fake"
    actor = make_user(role="admin")
    order = make_order(total=1000)
    results = run_parallel(*[lambda: issue_refund(actor, order.pk, 300, "x", "attempt-same")] * 2)
    assert [k for k, _ in results] == ["ok", "ok"]
    assert Refund.objects.filter(order=order).count() == 1
