"""Emails to the customer when staff move an order along: shipped, delivered, cancelled."""
from django.conf import settings

from orders.models import Order
from store import emails

SIGN_OFF = "\n\nZebella Designs"


def _track_line() -> str:
    return f"You can follow your order at {settings.SITE_URL}/order-tracking"


def _tracking_details(tracking: dict | None) -> str:
    if not tracking:
        return ""
    lines = [f"Courier: {tracking.get('carrier', '')}", f"Tracking number: {tracking.get('trackingNumber', '')}"]
    if tracking.get("url"):
        lines.append(f"Track it here: {tracking['url']}")
    return "\n".join(lines) + "\n\n"


def send_shipped(order_id: str) -> None:
    order = Order.objects.get(pk=order_id)
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} has shipped",
        f"Good news! Your order {order.pk} is on its way.\n\n{_tracking_details(order.tracking)}{_track_line()}.{SIGN_OFF}",
    )


def send_delivered(order_id: str) -> None:
    order = Order.objects.get(pk=order_id)
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} has been delivered",
        f"Your order {order.pk} has been delivered. We hope you love it!\n\n"
        f"Thank you for shopping with Zebella Designs.{SIGN_OFF}",
    )


def send_cancelled(order_id: str) -> None:
    order = Order.objects.get(pk=order_id)
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} has been cancelled",
        f"Your order {order.pk} has been cancelled.\n\n"
        f"Your payment of Rs {order.total / 100:,.2f} will be refunded to the original payment method. "
        "Refunds usually reach your account within 5-7 working days.\n\n"
        f"If you have any questions, contact us at {settings.SITE_URL}/contact.{SIGN_OFF}",
    )
