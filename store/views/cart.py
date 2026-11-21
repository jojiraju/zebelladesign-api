from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from store.pricing import parse_items, quote_for
from store.views.base import OptionalCustomerView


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
