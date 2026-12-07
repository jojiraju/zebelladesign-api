import uuid

from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class Publishable(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft"
        PUBLISHED = "published"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Banner(Publishable):
    heading = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    cta_label = models.CharField(max_length=100, blank=True)
    href = models.CharField(max_length=500, blank=True)
    desktop_image = models.CharField(max_length=500, blank=True)
    mobile_image = models.CharField(max_length=500, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ["order", "-created_at"]


class Advertisement(Publishable):
    """Homepage advertisement carousel slide: a ready-made picture (offer text is part of the image) and where it links."""

    title = models.CharField(max_length=300)  # describes the picture for screen readers; not shown on the page
    desktop_image = models.CharField(max_length=500, blank=True)
    mobile_image = models.CharField(max_length=500, blank=True)
    href = models.CharField(max_length=500, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ["order", "-created_at"]


class Testimonial(Publishable):
    name = models.CharField(max_length=200)
    location = models.CharField(max_length=200, blank=True)
    quote = models.TextField()
    verified = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class ContentDocument(models.Model):
    key = models.CharField(primary_key=True, max_length=40)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class NewsletterSubscriber(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField()
    source = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    # When this subscriber last got the weekly new-arrivals email.
    last_digest_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_subscriber_email")]


class ContactMessage(models.Model):
    """Sent from the website's contact page; staff read them in the admin API."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    email = models.EmailField()
    topic = models.CharField(max_length=100, blank=True)
    message = models.TextField()
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
