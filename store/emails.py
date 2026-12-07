import logging
import smtplib

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)


def send(to: str, subject: str, body: str, html: str | None = None, headers: dict | None = None) -> bool:
    """Best effort: a mail server problem must never fail the request that triggered the email. Returns True if sent."""
    try:
        mail = EmailMultiAlternatives(subject, body, settings.DEFAULT_FROM_EMAIL, [to], headers=headers or None)
        if html:
            mail.attach_alternative(html, "text/html")
        mail.send(fail_silently=False)
        return True
    except (smtplib.SMTPException, OSError):
        logger.exception("Could not send email %r to %s", subject, to)
        return False
