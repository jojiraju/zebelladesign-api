from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import User
from orders.models import Order
from store.checkout import expire_if_due
from store.serializers.orders import public_order, tracking_summary
from store.views.base import CustomerView, StoreView
from store.views.cart import body_of

MAX_ORDERS = 100
NOT_TRACKED = "We couldn't find an order with those details."


def orders_with_detail():
    return Order.objects.prefetch_related("items", "refunds")


class OrdersView(CustomerView):
    def get(self, request):
        orders = [expire_if_due(o) for o in orders_with_detail().filter(user=request.user).order_by("-created_at")[:MAX_ORDERS]]
        return Response({"orders": [public_order(o) for o in orders]})


class OrderDetailView(CustomerView):
    def get(self, request, order_id):
        order = orders_with_detail().filter(pk=order_id, user=request.user).first()
        if order is None:
            raise NotFound("Order not found.")
        return Response(public_order(expire_if_due(order)))


class TrackView(StoreView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "store_track"

    def post(self, request):
        data = body_of(request)
        order_id = data.get("orderId")
        email = data.get("email")
        if not isinstance(order_id, str) or not isinstance(email, str):
            raise NotFound(NOT_TRACKED)
        order = (
            Order.objects.prefetch_related("items")
            .filter(pk__iexact=order_id.strip(), email__iexact=User.objects.normalize_email(email))
            .first()
        )
        if order is None:
            raise NotFound(NOT_TRACKED)
        return Response(tracking_summary(order))
