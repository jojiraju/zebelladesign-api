import logging
import smtplib

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def send(to: str, subject: str, body: str, html: str | None = None) -> None:
    """Best effort: a mail server problem must never fail the request that triggered the email."""
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False, html_message=html)
    except (smtplib.SMTPException, OSError):
        logger.exception("Could not send email %r to %s", subject, to)
