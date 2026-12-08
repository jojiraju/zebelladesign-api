import logging

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import IntegrityError
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from content.models import ContactMessage, NewsletterSubscriber
from orders import email_html as design
from store.views.base import StoreView
from store.views.cart import body_of

logger = logging.getLogger(__name__)


def _email(value) -> str:
    email = value.strip().lower() if isinstance(value, str) else ""
    try:
        validate_email(email)
    except DjangoValidationError as exc:
        raise ValidationError({"email": ["Please enter a valid email address."]}) from exc
    return email


def _text(data, name, lo, hi, message, required=True) -> str:
    value = data.get(name, "")
    value = value.strip() if isinstance(value, str) else None
    if value is None or (required and len(value) < lo) or len(value) > hi:
        raise ValidationError({name: [message]})
    return value


def _is_bot(data) -> bool:
    return bool(isinstance(data.get("company"), str) and data["company"].strip())


class ContactView(StoreView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "store_contact"

    def post(self, request):
        data = body_of(request)
        if _is_bot(data):
            return Response({"ok": True})
        msg = ContactMessage.objects.create(
            name=_text(data, "name", 2, 200, "Please enter your name."),
            email=_email(data.get("email")),
            topic=_text(data, "topic", 0, 100, "Please choose a shorter topic.", required=False),
            message=_text(data, "message", 10, 5000, "Tell us a little more (at least 10 characters)."),
        )
        if settings.STORE_CONTACT_EMAIL:
            try:
                mail = EmailMultiAlternatives(
                    subject=f"Website message: {msg.topic or 'General'} — {msg.name}",
                    body=f"From: {msg.name}\nEmail: {msg.email}\nTopic: {msg.topic or '-'}\n\n{msg.message}",
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[settings.STORE_CONTACT_EMAIL],
                    reply_to=[msg.email],
                )
                mail.attach_alternative(design.contact_message(
                    name=msg.name, email=msg.email, topic=msg.topic, message=msg.message,
                ), "text/html")
                mail.send()
            except OSError:
                logger.exception("Could not email contact message %s", msg.pk)
        return Response({"ok": True})


class NewsletterView(StoreView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "store_newsletter"

    def post(self, request):
        data = body_of(request)
        email = _email(data.get("email"))
        if data.get("consent") is not True:
            raise ValidationError("Please tick the consent box to subscribe.")
        if _is_bot(data):
            return Response({"status": "subscribed"})
        if NewsletterSubscriber.objects.filter(email__iexact=email).exists():
            return Response({"status": "already_subscribed"})
        try:
            NewsletterSubscriber.objects.create(email=email, source="website")
        except IntegrityError:  # Two sign-ups at the same moment.
            return Response({"status": "already_subscribed"})
        return Response({"status": "subscribed"})
