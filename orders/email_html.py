"""Branded HTML for order emails. Email clients need tables and inline styles, so this is plain string building."""
from html import escape

from django.conf import settings

from uploads.refs import to_url

IVORY, CREAM, LINE = "#FDF8F6", "#f6e9e7", "#efdfe0"
ROSE, ROSE_DEEP, INK, MUTED = "#b96e7c", "#8f4a5b", "#231a1d", "#6e5c61"
SERIF = "Georgia, 'Times New Roman', serif"
SANS = "'Helvetica Neue', Helvetica, Arial, sans-serif"
STEPS = ("Confirmed", "Shipped", "Delivered")


def rupees(paise: int) -> str:
    value = paise / 100
    return f"₹{value:,.0f}" if value == int(value) else f"₹{value:,.2f}"


def order_link(order) -> str:
    if order.user_id:
        return f"{settings.SITE_URL}/account/orders/{order.pk}"
    return f"{settings.SITE_URL}/order-tracking"


def brand_url(name: str) -> str:
    """A logo image from the website's /brand folder (EMAIL_BRAND_URL overrides the folder, e.g. for previews)."""
    return f"{getattr(settings, 'EMAIL_BRAND_URL', '') or settings.SITE_URL + '/brand'}/{name}"


def _logo() -> str:
    """The ZB mark beside the ZE BELLA wordmark, like the website header."""
    return (
        f'<a href="{escape(settings.SITE_URL)}" style="text-decoration:none">'
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 auto"><tr>'
        f'<td valign="middle" style="padding-right:12px"><img src="{escape(brand_url("logo-mark.png"))}" width="58" height="48" alt="ZB"'
        ' style="display:block;width:58px;height:48px;border:0"></td>'
        f'<td valign="middle"><img src="{escape(brand_url("logo-wordmark.png"))}" width="152" height="25" alt="ZE BELLA"'
        f' style="display:block;width:152px;height:25px;border:0;font:400 24px {SERIF};color:{ROSE};letter-spacing:.2em"></td>'
        "</tr></table></a>"
    )


def _button(label: str, href: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:28px auto 8px"><tr>'
        f'<td style="background:{ROSE_DEEP};border-radius:999px">'
        f'<a href="{escape(href)}" style="display:inline-block;padding:14px 34px;font:600 14px {SANS};'
        f'color:#ffffff;text-decoration:none;letter-spacing:.04em">{escape(label)}</a></td></tr></table>'
    )


def _steps(reached: int) -> str:
    cells = []
    for i, name in enumerate(STEPS):
        on = i < reached
        dot = ROSE if on else LINE
        colour = ROSE_DEEP if on else MUTED
        cells.append(
            f'<td align="center" style="width:33%;font:{"600" if on else "400"} 12px {SANS};color:{colour};letter-spacing:.06em">'
            f'<div style="width:14px;height:14px;border-radius:50%;background:{dot};margin:0 auto 8px"></div>'
            f'{name.upper()}</td>'
        )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0 4px"><tr>{"".join(cells)}</tr></table>'


def _items(order) -> str:
    rows = []
    for item in order.items.all():
        image = to_url(item.image) if item.image else ""
        picture = (
            f'<img src="{escape(image)}" width="72" height="90" alt="" '
            f'style="display:block;width:72px;height:90px;object-fit:cover;border-radius:8px;background:{CREAM}">'
            if image else f'<div style="width:72px;height:90px;border-radius:8px;background:{CREAM}"></div>'
        )
        details = " · ".join(x for x in (f"Size {item.size}" if item.size else "", f"Qty {item.quantity}") if x)
        rows.append(
            f'<tr><td style="padding:14px 0;border-bottom:1px solid {LINE};width:88px" valign="top">{picture}</td>'
            f'<td style="padding:14px 12px;border-bottom:1px solid {LINE}" valign="top">'
            f'<div style="font:400 16px {SERIF};color:{INK}">{escape(item.name)}</div>'
            f'<div style="font:400 13px {SANS};color:{MUTED};margin-top:6px">{escape(details)}</div></td>'
            f'<td align="right" style="padding:14px 0;border-bottom:1px solid {LINE};font:600 14px {SANS};color:{INK}" valign="top">'
            f'{rupees(item.line_total)}</td></tr>'
        )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'


def _totals(order) -> str:
    lines = [("Subtotal", rupees(order.subtotal))]
    if order.discount:
        lines.append(("Discount", f"−{rupees(order.discount)}"))
    lines.append(("Shipping", rupees(order.shipping) if order.shipping else "Free"))
    rows = "".join(
        f'<tr><td style="padding:4px 0;font:400 14px {SANS};color:{MUTED}">{k}</td>'
        f'<td align="right" style="padding:4px 0;font:400 14px {SANS};color:{INK}">{v}</td></tr>'
        for k, v in lines
    )
    rows += (
        f'<tr><td style="padding:12px 0 0;border-top:1px solid {LINE};font:600 15px {SANS};color:{INK}">Total</td>'
        f'<td align="right" style="padding:12px 0 0;border-top:1px solid {LINE};font:400 20px {SERIF};color:{ROSE_DEEP}">'
        f'{rupees(order.total)}</td></tr>'
    )
    if order.tax_included:
        rows += f'<tr><td colspan="2" align="right" style="font:400 12px {SANS};color:{MUTED};padding-top:4px">Includes {rupees(order.tax_included)} GST</td></tr>'
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:16px">{rows}</table>'


def _address(order) -> str:
    a = order.shipping_address or {}
    parts = [a.get("fullName"), a.get("line1"), a.get("line2"), ", ".join(x for x in (a.get("city"), a.get("state")) if x), a.get("pincode")]
    text = "<br>".join(escape(str(p)) for p in parts if p)
    if not text:
        return ""
    return _box("Delivering to", f'<div style="font:400 14px/1.6 {SANS};color:{INK}">{text}</div>')


def _box(title: str, inner: str) -> str:
    return (
        f'<div style="background:{IVORY};border:1px solid {LINE};border-radius:12px;padding:18px 20px;margin-top:24px">'
        f'<div style="font:600 11px {SANS};color:{ROSE_DEEP};letter-spacing:.14em;margin-bottom:8px">{escape(title.upper())}</div>'
        f"{inner}</div>"
    )


def tracking_box(tracking: dict | None) -> str:
    if not tracking:
        return ""
    rows = [("Courier", tracking.get("carrier", "")), ("Tracking number", tracking.get("trackingNumber", ""))]
    inner = "".join(
        f'<div style="font:400 14px/1.7 {SANS};color:{MUTED}">{k}: <span style="color:{INK};font-weight:600">{escape(str(v))}</span></div>'
        for k, v in rows
    )
    return _box("Tracking details", inner)


def note_box(title: str, text: str) -> str:
    return _box(title, f'<div style="font:400 14px/1.6 {SANS};color:{INK}">{escape(text)}</div>')


def render(order, *, preheader: str, heading: str, intro: str, steps: int | None = None, extra: str = "",
           show_totals: bool = False, show_address: bool = False, button: tuple[str, str] | None = None) -> str:
    body = (
        f'<div style="font:400 12px {SANS};color:{MUTED};letter-spacing:.14em">ORDER {escape(order.pk)}</div>'
        f'<h1 style="margin:10px 0 0;font:400 30px/1.2 {SERIF};color:{INK}">{escape(heading)}</h1>'
        f'<p style="margin:14px 0 0;font:400 15px/1.65 {SANS};color:{MUTED}">{escape(intro)}</p>'
        + (_steps(steps) if steps is not None else "")
        + extra
        + (_button(*button) if button else "")
        + f'<div style="font:600 11px {SANS};color:{ROSE_DEEP};letter-spacing:.14em;margin:32px 0 4px">YOUR ORDER</div>'
        + _items(order)
        + (_totals(order) if show_totals else "")
        + (_address(order) if show_address else "")
    )
    return page(heading=heading, preheader=preheader, body=body, footer_question="Questions about your order?")


def simple(*, preheader: str, heading: str, paragraphs: list[str], button: tuple[str, str] | None = None) -> str:
    """A branded email that isn't about an order, such as the welcome email."""
    body = f'<h1 style="margin:0;font:400 30px/1.2 {SERIF};color:{INK}">{escape(heading)}</h1>' + "".join(
        f'<p style="margin:14px 0 0;font:400 15px/1.65 {SANS};color:{MUTED}">{escape(p)}</p>' for p in paragraphs
    ) + (_button(*button) if button else "")
    return page(heading=heading, preheader=preheader, body=body, footer_question="Questions?")


def _contact_line(question: str, site: str) -> str:
    if not question:
        return ""
    return f'{escape(question)} <a href="{escape(site)}/contact" style="color:{ROSE_DEEP}">Contact us</a><br>'


def page(*, heading: str, preheader: str, body: str, footer_question: str, footer_extra: str = "") -> str:
    site = settings.SITE_URL
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{escape(heading)}</title></head>
<body style="margin:0;padding:0;background:{CREAM}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{CREAM}"><tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">
<tr><td align="center" style="padding:8px 0 24px">
{_logo()}
</td></tr>
<tr><td style="background:#ffffff;border-radius:16px;padding:36px 32px;border:1px solid {LINE}">{body}</td></tr>
<tr><td align="center" style="padding:24px 16px;font:400 12px/1.7 {SANS};color:{MUTED}">
{_contact_line(footer_question, site)}
<a href="{escape(site)}" style="color:{MUTED};text-decoration:none">Zebella Designs</a>{footer_extra}
</td></tr>
</table></td></tr></table></body></html>"""


def _product_card(p: dict) -> str:
    image = (
        f'<img src="{escape(p["image"])}" width="250" alt="{escape(p["name"])}" '
        f'style="display:block;width:100%;max-width:250px;height:auto;border-radius:10px;background:{CREAM}">'
        if p["image"] else f'<div style="width:100%;padding-top:125%;border-radius:10px;background:{CREAM}"></div>'
    )
    price = f'<span style="color:{ROSE_DEEP};font-weight:600">{rupees(p["price"])}</span>'
    if p.get("was"):
        price += f' <span style="color:{MUTED};text-decoration:line-through;font-size:12px">{rupees(p["was"])}</span>'
    return (
        f'<td width="50%" valign="top" style="padding:8px">'
        f'<a href="{escape(p["url"])}" style="text-decoration:none">{image}'
        f'<div style="font:400 15px/1.3 {SERIF};color:{INK};margin-top:10px">{escape(p["name"])}</div>'
        f'<div style="font:400 14px {SANS};margin-top:4px">{price}</div></a></td>'
    )


def new_arrivals(*, products: list[dict], shop_url: str, unsubscribe_url: str) -> str:
    """The weekly email: a two-column grid of this week's new products."""
    rows = []
    for i in range(0, len(products), 2):
        pair = products[i:i + 2]
        cells = "".join(_product_card(p) for p in pair) + ("" if len(pair) == 2 else '<td width="50%"></td>')
        rows.append(f"<tr>{cells}</tr>")
    body = (
        f'<div style="font:600 11px {SANS};color:{ROSE_DEEP};letter-spacing:.14em">JUST ARRIVED</div>'
        f'<h1 style="margin:10px 0 0;font:400 30px/1.2 {SERIF};color:{INK}">New this week at Zebella</h1>'
        f'<p style="margin:14px 0 18px;font:400 15px/1.65 {SANS};color:{MUTED}">Fresh pieces just landed in the shop. Here&rsquo;s a first look.</p>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 -8px">{"".join(rows)}</table>'
        + _button("See all new arrivals", shop_url)
    )
    unsubscribe = (
        f'<br><span style="font-size:11px">You get this because you subscribed to Zebella Designs news. '
        f'<a href="{escape(unsubscribe_url)}" style="color:{MUTED}">Unsubscribe</a></span>'
    )
    return page(heading="New this week at Zebella", preheader="Fresh pieces just landed at Zebella Designs.",
                body=body, footer_question="Questions?", footer_extra=unsubscribe)


def contact_message(*, name: str, email: str, topic: str, message: str) -> str:
    """Sent to the shop when someone uses the website's contact form."""
    row = lambda label, value: (
        f'<div style="font:400 14px/1.8 {SANS};color:{MUTED}">{label}: <span style="color:{INK};font-weight:600">{value}</span></div>'
    )
    who = (
        row("Name", escape(name))
        + row("Email", f'<a href="mailto:{escape(email)}" style="color:{ROSE_DEEP}">{escape(email)}</a>')
        + row("Topic", escape(topic or "General"))
    )
    text = escape(message).replace("\r\n", "\n").replace("\n", "<br>")
    body = (
        f'<div style="font:600 11px {SANS};color:{ROSE_DEEP};letter-spacing:.14em">CONTACT FORM</div>'
        f'<h1 style="margin:10px 0 0;font:400 30px/1.2 {SERIF};color:{INK}">New message from your website</h1>'
        f'<p style="margin:14px 0 0;font:400 15px/1.65 {SANS};color:{MUTED}">Reply to this email to answer {escape(name)} directly.</p>'
        + _box("From", who)
        + _box("Message", f'<div style="font:400 15px/1.7 {SANS};color:{INK}">{text}</div>')
        + _button(f"Reply to {name}", f"mailto:{email}")
    )
    return page(heading="New message from your website", preheader=f"{name}: {message[:90]}", body=body,
                footer_question="", footer_extra="<br>Sent from the contact form on your website.")
