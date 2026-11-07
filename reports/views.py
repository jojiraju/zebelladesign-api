from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasPerm
from core.pagination import capped
from core.params import ms_param
from core.serializers import CamelModelSerializer, EpochMsField
from reports.models import ProductEvent
from reports.services import daily_stats


class DailyStatsView(APIView):
    permission_classes = [HasPerm("analytics:read")]

    def get(self, request):
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError as exc:
            raise ValidationError("days must be a whole number.") from exc
        return Response(daily_stats(min(max(days, 1), 1100)))


class EventSerializer(CamelModelSerializer):
    id = serializers.CharField(read_only=True)
    created_at = EpochMsField(read_only=True)

    class Meta:
        model = ProductEvent
        fields = ["id", "product_id", "name", "type", "created_at"]


class EventList(generics.ListAPIView):
    permission_classes = [HasPerm("analytics:read")]
    serializer_class = EventSerializer
    pagination_class = capped(50000)

    def get_queryset(self):
        rows, params = ProductEvent.objects.all(), self.request.query_params
        if start := params.get("from"):
            rows = rows.filter(created_at__gte=ms_param(start))
        if end := params.get("to"):
            rows = rows.filter(created_at__lte=ms_param(end))
        return rows
