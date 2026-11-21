"""The website's Order shape (zebelladesign-web src/lib/types.ts). Staff notes are never included."""
from orders.models import Order
from orders.serializers import OrderSerializer

ORDER_KEYS = [
    "id", "userId", "email", "phone", "shippingAddress", "billingAddress", "items", "subtotal", "discount", "couponCode",
    "shipping", "taxIncluded", "total", "currency", "shippingMethodId", "paymentProvider", "paymentMode", "paymentStatus",
    "fulfillmentStatus", "providerOrderId", "providerPaymentId", "paidAt", "tracking", "refund", "isDemo", "createdAt", "updatedAt",
]


def public_order(o: Order) -> dict:
    data = OrderSerializer(o).data
    list_prices = {(i.product_ref, i.variant_key): i.list_price for i in o.items.all()}
    out = {key: data.get(key) for key in ORDER_KEYS}
    out["items"] = [{**i, "listPrice": list_prices.get((i["productId"], i["variantId"])) or i["unitPrice"]} for i in data["items"]]
    out["billingAddress"] = o.billing_address or o.shipping_address
    out["shippingMethodId"] = o.shipping_method_id
    out["currency"] = "INR"
    out["paymentProvider"] = "razorpay"
    return out


def tracking_summary(o: Order) -> dict:
    return {
        "orderId": o.pk,
        "status": o.fulfillment_status,
        "placedAt": round(o.created_at.timestamp() * 1000),
        "items": [{"name": i.name, "size": i.size, "color": i.color, "quantity": i.quantity} for i in o.items.all()],
        "tracking": o.tracking or None,
    }
