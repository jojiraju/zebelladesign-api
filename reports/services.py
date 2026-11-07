from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from orders.models import Order

IST = ZoneInfo("Asia/Kolkata")


def daily_stats(days: int) -> list[dict]:
    """Sales per IST day, calculated from orders so the figures can never drift from them."""
    first_day = timezone.now().astimezone(IST).date() - timedelta(days=days - 1)
    orders = (
        Order.objects.filter(payment_status="paid", created_at__gte=datetime.combine(first_day, time.min, tzinfo=IST))
        .exclude(fulfillment_status="cancelled")
        .prefetch_related("items", "items__product")
    )
    stats: dict[str, dict] = {}
    for order in orders:
        key = order.created_at.astimezone(IST).date().isoformat()
        day = stats.setdefault(key, {"day": key, "orders": 0, "revenue": 0, "discount": 0, "products": {}, "categories": {}})
        day["orders"] += 1
        day["revenue"] += order.total
        day["discount"] += order.discount
        for item in order.items.all():
            product = day["products"].setdefault(item.product_ref, {"name": item.name, "qty": 0, "revenue": 0})
            product["qty"] += item.quantity
            product["revenue"] += item.line_total
            slug = item.product.category_id if item.product else "unknown"
            category = day["categories"].setdefault(slug, {"qty": 0, "revenue": 0})
            category["qty"] += item.quantity
            category["revenue"] += item.line_total
    return [stats[k] for k in sorted(stats)]
