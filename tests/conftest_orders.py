from django.utils import timezone

from catalog.models import Product, Variant
from orders.models import Order, OrderItem
from tests.conftest_catalog import category

_n = {"v": 24000}


def make_order(*, status="processing", payment="paid", total=100000, qty=2, stock=5, reserved=0, user=None, created_at=None, with_payment_id=True, **over):
    _n["v"] += 1
    oid = f"ZB-{_n['v']}"
    product = Product.objects.create(name=f"P {oid}", slug=f"p-{oid.lower()}", sku="S", category=category(), price=50000)
    Variant.objects.create(product=product, key="m", sku="S-M", stock=stock, reserved=reserved)
    fields = {
        "id": oid, "user": user, "email": "c@example.com", "phone": "9000000000",
        "shipping_address": {"fullName": "C", "line1": "1 Road", "city": "Kochi", "state": "Kerala", "pincode": "682001"},
        "subtotal": total, "discount": 0, "shipping": 0, "tax_included": 0, "total": total, "payment_mode": "test",
        "payment_status": payment, "fulfillment_status": status,
        "provider_payment_id": "pay_abc" if with_payment_id else "",
        "paid_at": timezone.now() if payment == "paid" else None,
        "created_at": created_at or timezone.now(),
    }
    order = Order.objects.create(**{**fields, **over})
    OrderItem.objects.create(
        order=order, product=product, product_ref=str(product.pk), variant_key="m", name=product.name, sku="S-M",
        size="M", quantity=qty, unit_price=total // qty, line_total=total,
    )
    return order
