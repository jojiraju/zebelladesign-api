import pytest
from django.core.cache import cache
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from content.dedupe import dedupe_subscribers
from content.models import ContactMessage, NewsletterSubscriber
from tests.conftest_store import customer_client

MESSAGE = {"name": "Asha", "email": "Asha@X.com", "topic": "Sizing", "message": "Do you ship to Dubai?", "company": ""}


def post(path, body):
    return APIClient().post(f"/api/store/{path}", body, format="json")


def test_contact_stores_message(settings, mailoutbox):
    settings.STORE_CONTACT_EMAIL = "hello@zebella.test"
    r = post("contact", MESSAGE)
    assert r.status_code == 200 and r.json() == {"ok": True}
    m = ContactMessage.objects.get()
    assert (m.name, m.email, m.topic, m.message) == ("Asha", "asha@x.com", "Sizing", "Do you ship to Dubai?")
    assert mailoutbox[0].to == ["hello@zebella.test"] and "Do you ship to Dubai?" in mailoutbox[0].body
    assert mailoutbox[0].reply_to == ["asha@x.com"]


def test_contact_email_is_branded_and_shows_sender(settings, mailoutbox):
    settings.STORE_CONTACT_EMAIL = "hello@zebella.test"
    post("contact", {**MESSAGE, "message": "Line one <b>" + chr(10) + "Line two"})
    mail = mailoutbox[0]
    html = next(c for c, kind in mail.alternatives if kind == "text/html")
    assert "New message from your website" in html and "/brand/logo-mark.png" in html
    assert 'href="mailto:asha@x.com"' in html and "Sizing" in html
    assert "Line one &lt;b&gt;<br>Line two" in html
    assert "Email: asha@x.com" in mail.body  # no <angle brackets>: Gmail hides them


def test_contact_without_store_email_sends_nothing(mailoutbox):
    post("contact", MESSAGE)
    assert ContactMessage.objects.count() == 1 and mailoutbox == []


def test_contact_honeypot_stores_nothing():
    r = post("contact", {**MESSAGE, "company": "Spam Inc"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert ContactMessage.objects.count() == 0


def test_contact_validation():
    for over in [{"name": "A"}, {"email": "nope"}, {"message": "short"}, {"message": "x" * 5001}, {"topic": "x" * 101}]:
        cache.clear()  # The contact form allows 5 messages an hour per visitor.
        r = post("contact", {**MESSAGE, **over})
        assert r.status_code == 400 and r.json()["error"], over
    assert post("contact", ["x"]).status_code == 400


def test_staff_can_list_messages_customers_cannot(api_as):
    post("contact", MESSAGE)
    r = api_as("editor").get("/api/admin/messages")
    assert r.status_code == 200 and r.json()["results"][0]["topic"] == "Sizing"
    assert api_as("fulfillment").get("/api/admin/messages").status_code == 403
    client, _ = customer_client()
    assert client.get("/api/admin/messages").status_code == 401


def test_newsletter_subscribe_and_repeat():
    r = post("newsletter", {"email": "Fan@X.com", "consent": True, "company": ""})
    assert r.status_code == 200 and r.json() == {"status": "subscribed"}
    s = NewsletterSubscriber.objects.get()
    assert (s.email, s.source) == ("fan@x.com", "website")
    assert post("newsletter", {"email": "fan@x.com", "consent": True}).json() == {"status": "already_subscribed"}


def test_newsletter_case_insensitive_duplicate():
    post("newsletter", {"email": "fan@x.com", "consent": True})
    assert post("newsletter", {"email": " FAN@x.com ", "consent": True}).json() == {"status": "already_subscribed"}
    assert NewsletterSubscriber.objects.count() == 1


def test_newsletter_requires_consent_and_email():
    r = post("newsletter", {"email": "fan@x.com", "consent": False})
    assert r.status_code == 400 and r.json()["error"] == "Please tick the consent box to subscribe."
    assert post("newsletter", {"email": "nope", "consent": True}).status_code == 400
    assert NewsletterSubscriber.objects.count() == 0


def test_newsletter_honeypot():
    assert post("newsletter", {"email": "bot@x.com", "consent": True, "company": "x"}).json() == {"status": "subscribed"}
    assert NewsletterSubscriber.objects.count() == 0


def test_newsletter_unique_in_database():
    NewsletterSubscriber.objects.create(email="a@x.com")
    with pytest.raises(IntegrityError), transaction.atomic():
        NewsletterSubscriber.objects.create(email="A@X.com")


def test_dedupe_lowercases_and_keeps_oldest():
    NewsletterSubscriber.objects.create(email="Mixed@X.com")
    dedupe_subscribers(NewsletterSubscriber)
    assert list(NewsletterSubscriber.objects.values_list("email", flat=True)) == ["mixed@x.com"]
