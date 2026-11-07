from django.db import transaction
from rest_framework import permissions, viewsets

from audit.service import record


class AuditedModelViewSet(viewsets.ModelViewSet):
    """CRUD where every write is audited as `<audit_name>.<create|update|delete>` in one transaction."""

    audit_name = ""
    read_permission = None
    write_permission = None

    def get_permissions(self):
        cls = self.read_permission if self.request.method in permissions.SAFE_METHODS else self.write_permission
        return [cls()]

    def perform_create(self, serializer):
        with transaction.atomic():
            instance = serializer.save()
            record(self.request.user, f"{self.audit_name}.create", str(instance.pk))

    def perform_update(self, serializer):
        with transaction.atomic():
            instance = serializer.save()
            record(self.request.user, f"{self.audit_name}.update", str(instance.pk))

    def perform_destroy(self, instance):
        with transaction.atomic():
            pk = str(instance.pk)
            instance.delete()
            record(self.request.user, f"{self.audit_name}.delete", pk)
