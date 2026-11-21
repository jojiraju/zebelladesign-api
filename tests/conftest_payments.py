import hashlib
import hmac
import json

from rest_framework.test import APIClient

from orders.gateway import FakeGateway, PaymentInfo
from tests.conftest_checkout import checkout_body

WEBHOOK_SECRET = "hook-secret"


def start(client, p, q=1, **over):
    r = client.post("/api/store/checkout", checkout_body(p, q, **over), format="json")
    assert r.status_code == 200, r.json()
    return r.json()


def razorpay_paid(session, payment_id="pay_1", status="captured", amount=None) -> dict:
    """Records a payment in the fake gateway and returns the browser's success callback body."""
    FakeGateway.payments[payment_id] = PaymentInfo(payment_id, session["providerOrderId"], session["amount"] if amount is None else amount, status)
    return {
        "orderId": session["orderId"],
        "razorpay_payment_id": payment_id,
        "razorpay_order_id": session["providerOrderId"],
        "razorpay_signature": FakeGateway.signature(session["providerOrderId"], payment_id),
    }


def verify(client, body):
    return client.post("/api/store/checkout/verify", body, format="json")


def webhook(event: str, payment: PaymentInfo, secret=WEBHOOK_SECRET, signature=None):
    body = json.dumps(
        {
            "event": event,
            "payload": {
                "payment": {"entity": {"id": payment.id, "order_id": payment.order_id, "amount": payment.amount, "status": payment.status}},
                "order": {"entity": {"id": payment.order_id, "amount": payment.amount}},
            },
        }
    ).encode()
    sig = signature if signature is not None else hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return APIClient().post(
        "/api/store/payments/razorpay-webhook", data=body, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=sig
    )
