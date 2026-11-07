import threading

import pytest
from django.db import connection, connections
from rest_framework.exceptions import ValidationError

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]


@pytest.fixture(autouse=True)
def _postgres_only():
    if connection.vendor != "postgresql":
        pytest.skip("Needs PostgreSQL row locks")


def run_parallel(*fns):
    results, barrier = [], threading.Barrier(len(fns))

    def wrap(fn):
        barrier.wait()
        try:
            results.append(("ok", fn()))
        except Exception as exc:  # noqa: BLE001 - recorded for the assertion
            results.append(("err", exc))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=wrap, args=(fn,)) for fn in fns]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


def test_simultaneous_stock_adjustments(make_user):
    from catalog.models import Product, Variant
    from catalog.services import adjust_stock
    from tests.conftest_catalog import category

    actor = make_user(role="admin")
    p = Product.objects.create(name="P", slug="p", sku="S", category=category(), price=100)
    Variant.objects.create(product=p, key="m", sku="S-M", stock=5)
    results = run_parallel(*[lambda: adjust_stock(actor, str(p.pk), "m", -3, "count")] * 2)
    kinds = sorted(k for k, _ in results)
    assert kinds == ["err", "ok"]
    assert isinstance(next(v for k, v in results if k == "err"), ValidationError)
    assert Variant.objects.get(product=p, key="m").stock == 2
