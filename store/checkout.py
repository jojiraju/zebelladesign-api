"""Storefront checkout: stock holds, payment sessions and hold expiry.

Lock order, everywhere in this app: (checkout only: the customer's user row), order row, coupon row, then variant rows
sorted by (product, key).
"""
import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, ValidationError

from accounts.models import User
from catalog.models import Variant
from orders.gateway import GatewayError, GatewayNotConfigured, get_gateway, payment_mode, public_key
from orders.ids import new_order_id
from orders.models import Order, OrderItem
from store.pricing import parse_items, quote_for
from store.validation import clean_address

KEY = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
NO_LONGER_PAYABLE = "This order can no longer be paid. Please place a new order."


class PaymentStartFailed(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "We couldn't start your payment. Please try again."
    default_code = "payment_unavailable"


def payment_session(order: Order) -> dict:
    return {
        "orderId": order.pk,
        "providerOrderId": order.provider_order_id,
        "amount": order.total,
        "currency": "INR",
        "publicKey": public_key(),
        "mode": order.payment_mode,
        "email": order.email,
    }


def lock_variants(pairs) -> dict[tuple[str, str], Variant]:
    """Locks the variants for (product_id, key) pairs in a fixed order so concurrent checkouts can't deadlock."""
    product_ids = sorted({p for p, _ in pairs})
    rows = Variant.objects.select_for_update().filter(product_id__in=product_ids).order_by("product_id", "key")
    wanted = set(pairs)
    return {(str(v.product_id), v.key): v for v in rows if (str(v.product_id), v.key) in wanted}


@transaction.atomic
def release_hold(order: Order, reason: str) -> Order:
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.fulfillment_status != "awaiting_payment":
        return order
    items = list(order.items.all())
    variants = lock_variants([(i.product_ref, i.variant_key) for i in items])
    for i in items:
        v = variants.get((i.product_ref, i.variant_key))
        if v is not None:
            v.reserved = max(0, v.reserved - i.quantity)
            v.save(update_fields=["reserved"])
    order.fulfillment_status = "cancelled"
    order.cancel_reason = reason
    if order.payment_status != "paid":
        order.payment_status = "failed"
    order.save(update_fields=["fulfillment_status", "cancel_reason", "payment_status", "updated_at"])
    return order


def hold_is_live(order: Order) -> bool:
    return order.fulfillment_status == "awaiting_payment" and order.hold_expires_at is not None and order.hold_expires_at > timezone.now()


def expire_if_due(order: Order) -> Order:
    if order.fulfillment_status == "awaiting_payment" and order.hold_expires_at is not None and order.hold_expires_at <= timezone.now():
        return release_hold(order, "Payment not completed")
    return order


def _clean_checkout(data) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("Send the checkout as a JSON object.")
    key = data.get("idempotencyKey")
    if not isinstance(key, str) or not KEY.match(key):
        raise ValidationError({"idempotencyKey": ["Please try again."]})
    email = User.objects.normalize_email(data.get("email") if isinstance(data.get("email"), str) else "")
    try:
        validate_email(email)
    except DjangoValidationError as exc:
        raise ValidationError({"email": ["Enter a valid email address."]}) from exc
    shipping = clean_address(data.get("shippingAddress"))
    billing = clean_address(data["billingAddress"]) if data.get("billingAddress") else {}
    return {
        "key": key,
        "email": email,
        "shipping": shipping,
        "billing": billing,
        "items": parse_items(data.get("items", [])),
        "coupon_code": data.get("couponCode"),
        "method_id": data.get("shippingMethodId"),
    }


def _ensure_provider_order(order: Order) -> Order:
    """Creates the Razorpay order if the hold doesn't have one yet."""
    if order.provider_order_id:
        return order
    try:
        provider_id = get_gateway().create_order(order.total, order.pk, {"orderId": order.pk})
    except GatewayNotConfigured as exc:
        release_hold(order, "Payment could not be started")
        raise PaymentStartFailed() from exc
    except GatewayError as exc:
        from orders.gateway import GatewayRejected

        if isinstance(exc, GatewayRejected):
            release_hold(order, "Payment could not be started")
        raise PaymentStartFailed() from exc  # Unknown outcome: keep the hold so retry can finish it.
    Order.objects.filter(pk=order.pk, provider_order_id="").update(provider_order_id=provider_id)
    order.refresh_from_db()
    return order


@transaction.atomic
def _create_held_order(user, d: dict) -> Order:
    quote, method, coupon = quote_for(user, d["items"], d["coupon_code"], d["method_id"], lock_coupon=True)
    if not quote["lines"]:
        raise ValidationError("Your bag is empty.")
    if quote.get("couponError"):
        raise ValidationError(quote["couponError"])
    issue = next((l["issue"] for l in quote["lines"] if l.get("issue")), None)
    if issue:
        raise ValidationError(issue)
    variants = lock_variants([(l["productId"], l["variantId"]) for l in quote["lines"]])
    for line in quote["lines"]:  # The quote read stock before the locks; check again under them.
        v = variants.get((line["productId"], line["variantId"]))
        available = 0 if v is None else v.stock - v.reserved
        if line["quantity"] > available:
            raise ValidationError("Sold out." if available <= 0 else f"Only {available} left.")
    for line in quote["lines"]:
        v = variants[(line["productId"], line["variantId"])]
        v.reserved += line["quantity"]
        v.save(update_fields=["reserved"])
    order = Order.objects.create(
        id=new_order_id(),
        user=user,
        email=d["email"],
        phone=d["shipping"]["phone"],
        shipping_address=d["shipping"],
        billing_address=d["billing"],
        shipping_method_id=method.id,
        subtotal=quote["subtotal"],
        discount=quote["discount"],
        coupon_code=quote.get("couponCode", ""),
        shipping=quote["shipping"],
        tax_included=quote["taxIncluded"],
        total=quote["total"],
        payment_mode=payment_mode(),
        payment_status="created",
        fulfillment_status="awaiting_payment",
        idempotency_key=d["key"],
        hold_expires_at=timezone.now() + timedelta(minutes=settings.PAYMENT_HOLD_MINUTES),
    )
    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order, product_id=line["productId"], product_ref=line["productId"], variant_key=line["variantId"],
                name=line["name"], sku=line["sku"], image=_image_path(line.get("image")), size=line.get("size") or "",
                color=line.get("color") or "", quantity=line["quantity"], unit_price=line["unitPrice"],
                list_price=line["listPrice"], line_total=line["lineTotal"],
            )
            for line in quote["lines"]
        ]
    )
    return order


def _image_path(url: str | None) -> str:
    from uploads.refs import to_path

    return to_path(url or "")


def _release_my_other_holds(user, key: str) -> None:
    """A new bag replaces the shopper's earlier unpaid checkout, so that hold doesn't block their own coupon or stock."""
    for old in Order.objects.filter(user=user, fulfillment_status="awaiting_payment").exclude(idempotency_key=key):
        if old.payment_status != "paid":
            release_hold(old, "Replaced by a newer checkout")


def start_checkout(user, data) -> dict:
    d = _clean_checkout(data)
    _release_my_other_holds(user, d["key"])  # Own transactions, before any coupon/variant lock is taken.
    with transaction.atomic():
        # One checkout per customer at a time, so a double click can't create two orders for one key.
        User.objects.select_for_update().filter(pk=user.pk).first()
        existing = Order.objects.filter(user=user, idempotency_key=d["key"], fulfillment_status="awaiting_payment").first()
        if existing is not None:
            existing = expire_if_due(existing)
        order = existing if existing is not None and hold_is_live(existing) else _create_held_order(user, d)
    return payment_session(_ensure_provider_order(order))


def retry(user, order_id) -> dict:
    order = Order.objects.filter(pk=order_id, user=user).first() if isinstance(order_id, str) else None
    if order is None:
        raise NotFound("Order not found.")
    order = expire_if_due(order)
    if not hold_is_live(order) or order.payment_status == "paid":
        raise ValidationError(NO_LONGER_PAYABLE)
    return payment_session(_ensure_provider_order(order))
