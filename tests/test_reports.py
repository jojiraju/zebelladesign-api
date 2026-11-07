from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from catalog.models import Product
from reports.models import ProductEvent
from reports.services import daily_stats
from tests.conftest_orders import make_order

IST = ZoneInfo("Asia/Kolkata")


def ist_yesterday(hour=12, minute=0):
    d = timezone.now().astimezone(IST).date() - timedelta(days=1)
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=IST)


def test_shape_and_values():
    order = make_order(total=100000, qty=2, created_at=ist_yesterday(), discount=500)
    item = order.items.first()
    [day] = daily_stats(30)
    assert day["day"] == ist_yesterday().date().isoformat()
    assert (day["orders"], day["revenue"], day["discount"]) == (1, 100000, 500)
    assert day["products"][item.product_ref] == {"name": item.name, "qty": 2, "revenue": 100000}
    assert day["categories"]["dresses"] == {"qty": 2, "revenue": 100000}


def test_just_after_midnight_ist_counts_for_the_ist_day():
    # 00:30 IST is still the previous day in UTC.
    created = ist_yesterday(0, 30)
    assert created.astimezone(ZoneInfo("UTC")).date() != created.date()
    make_order(created_at=created)
    assert [d["day"] for d in daily_stats(30)] == [created.date().isoformat()]


@pytest.mark.parametrize(
    "payment,status",
    [("failed", "awaiting_payment"), ("pending", "awaiting_payment"), ("refunded", "cancelled"), ("paid", "cancelled"), ("refund_pending", "cancelled")],
)
def test_non_sales_excluded(payment, status):
    make_order(payment=payment, status=status, created_at=ist_yesterday())
    assert daily_stats(30) == []


def test_days_window_excludes_older():
    make_order(created_at=timezone.now() - timedelta(days=40))
    make_order(created_at=ist_yesterday())
    assert len(daily_stats(30)) == 1
    assert len(daily_stats(60)) == 2


def test_oldest_first():
    make_order(created_at=ist_yesterday())
    make_order(created_at=ist_yesterday() - timedelta(days=3))
    days = [d["day"] for d in daily_stats(30)]
    assert days == sorted(days)


def test_deleted_product_still_counted():
    order = make_order(created_at=ist_yesterday())
    Product.objects.filter(pk=order.items.first().product_id).delete()
    [day] = daily_stats(30)
    assert day["orders"] == 1
    assert day["categories"]["unknown"]["qty"] == 2


def test_stats_endpoint(api_as):
    make_order(created_at=ist_yesterday())
    r = api_as("editor").get("/api/admin/stats/daily", {"days": 30})
    assert r.status_code == 200
    assert isinstance(r.data, list) and r.data[0]["orders"] == 1
    assert api_as("editor").get("/api/admin/stats/daily", {"days": "many"}).status_code == 400


def test_events_filter(api_as):
    now = timezone.now()
    old = ProductEvent.objects.create(product_id="p1", name="P", type="view")
    ProductEvent.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=10))
    ProductEvent.objects.create(product_id="p2", name="Q", type="cart")
    client = api_as("admin")
    since = int((now - timedelta(days=1)).timestamp() * 1000)
    r = client.get("/api/admin/events", {"from": since})
    assert [e["productId"] for e in r.data["results"]] == ["p2"]
    assert set(r.data["results"][0]) >= {"productId", "name", "type", "createdAt"}
    assert client.get("/api/admin/events").data["count"] == 2
