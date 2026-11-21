from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from store.models import Cart
from store.pricing import parse_items, quote_for
from store.views.base import CustomerView, OptionalCustomerView


def body_of(request) -> dict:
    if not isinstance(request.data, dict):
        raise ValidationError("Send the request as a JSON object.")
    return request.data


class QuoteView(OptionalCustomerView):
    def post(self, request):
        data = body_of(request)
        items = parse_items(data.get("items", []))
        quote, _, _ = quote_for(request.user, items, data.get("couponCode"), data.get("shippingMethodId"))
        return Response({"quote": quote, "configured": True})


class CartView(CustomerView):
    def get(self, request):
        cart = Cart.objects.filter(user=request.user).first()
        return Response({"items": cart.items if cart else [], "couponCode": cart.coupon_code if cart else ""})

    def put(self, request):
        data = body_of(request)
        items = parse_items(data.get("items", []))
        code = data.get("couponCode") or ""
        if not isinstance(code, str) or len(code.strip()) > 60:
            raise ValidationError({"couponCode": ["That coupon code is too long."]})
        Cart.objects.update_or_create(user=request.user, defaults={"items": items, "coupon_code": code.strip().upper()})
        return Response({"ok": True})
