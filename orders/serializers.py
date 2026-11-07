from rest_framework import serializers

from core.serializers import CamelModelSerializer, EpochMsField
from orders.models import Order, OrderItem, OrderNote
from uploads.refs import MediaRefField


class OrderItemSerializer(CamelModelSerializer):
    product_id = serializers.CharField(source="product_ref")
    variant_id = serializers.CharField(source="variant_key")
    image = MediaRefField()

    class Meta:
        model = OrderItem
        fields = ["product_id", "variant_id", "name", "sku", "image", "size", "color", "quantity", "unit_price", "line_total"]


class OrderNoteSerializer(serializers.ModelSerializer):
    at = EpochMsField()

    class Meta:
        model = OrderNote
        fields = ["text", "by", "at"]


class OrderSerializer(CamelModelSerializer):
    user_id = serializers.CharField(read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)
    notes = OrderNoteSerializer(many=True, read_only=True)
    refund = serializers.SerializerMethodField()
    paid_at = EpochMsField(read_only=True)
    created_at = EpochMsField(read_only=True)
    updated_at = EpochMsField(read_only=True)

    class Meta:
        model = Order
        fields = [
            "id", "user_id", "email", "phone", "shipping_address", "items", "subtotal", "discount", "coupon_code",
            "shipping", "tax_included", "total", "payment_mode", "payment_status", "fulfillment_status",
            "provider_order_id", "provider_payment_id", "paid_at", "tracking", "refund", "notes", "is_demo",
            "cancel_reason", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_refund(self, order):
        """All refunds on an order as the single object the panel shows: summed amount, latest status."""
        refunds = list(order.refunds.all())
        if not refunds:
            return None
        latest = refunds[-1]
        return {
            "id": latest.provider_refund_id,
            "amount": sum(r.amount for r in refunds if r.status != "failed"),
            "status": latest.status,
            "at": round(latest.at.timestamp() * 1000),
            "reason": latest.reason,
        }
