from datetime import timedelta
from hashlib import sha256

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from audit.service import record
from catalog.models import Variant
from catalog.services import adjust_stock
from orders.gateway import GatewayError, GatewayNotConfigured, GatewayRejected, get_gateway
from orders import notifications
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
    if status == "shipped":
        transaction.on_commit(lambda: notifications.send_shipped(order.pk))
    elif status == "delivered":
        transaction.on_commit(lambda: notifications.send_delivered(order.pk))
    elif status == "cancelled" and order.payment_status == "refund_pending":
        transaction.on_commit(lambda: notifications.send_cancelled(order.pk))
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
    # The customer hears once: when tracking ships the order, or when it is the first tracking for a shipped order.
    tell_customer = order.fulfillment_status == "packed" or (order.fulfillment_status == "shipped" and not order.tracking)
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
    if tell_customer:
        transaction.on_commit(lambda: notifications.send_shipped(order.pk))
    return order


# After this long, an attempt the provider has no record of never reached it.
UNCONFIRMED_GIVE_UP = timedelta(minutes=15)
UNCONFIRMED = ("initiated", "unknown")


def _settle(order: Order) -> None:
    """Marks an order refunded once the provider has processed refunds covering the whole total."""
    processed = sum(r.amount for r in order.refunds.all() if r.status == "processed")
    if order.total and processed >= order.total:
        order.payment_status = "refunded"


def _gateway_key(order_id: str, attempt: str) -> str:
    return sha256(f"{order_id}:{attempt}".encode()).hexdigest()[:32]


@transaction.atomic
def _claim_attempt(actor, order_id: str, amount: int, reason: str, attempt: str):
    """Records the attempt before any money moves. Returns the row, and whether the provider must be called."""
    order = lock_order(order_id)
    key = _gateway_key(order.pk, attempt)
    existing = order.refunds.filter(idempotency_key=key).first()
    if existing:
        if existing.amount != amount:
            raise ValidationError("This refund attempt was for a different amount. Reload the order and try again.")
        if existing.status == "failed":
            raise ValidationError("This refund attempt failed. Reload the order and try again.")
        return existing, existing.status in UNCONFIRMED
    if order.payment_status not in ("paid", "refund_pending"):
        raise ValidationError("Only a paid order can be refunded.")
    if not order.provider_payment_id:
        raise ValidationError("This order has no payment to refund.")
    # Attempts with an unknown outcome count: that money may already have gone.
    remaining = order.total - sum(r.amount for r in order.refunds.all() if r.status != "failed")
    if amount > remaining:
        raise ValidationError("The refund is more than the amount left on this order.")
    row = Refund.objects.create(order=order, idempotency_key=key, amount=amount, status="initiated", reason=reason, actor=actor.email)
    return row, True


def issue_refund(actor, order_id: str, amount, reason: str, attempt: str) -> Order:
    """
    `attempt` identifies one press of the refund button: repeats of it can never pay out twice.

    The row is committed before the provider is called and no lock is held during the call. A second
    request waits for nothing, and sees this attempt counted against the remaining amount.
    """
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise ValidationError("Enter a refund amount above zero.")
    if not isinstance(attempt, str) or not 8 <= len(attempt) <= 100:
        raise ValidationError("This refund request is missing its attempt key. Reload the page and try again.")
    reason = str(reason or "")[:300]
    row, call = _claim_attempt(actor, order_id, amount, reason, attempt)
    if not call:
        return Order.objects.get(pk=order_id)
    payment_id = Order.objects.values_list("provider_payment_id", flat=True).get(pk=order_id)
    notes = {"orderId": order_id, "reason": reason, "refundKey": row.idempotency_key}
    try:
        result = get_gateway().refund(payment_id, amount, row.idempotency_key, notes)
    except GatewayRejected:
        row.delete()  # A definite no: no money moved, so there is nothing to record.
        raise
    except GatewayNotConfigured:
        row.delete()
        raise
    except GatewayError as exc:
        with transaction.atomic():
            Refund.objects.filter(pk=row.pk).update(status="unknown")
            record(actor, "order.refund", order_id, {"amount": amount, "status": "unknown"})
        raise GatewayError(
            "Razorpay did not confirm this refund, and it may still have gone through. "
            "Open this order again shortly to see its status before retrying."
        ) from exc
    with transaction.atomic():
        order = lock_order(order_id)
        Refund.objects.filter(pk=row.pk).update(provider_refund_id=result.id, status=result.status)
        _settle(order)
        order.save()
        record(actor, "order.refund", order.pk, {"amount": amount, "status": result.status})
    return order


def _latest_status(gateway, payment_id: str, refund: Refund) -> tuple[str, str] | None:
    """The provider's view of a refund as (status, id), or None when there is nothing new to apply."""
    try:
        if refund.status == "pending":
            result = gateway.fetch_refund(payment_id, refund.provider_refund_id)
        else:
            result = gateway.find_refund(payment_id, refund.idempotency_key)
    except (GatewayError, GatewayNotConfigured):
        return None
    if result is not None:
        return result.status, result.id
    if timezone.now() - refund.at > UNCONFIRMED_GIVE_UP:
        return "failed", ""
    return None


def sync_pending_refunds(order_id: str) -> None:
    """Asks the provider about unsettled refunds. Never raises: the order still loads if this fails."""
    unsettled = list(Refund.objects.filter(order_id=order_id, status__in=("pending", *UNCONFIRMED)))
    if not unsettled:
        return
    gateway = get_gateway()
    payment_id = Order.objects.values_list("provider_payment_id", flat=True).get(pk=order_id)
    # The provider is asked first, outside the lock, so a slow provider never blocks anyone else.
    updates = [(r, _latest_status(gateway, payment_id, r)) for r in unsettled]
    updates = [(r, u) for r, u in updates if u and (u[0] != r.status or (u[1] and u[1] != r.provider_refund_id))]
    if not updates:
        return
    with transaction.atomic():
        order = lock_order(order_id)
        for refund, (status, provider_id) in updates:
            refund.status = status
            refund.provider_refund_id = provider_id or refund.provider_refund_id
            refund.save(update_fields=["status", "provider_refund_id"])
        _settle(order)
        order.save()
