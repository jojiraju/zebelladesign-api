import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Order(models.Model):
    id = models.CharField(primary_key=True, max_length=64)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    shipping_address = models.JSONField(default=dict)
    billing_address = models.JSONField(default=dict, blank=True)
    shipping_method_id = models.CharField(max_length=40, blank=True)
    # Storefront checkout: one key per bag, chosen by the website, so a double click can't create two orders.
    idempotency_key = models.CharField(max_length=64, blank=True, db_index=True)
    # Unpaid storefront orders hold stock until this moment.
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    subtotal = models.PositiveIntegerField(default=0)
    discount = models.PositiveIntegerField(default=0)
    coupon_code = models.CharField(max_length=60, blank=True)
    shipping = models.PositiveIntegerField(default=0)
    tax_included = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    payment_mode = models.CharField(max_length=10, default="test")
    payment_status = models.CharField(max_length=20, default="created")
    fulfillment_status = models.CharField(max_length=20, default="awaiting_payment", db_index=True)
    provider_order_id = models.CharField(max_length=100, blank=True)
    provider_payment_id = models.CharField(max_length=100, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    tracking = models.JSONField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL)
    # Snapshots, so past orders never change when a product does.
    product_ref = models.CharField(max_length=64)
    variant_key = models.CharField(max_length=120)
    name = models.CharField(max_length=300)
    sku = models.CharField(max_length=120, blank=True)
    image = models.CharField(max_length=500, blank=True)
    size = models.CharField(max_length=60, blank=True)
    color = models.CharField(max_length=60, blank=True)
    quantity = models.PositiveIntegerField()
    unit_price = models.PositiveIntegerField()
    list_price = models.PositiveIntegerField(default=0)
    line_total = models.PositiveIntegerField()

    class Meta:
        ordering = ["id"]


class OrderNote(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="notes")
    text = models.TextField()
    by = models.CharField(max_length=254)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at", "id"]


class Refund(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="refunds")
    provider_refund_id = models.CharField(max_length=100, blank=True)
    # One per refund attempt, chosen by the panel. Empty only on seeded history.
    idempotency_key = models.CharField(max_length=64, blank=True)
    amount = models.PositiveIntegerField()
    status = models.CharField(max_length=20)
    reason = models.CharField(max_length=300, blank=True)
    actor = models.CharField(max_length=254, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "idempotency_key"], condition=~models.Q(idempotency_key=""), name="unique_refund_attempt_per_order"
            )
        ]
