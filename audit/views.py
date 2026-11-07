from rest_framework import generics, serializers

from accounts.permissions import HasPerm
from audit.models import AuditLog
from core.pagination import capped
from core.serializers import CamelModelSerializer, EpochMsField


class AuditLogSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    created_at = EpochMsField(read_only=True)

    class Meta:
        model = AuditLog
        fields = ["id", "actor", "actor_email", "action", "target", "detail", "created_at"]


class AuditLogList(generics.ListAPIView):
    permission_classes = [HasPerm("audit:read")]
    serializer_class = AuditLogSerializer
    pagination_class = capped(200)
    queryset = AuditLog.objects.all()
