from rest_framework.response import Response

from store import checkout
from store.views.base import CustomerView
from store.views.cart import body_of


class CheckoutView(CustomerView):
    def post(self, request):
        return Response(checkout.start_checkout(request.user, body_of(request)))


class RetryView(CustomerView):
    def post(self, request):
        return Response(checkout.retry(request.user, body_of(request).get("orderId")))
