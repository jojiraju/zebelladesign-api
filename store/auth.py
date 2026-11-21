"""Storefront sessions: one opaque bearer token per sign-in, kept as a SHA-256 hash."""
import hashlib
import secrets
from datetime import timedelta

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from store.models import CustomerSession

SESSION_DAYS = 30
TOUCH_EVERY = timedelta(minutes=1)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_session(user) -> str:
    token = secrets.token_urlsafe(32)
    now = timezone.now()
    CustomerSession.objects.create(user=user, token_hash=_hash(token), created_at=now, expires_at=now + timedelta(days=SESSION_DAYS), last_used_at=now)
    return token


def end_sessions(user) -> None:
    CustomerSession.objects.filter(user=user).delete()


def end_session(token: str) -> None:
    CustomerSession.objects.filter(token_hash=_hash(token)).delete()


def bearer_token(request) -> str | None:
    header = request.META.get("HTTP_AUTHORIZATION", "")
    kind, _, token = header.partition(" ")
    return token.strip() if kind.lower() == "bearer" and token.strip() else None


class StoreTokenAuthentication(BaseAuthentication):
    """Accepts storefront tokens only, and only for active users without a staff role."""

    def authenticate(self, request):
        token = bearer_token(request)
        if token is None:
            return None
        now = timezone.now()
        session = CustomerSession.objects.select_related("user").filter(token_hash=_hash(token), expires_at__gt=now).first()
        user = session.user if session else None
        if user is None or not user.is_active or user.role is not None:
            raise AuthenticationFailed("Please sign in again.")
        if now - session.last_used_at > TOUCH_EVERY:
            CustomerSession.objects.filter(pk=session.pk).update(last_used_at=now)
        return user, session

    def authenticate_header(self, request):
        return "Bearer"


class OptionalStoreTokenAuthentication(StoreTokenAuthentication):
    """For public endpoints that use the customer when signed in: a bad token just means anonymous."""

    def authenticate(self, request):
        try:
            return super().authenticate(request)
        except AuthenticationFailed:
            return None
