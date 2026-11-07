import uuid

from django.db import models
from django.utils import timezone


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.CharField(max_length=64)
    actor_email = models.EmailField(null=True, blank=True)
    action = models.CharField(max_length=120)
    target = models.CharField(max_length=255)
    detail = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
