"""Confirming storefront payments. A payment counts only after the backend checked it with Razorpay,
whether the news arrives from the shopper's browser or from Razorpay's webhook, and it counts once."""
import json
import logging

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from catalog.models import Coupon, InventoryMovement, Product
from orders.gateway import GatewayError, GatewayNotConfigured, PaymentInfo, get_gateway, verify_webhook_signature
from orders.models import Order, OrderNote
from store import emails
from store.cart import remove_lines
from store.checkout import lock_variants

logger = logging.getLogger(__name__)

NOT_CONFIRMED = "We couldn't confirm this payment."
LATE_NO_STOCK = "Paid after the hold expired and stock ran out — refund or restock."
ACTOR = "store"


@transaction.atomic
def mark_paid(order_id: str, payment: PaymentInfo) -> Order:
    """Idempotent. Lock order: order, coupon, variants (as in store.checkout)."""
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.payment_status in ("paid", "refund_pending", "refunded"):
        return order
    coupon = Coupon.objects.select_for_update().filter(code__iexact=order.coupon_code).first() if order.coupon_code else None
    items = list(order.items.all())
    variants = lock_variants([(i.product_ref, i.variant_key) for i in items])
    was_held = order.fulfillment_status == "awaiting_payment"

    if not was_held:  # The hold expired before the payment arrived.
        can_fill = all(
            (v := variants.get((i.product_ref, i.variant_key))) is not None and v.stock - v.reserved >= i.quantity for i in items
        )
    else:
        can_fill = True

    if can_fill:
        for i in items:
            v = variants.get((i.product_ref, i.variant_key))
            if v is None:
                continue  # Variant deleted since: nothing to take, staff will see the order.
            v.stock -= i.quantity
            if was_held:
                v.reserved = max(0, v.reserved - i.quantity)
            v.save(update_fields=["stock", "reserved"])
            InventoryMovement.objects.create(
                product_id=i.product_ref, variant_key=i.variant_key, delta=-i.quantity, reason="order paid", order_id=order.pk, actor=ACTOR
            )
            if i.product_id:
                Product.objects.filter(pk=i.product_id).update(sold_count=F("sold_count") + i.quantity)
        order.fulfillment_status = "processing"
        order.cancel_reason = ""
    else:
        OrderNote.objects.create(order=order, text=LATE_NO_STOCK, by=ACTOR)

    if coupon is not None:
        coupon.used_count += 1
        coupon.save(update_fields=["used_count"])
    order.payment_status = "paid"
    order.provider_payment_id = payment.id
    order.paid_at = timezone.now()
    order.save()

    if order.user_id:
        remove_lines(order.user, [{"productId": i.product_ref, "variantId": i.variant_key, "quantity": i.quantity} for i in items])
    if can_fill:
        transaction.on_commit(lambda: _send_confirmation(order.pk))
    return order


def _send_confirmation(order_id: str) -> None:
    order = Order.objects.prefetch_related("items").get(pk=order_id)
    lines = "\n".join(f"- {i.name}{f' ({i.size})' if i.size else ''} x {i.quantity}" for i in order.items.all())
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} is confirmed",
        f"Thank you for your order.\n\nOrder {order.pk}\n{lines}\n\nTotal paid: Rs {order.total / 100:,.2f}\n\n"
        "We'll email you again when it ships.\n\nZebella Designs",
    )


def _check_and_mark(order: Order, payment: PaymentInfo) -> str:
    """Marks paid if Razorpay's own record matches this order. Returns paid or pending; raises on mismatch."""
    if payment.order_id != order.provider_order_id or payment.amount != order.total:
        raise ValidationError(NOT_CONFIRMED)
    if payment.status == "authorized":
        payment = get_gateway().capture(payment.id, order.total)
    if payment.status != "captured":
        return "pending"
    mark_paid(order.pk, payment)
    return "paid"


def confirm_from_browser(user, data) -> dict:
    if not isinstance(data, dict):
        raise ValidationError(NOT_CONFIRMED)
    order = Order.objects.filter(pk=data.get("orderId"), user=user).first() if isinstance(data.get("orderId"), str) else None
    if order is None:
        raise NotFound("Order not found.")
    payment_id, provider_order, signature = (data.get(k) for k in ("razorpay_payment_id", "razorpay_order_id", "razorpay_signature"))
    if not all(isinstance(v, str) and v for v in (payment_id, provider_order, signature)) or provider_order != order.provider_order_id:
        raise ValidationError(NOT_CONFIRMED)
    gateway = get_gateway()
    if not gateway.verify_payment_signature(order.provider_order_id, payment_id, signature):
        raise ValidationError(NOT_CONFIRMED)
    if order.payment_status == "paid":
        return {"state": "paid"}
    try:
        payment = gateway.fetch_payment(payment_id)
        return {"state": _check_and_mark(order, payment)}
    except (GatewayError, GatewayNotConfigured):
        logger.warning("Could not confirm payment %s for %s yet", payment_id, order.pk)
        return {"state": "pending"}  # The webhook will settle it.


def handle_webhook(body: bytes, signature: str) -> None:
    if not verify_webhook_signature(body, signature):
        raise ValidationError("Invalid signature.")
    try:
        event = json.loads(body)
        entity = event["payload"]["payment"]["entity"]
        payment = PaymentInfo(entity["id"], entity.get("order_id") or "", int(entity.get("amount") or 0), entity.get("status", ""))
    except (ValueError, KeyError, TypeError):
        return  # Signed but not a payment event we understand.
    name = event.get("event")
    order = Order.objects.filter(provider_order_id=payment.order_id).first() if payment.order_id else None
    if order is None:
        return
    if name in ("payment.captured", "order.paid", "payment.authorized"):
        if payment.amount != order.total:
            logger.error("Webhook amount %s doesn't match order %s total %s", payment.amount, order.pk, order.total)
            return
        if name == "payment.authorized":
            # Without auto-capture an authorized payment is refunded by Razorpay after a few days: capture it here
            # in case the shopper's browser never reports back.
            if order.payment_status == "paid":
                return
            payment = get_gateway().capture(payment.id, order.total)
            if payment.status != "captured":
                return
        mark_paid(order.pk, PaymentInfo(payment.id, payment.order_id, payment.amount, "captured"))
    elif name == "payment.failed":
        Order.objects.filter(pk=order.pk, payment_status__in=("created", "pending")).update(payment_status="failed")
