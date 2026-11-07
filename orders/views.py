from datetime import datetime, timezone

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import generics
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasPerm
from core.pagination import capped
from orders import services
from orders.gateway import GatewayError, GatewayNotConfigured
from orders.models import Order
from orders.serializers import OrderSerializer

FULL = Order.objects.prefetch_related("items", "notes", "refunds")


class GatewayFailed(APIException):
    status_code = 502
    default_detail = "The payment provider refused this request."


class PaymentsNotConfigured(APIException):
    status_code = 503
    default_detail = "Refunds aren't available because payment keys aren't set on the server."


def _ms(value: str) -> datetime:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValidationError("Enter the date range as epoch milliseconds.") from exc


class OrderList(generics.ListAPIView):
    permission_classes = [HasPerm("orders:read")]
    serializer_class = OrderSerializer
    pagination_class = capped(10000)

    def get_queryset(self):
        params, rows = self.request.query_params, FULL.all()
        if status := params.get("fulfillmentStatus"):
            rows = rows.filter(fulfillment_status=status)
        if user_id := params.get("userId"):
            try:
                rows = rows.filter(user_id=user_id)
            except DjangoValidationError:
                return Order.objects.none()
        if start := params.get("from"):
            rows = rows.filter(created_at__gte=_ms(start))
        if end := params.get("to"):
            rows = rows.filter(created_at__lte=_ms(end))
        return rows


class OrderDetail(APIView):
    def get_permissions(self):
        return [HasPerm("orders:read" if self.request.method == "GET" else "orders:fulfil")()]

    def _respond(self, order_id):
        return Response(OrderSerializer(FULL.get(pk=order_id)).data)

    def get(self, request, order_id):
        if not Order.objects.filter(pk=order_id).exists():
            raise NotFound("Order not found.")
        services.sync_pending_refunds(order_id)
        return self._respond(order_id)

    def patch(self, request, order_id):
        data, action = request.data, request.data.get("action")
        if action == "status":
            services.change_status(request.user, order_id, data.get("status"))
        elif action == "note":
            services.add_note(request.user, order_id, data.get("text"))
        elif action == "tracking":
            services.save_tracking(request.user, order_id, data.get("carrier"), data.get("trackingNumber"), data.get("url", ""))
        else:
            raise ValidationError("Unknown order action.")
        return self._respond(order_id)


class OrderRefund(APIView):
    permission_classes = [HasPerm("orders:refund")]

    def post(self, request, order_id):
        try:
            services.issue_refund(request.user, order_id, request.data.get("amount"), request.data.get("reason", ""))
        except GatewayNotConfigured as exc:
            raise PaymentsNotConfigured() from exc
        except GatewayError as exc:
            raise GatewayFailed(str(exc)) from exc
        return Response(OrderSerializer(FULL.get(pk=order_id)).data)
