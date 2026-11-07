from hashlib import sha256

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from audit.service import record
from catalog.models import Variant
from catalog.services import adjust_stock
from orders.gateway import GatewayError, GatewayNotConfigured, get_gateway
from orders.models import Order, OrderNote, Refund

NEXT_STATUS = {
    "awaiting_payment": ["cancelled"],
    "processing": ["packed", "cancelled"],
    "packed": ["shipped", "cancelled"],
    "shipped": ["delivered"],
    "delivered": [],
    "cancelled": [],
}


def lock_order(order_id: str) -> Order:
    try:
        return Order.objects.select_for_update().get(pk=order_id)
    except Order.DoesNotExist as exc:
        raise NotFound("Order not found.") from exc


def _release_stock(actor, order: Order, was_status: str) -> None:
    for item in order.items.order_by("product_ref", "variant_key"):
        if was_status == "awaiting_payment":
            # Stock was only held, not taken.
            variant = Variant.objects.select_for_update().filter(product_id=item.product_id, key=item.variant_key).first()
            if variant:
                variant.reserved = max(0, variant.reserved - item.quantity)
                variant.save(update_fields=["reserved"])
        elif Variant.objects.filter(product_id=item.product_id, key=item.variant_key).exists():
            adjust_stock(actor, str(item.product_id), item.variant_key, item.quantity, "order cancelled", order_id=order.pk, audit=False)


@transaction.atomic
def change_status(actor, order_id: str, status: str) -> Order:
    order = lock_order(order_id)
    was = order.fulfillment_status
    if status not in NEXT_STATUS.get(was, []):
        raise ValidationError(f"An order that is {was.replace('_', ' ')} can't move to {str(status).replace('_', ' ')}.")
    if status == "cancelled":
        _release_stock(actor, order, was)
        order.cancel_reason = order.cancel_reason or "Cancelled by admin"
        if order.payment_status == "paid":
            order.payment_status = "refund_pending"
    elif order.payment_status != "paid":
        raise ValidationError("This order hasn't been paid yet.")
    order.fulfillment_status = status
    order.save()
    record(actor, "order.status", order.pk, {"to": status})
    return order


@transaction.atomic
def add_note(actor, order_id: str, text: str) -> Order:
    order = lock_order(order_id)
    text = str(text or "").strip()
    if not text:
        raise ValidationError("Write a note first.")
    OrderNote.objects.create(order=order, text=text, by=actor.email)
    record(actor, "order.note", order.pk)
    return order


@transaction.atomic
def save_tracking(actor, order_id: str, carrier: str, tracking_number: str, url: str = "") -> Order:
    order = lock_order(order_id)
    carrier, tracking_number = str(carrier or "").strip(), str(tracking_number or "").strip()
    if not carrier or not tracking_number:
        raise ValidationError("Carrier and tracking number are required.")
    if order.payment_status != "paid" or order.fulfillment_status == "cancelled":
        raise ValidationError("Tracking can only be added to a paid, active order.")
    order.tracking = {
        "carrier": carrier,
        "trackingNumber": tracking_number,
        "url": str(url or ""),
        "shippedAt": round(timezone.now().timestamp() * 1000),
    }
    if order.fulfillment_status == "packed":
        order.fulfillment_status = "shipped"
    order.save()
    record(actor, "order.tracking", order.pk, {"carrier": carrier})
    return order


def _settle(order: Order) -> None:
    """Marks an order refunded once Razorpay has processed refunds covering the whole total."""
    processed = sum(r.amount for r in order.refunds.all() if r.status == "processed")
    if order.total and processed >= order.total:
        order.payment_status = "refunded"


@transaction.atomic
def issue_refund(actor, order_id: str, amount, reason: str = "") -> Order:
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise ValidationError("Enter a refund amount above zero.")
    # The lock is held across the gateway call, so a second refund waits and then sees this one.
    order = lock_order(order_id)
    if order.payment_status not in ("paid", "refund_pending"):
        raise ValidationError("Only a paid order can be refunded.")
    if not order.provider_payment_id:
        raise ValidationError("This order has no payment to refund.")
    earlier = [r for r in order.refunds.all() if r.status != "failed"]
    remaining = order.total - sum(r.amount for r in earlier)
    if amount > remaining:
        raise ValidationError("The refund is more than the amount left on this order.")
    # Stable across retries of the same attempt, different for a later refund of the same amount.
    key = sha256(f"{order.pk}:{amount}:{len(earlier)}".encode()).hexdigest()[:32]
    reason = str(reason or "")[:300]
    result = get_gateway().refund(order.provider_payment_id, amount, key, {"orderId": order.pk, "reason": reason})
    Refund.objects.create(
        order=order, provider_refund_id=result.id, amount=amount, status=result.status, reason=reason, actor=actor.email
    )
    _settle(order)
    order.save()
    record(actor, "order.refund", order.pk, {"amount": amount, "status": result.status})
    return order


def sync_pending_refunds(order_id: str) -> None:
    """Asks the provider about pending refunds. Never raises: the order still loads if this fails."""
    if not Refund.objects.filter(order_id=order_id, status="pending").exists():
        return
    gateway = get_gateway()
    with transaction.atomic():
        order = lock_order(order_id)
        for refund in order.refunds.filter(status="pending"):
            try:
                result = gateway.fetch_refund(order.provider_payment_id, refund.provider_refund_id)
            except (GatewayError, GatewayNotConfigured):
                continue
            if result.status != refund.status:
                refund.status = result.status
                refund.save(update_fields=["status"])
        _settle(order)
        order.save()
