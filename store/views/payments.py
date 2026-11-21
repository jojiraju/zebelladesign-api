from rest_framework.response import Response

from store import payments
from store.views.base import CustomerView, StoreView


class VerifyView(CustomerView):
    def post(self, request):
        return Response(payments.confirm_from_browser(request.user, request.data))


class RazorpayWebhookView(StoreView):
    def post(self, request):
        # The signature covers the exact bytes Razorpay sent, so read them before any parsing.
        payments.handle_webhook(request._request.body, request.META.get("HTTP_X_RAZORPAY_SIGNATURE", ""))
        return Response({"ok": True})
