"""Weekly "new arrivals" email to newsletter subscribers.

A round starts every Friday at 11:00 (local time) and covers products published in the seven days
before it. A daily job sends the round to subscribers who haven't had it yet, at most
NEWSLETTER_DAILY_LIMIT per run (the mail plan caps sends per day), so big lists finish over a few days.
"""
from datetime import datetime, time, timedelta
from urllib.parse import urlencode, urlparse

from django.conf import settings
from django.core import signing
from django.utils import timezone

from catalog.models import Product
from content.models import NewsletterSubscriber
from orders import email_html as design
from store import emails
from uploads.refs import to_url

FRIDAY = 4
ROUND_HOUR = 11
MAX_PRODUCTS = 8
SALT = "newsletter-unsubscribe"
SUBJECT = "New this week at Zebella Designs"


def round_start(now: datetime) -> datetime:
    """The most recent Friday 11:00 local time at or before `now`."""
    local = timezone.localtime(now)
    day = local.date() - timedelta(days=(local.weekday() - FRIDAY) % 7)
    start = timezone.make_aware(datetime.combine(day, time(ROUND_HOUR)))
    return start if start <= local else start - timedelta(days=7)


def products_for(start: datetime) -> list[Product]:
    return list(
        Product.objects.filter(
            status=Product.Status.PUBLISHED, published_at__gte=start - timedelta(days=7), published_at__lt=start,
        ).order_by("-published_at")[:MAX_PRODUCTS]
    )


def unsubscribe_token(subscriber: NewsletterSubscriber) -> str:
    return signing.dumps(str(subscriber.pk), salt=SALT)


def unsubscribe(token: str) -> bool:
    """Remove the subscriber the token names. False if the token is bad; a repeat click still counts as done."""
    try:
        pk = signing.loads(token, salt=SALT)
    except signing.BadSignature:
        return False
    NewsletterSubscriber.objects.filter(pk=pk).delete()
    return True


def unsubscribe_url(subscriber: NewsletterSubscriber) -> str:
    api = urlparse(settings.MEDIA_URL)
    return f"{api.scheme}://{api.netloc}/api/store/newsletter/unsubscribe?{urlencode({'token': unsubscribe_token(subscriber)})}"


def _card(p: Product) -> dict:
    image = next((img.get("path") for img in p.images or [] if img.get("path")), None)
    on_sale = p.sale_price is not None and p.sale_price < p.price
    return {
        "name": p.name,
        "url": f"{settings.SITE_URL}/products/{p.slug}",
        "image": to_url(image) if image else "",
        "price": p.sale_price if on_sale else p.price,
        "was": p.price if on_sale else None,
    }


def _text(cards: list[dict], shop_url: str, unsubscribe: str) -> str:
    lines = ["New this week at Zebella Designs", "", "Fresh pieces just landed in the shop:", ""]
    lines += [f"- {c['name']} ({design.rupees(c['price'])}): {c['url']}" for c in cards]
    lines += ["", f"See all new arrivals: {shop_url}", "", f"Unsubscribe: {unsubscribe}"]
    return "\n".join(lines)


def send_round(now: datetime | None = None, limit: int | None = None) -> int:
    """Send this week's email to subscribers who haven't had it. Returns how many were sent."""
    now = now or timezone.now()
    start = round_start(now)
    products = products_for(start)
    if not products:
        return 0
    cards = [_card(p) for p in products]
    shop_url = f"{settings.SITE_URL}/shop?sort=newest"
    limit = settings.NEWSLETTER_DAILY_LIMIT if limit is None else limit
    pending = (
        NewsletterSubscriber.objects.filter(created_at__lt=start)
        .exclude(last_digest_at__gte=start)
        .order_by("created_at", "pk")[:limit]
    )
    sent = 0
    for sub in pending:
        link = unsubscribe_url(sub)
        ok = emails.send(
            sub.email, SUBJECT, _text(cards, shop_url, link),
            html=design.new_arrivals(products=cards, shop_url=shop_url, unsubscribe_url=link),
            headers={"List-Unsubscribe": f"<{link}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"},
        )
        if not ok:
            break  # mail server trouble: stop, the rest go next run
        NewsletterSubscriber.objects.filter(pk=sub.pk).update(last_digest_at=now)
        sent += 1
    return sent
