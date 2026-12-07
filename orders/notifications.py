"""Emails to the customer about their order: confirmed, shipped, delivered, cancelled.

Each email has a designed HTML version (orders.email_html) and a plain-text version for clients that don't show HTML.
"""
from django.conf import settings

from orders import email_html as design
from orders.models import Order
from store import emails

SIGN_OFF = "\n\nZebella Designs"


def _order(order_id: str) -> Order:
    return Order.objects.prefetch_related("items").get(pk=order_id)


def _first_name(order: Order) -> str:
    name = str((order.shipping_address or {}).get("fullName") or "").strip()
    return name.split()[0] if name else ""


def _hello(order: Order, text: str) -> str:
    name = _first_name(order)
    return f"{text[0].upper()}{text[1:]}" if not name else f"{name}, {text[0].lower()}{text[1:]}"


def _lines(order: Order) -> str:
    return "\n".join(f"- {i.name}{f' ({i.size})' if i.size else ''} x {i.quantity}" for i in order.items.all())


def _tracking_details(tracking: dict | None) -> str:
    if not tracking:
        return ""
    lines = [f"Courier: {tracking.get('carrier', '')}", f"Tracking number: {tracking.get('trackingNumber', '')}"]
    if tracking.get("url"):
        lines.append(f"Track it here: {tracking['url']}")
    return "\n".join(lines) + "\n\n"


def send_confirmation(order_id: str) -> None:
    order = _order(order_id)
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} is confirmed",
        f"Thank you for your order.\n\nOrder {order.pk}\n{_lines(order)}\n\nTotal paid: Rs {order.total / 100:,.2f}\n\n"
        f"We'll email you again when it ships.{SIGN_OFF}",
        design.render(
            order, preheader=f"We've received your order {order.pk}.", heading="Thank you for your order",
            intro=_hello(order, "We've received your order and we're getting it ready. We'll email you again when it ships."),
            steps=1, button=("View your order", design.order_link(order)), show_totals=True, show_address=True,
        ),
    )


def send_shipped(order_id: str) -> None:
    order = _order(order_id)
    track = (order.tracking or {}).get("url") or design.order_link(order)
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} has shipped",
        f"Good news! Your order {order.pk} is on its way.\n\n{_tracking_details(order.tracking)}"
        f"You can follow your order at {design.order_link(order)}.{SIGN_OFF}",
        design.render(
            order, preheader="Your Zebella order is on its way.", heading="Your order is on its way",
            intro=_hello(order, "Good news! Your order has left us and is heading to you."),
            steps=2, extra=design.tracking_box(order.tracking), button=("Track your order", track), show_address=True,
        ),
    )


def send_delivered(order_id: str) -> None:
    order = _order(order_id)
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} has been delivered",
        f"Your order {order.pk} has been delivered. We hope you love it!\n\n"
        f"Thank you for shopping with Zebella Designs.{SIGN_OFF}",
        design.render(
            order, preheader="Your Zebella order has arrived.", heading="Your order has been delivered",
            intro=_hello(order, "Your order has been delivered. We hope you love it! Thank you for shopping with Zebella Designs."),
            steps=3, button=("Shop new arrivals", settings.SITE_URL),
        ),
    )


def send_cancelled(order_id: str) -> None:
    order = _order(order_id)
    when = "Refunds usually reach your account within 5-7 working days."
    refund = f"Your payment of Rs {order.total / 100:,.2f} will be refunded to the original payment method. {when}"
    refund_html = f"Your payment of {design.rupees(order.total)} will be refunded to the original payment method. {when}"
    emails.send(
        order.email,
        f"Your Zebella Designs order {order.pk} has been cancelled",
        f"Your order {order.pk} has been cancelled.\n\n{refund}\n\n"
        f"If you have any questions, contact us at {settings.SITE_URL}/contact.{SIGN_OFF}",
        design.render(
            order, preheader=f"Your order {order.pk} has been cancelled.", heading="Your order has been cancelled",
            intro=_hello(order, "Your order has been cancelled. We're sorry to see it go."),
            extra=design.note_box("Your refund", refund_html),
            button=("Continue shopping", settings.SITE_URL), show_totals=True,
        ),
    )
