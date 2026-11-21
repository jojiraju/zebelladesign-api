import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class CustomerSession(models.Model):
    """A storefront sign-in. Only a hash of the token is kept, so a database leak doesn't hand out sessions."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="store_sessions")
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    last_used_at = models.DateTimeField(default=timezone.now)


class CustomerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE, related_name="store_profile")
    display_name = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    addresses = models.JSONField(default=list, blank=True)
    wishlist = models.JSONField(default=list, blank=True)


class Cart(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE, related_name="store_cart")
    items = models.JSONField(default=list, blank=True)
    coupon_code = models.CharField(max_length=60, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
