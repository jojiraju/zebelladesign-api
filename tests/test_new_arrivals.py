from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest
from django.test import Client

from catalog.models import Product
from content import new_arrivals
from content.models import NewsletterSubscriber
from tests.conftest_catalog import category

IST = ZoneInfo("Asia/Kolkata")
FRIDAY_11 = datetime(2026, 12, 11, 11, 0, tzinfo=IST)  # a Friday
pytestmark = pytest.mark.django_db


def product(name="Rose Gown", *, published_at=None, status="published", price=250000, sale_price=None):
    p = Product.objects.create(
        name=name, slug=name.lower().replace(" ", "-"), sku="S", category=category(), price=price, sale_price=sale_price,
        status=status, images=[{"path": f"products/{name.lower().replace(' ', '-')}.webp", "alt": ""}],
    )
    if published_at is not None:
        Product.objects.filter(pk=p.pk).update(published_at=published_at)
        p.refresh_from_db()
    return p


def subscribers(n, joined=None):
    joined = joined or FRIDAY_11 - timedelta(days=30)
    return [NewsletterSubscriber.objects.create(email=f"s{i}@x.com", created_at=joined) for i in range(n)]


def _html(mail):
    return next(c for c, kind in mail.alternatives if kind == "text/html")


# --- publish date ---

def test_publishing_records_when():
    p = product(status="draft")
    assert p.published_at is None
    p.status = "published"
    p.save()
    assert p.published_at is not None
    first = p.published_at
    p.name = "Renamed"
    p.save()
    p.refresh_from_db()
    assert p.published_at == first


def test_created_published_has_date():
    assert product().published_at is not None


# --- which week ---

@pytest.mark.parametrize(("now", "start"), [
    (FRIDAY_11, FRIDAY_11),
    (FRIDAY_11 + timedelta(days=2), FRIDAY_11),
    (FRIDAY_11 - timedelta(minutes=1), FRIDAY_11 - timedelta(days=7)),
])
def test_round_starts_friday_11am(now, start):
    assert new_arrivals.round_start(now) == start


# --- sending ---

def test_sends_week_products_to_subscribers(mailoutbox, settings):
    product("Rose Gown", published_at=FRIDAY_11 - timedelta(days=2), sale_price=199900)
    product("Old Frock", published_at=FRIDAY_11 - timedelta(days=9))
    product("Draft Dress", status="draft")
    subscribers(2)
    assert new_arrivals.send_round(now=FRIDAY_11) == 2
    assert sorted(m.to[0] for m in mailoutbox) == ["s0@x.com", "s1@x.com"]
    html = _html(mailoutbox[0])
    assert "Rose Gown" in html and "Old Frock" not in html and "Draft Dress" not in html
    assert f"{settings.MEDIA_URL}products/rose-gown.webp" in html
    assert f"{settings.SITE_URL}/products/rose-gown" in html
    assert "₹1,999" in html and "/shop?sort=newest" in html
    assert "Rose Gown" in mailoutbox[0].body


def test_every_mail_has_working_unsubscribe(mailoutbox):
    product(published_at=FRIDAY_11 - timedelta(days=1))
    subscribers(1)
    new_arrivals.send_round(now=FRIDAY_11)
    mail = mailoutbox[0]
    link = mail.extra_headers["List-Unsubscribe"].strip("<>")
    assert link in _html(mail) and link in mail.body
    assert mail.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    url = urlparse(link)
    r = Client().get(url.path, parse_qs(url.query))
    assert r.status_code == 200 and b"unsubscribed" in r.content.lower()
    assert not NewsletterSubscriber.objects.exists()


def test_one_click_unsubscribe_by_post(mailoutbox):
    product(published_at=FRIDAY_11 - timedelta(days=1))
    subscribers(1)
    new_arrivals.send_round(now=FRIDAY_11)
    url = urlparse(mailoutbox[0].extra_headers["List-Unsubscribe"].strip("<>"))
    assert Client().post(f"{url.path}?{url.query}").status_code == 200
    assert not NewsletterSubscriber.objects.exists()


def test_bad_unsubscribe_token_is_rejected():
    subscribers(1)
    assert Client().get("/api/store/newsletter/unsubscribe", {"token": "nope"}).status_code == 400
    assert NewsletterSubscriber.objects.count() == 1


def test_nothing_new_sends_nothing(mailoutbox):
    product(published_at=FRIDAY_11 - timedelta(days=8))
    subscribers(2)
    assert new_arrivals.send_round(now=FRIDAY_11) == 0
    assert mailoutbox == []


def test_at_most_eight_products_newest_first(mailoutbox):
    for i in range(10):
        product(f"Dress {i}", published_at=FRIDAY_11 - timedelta(hours=10 - i))
    subscribers(1)
    new_arrivals.send_round(now=FRIDAY_11)
    html = _html(mailoutbox[0])
    assert "Dress 9" in html and "Dress 2" in html and "Dress 1<" not in html and "Dress 0<" not in html
    assert html.index("Dress 9") < html.index("Dress 2")


def test_daily_limit_spreads_over_days(mailoutbox, settings):
    settings.NEWSLETTER_DAILY_LIMIT = 2
    product(published_at=FRIDAY_11 - timedelta(days=1))
    subscribers(3)
    assert new_arrivals.send_round(now=FRIDAY_11) == 2
    assert new_arrivals.send_round(now=FRIDAY_11 + timedelta(days=1)) == 1
    assert new_arrivals.send_round(now=FRIDAY_11 + timedelta(days=2)) == 0
    assert len(mailoutbox) == 3 and len({m.to[0] for m in mailoutbox}) == 3


def test_next_week_sends_again(mailoutbox):
    product("Week One", published_at=FRIDAY_11 - timedelta(days=1))
    product("Week Two", published_at=FRIDAY_11 + timedelta(days=3))
    subscribers(1)
    new_arrivals.send_round(now=FRIDAY_11)
    assert new_arrivals.send_round(now=FRIDAY_11 + timedelta(days=7)) == 1
    assert "Week Two" in _html(mailoutbox[1]) and "Week One" not in _html(mailoutbox[1])


def test_subscriber_who_joined_after_round_waits(mailoutbox):
    product(published_at=FRIDAY_11 - timedelta(days=1))
    subscribers(1, joined=FRIDAY_11 + timedelta(hours=1))
    assert new_arrivals.send_round(now=FRIDAY_11 + timedelta(days=1)) == 0


def test_failed_mail_is_retried_next_run(mailoutbox, settings):
    product(published_at=FRIDAY_11 - timedelta(days=1))
    subscribers(1)
    settings.EMAIL_BACKEND = "tests.test_order_emails.BrokenBackend"
    assert new_arrivals.send_round(now=FRIDAY_11) == 0
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    assert new_arrivals.send_round(now=FRIDAY_11 + timedelta(hours=1)) == 1


def test_command_runs(mailoutbox):
    from django.core.management import call_command

    call_command("send_new_arrivals")
