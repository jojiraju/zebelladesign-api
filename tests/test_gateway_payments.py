import hashlib
import hmac
from unittest import mock

import pytest
import razorpay

from orders import gateway
from orders.gateway import FakeGateway, GatewayError, GatewayRejected, PaymentInfo, RazorpayGateway


@pytest.fixture
def keys(settings):
    settings.RAZORPAY_KEY_ID = "rzp_test_abc"
    settings.RAZORPAY_KEY_SECRET = "shh-secret"
    settings.RAZORPAY_WEBHOOK_SECRET = "hook-secret"
    return settings


def sign(secret, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def test_payment_signature(keys):
    good = sign("shh-secret", b"order_1|pay_1")
    g = RazorpayGateway()
    assert g.verify_payment_signature("order_1", "pay_1", good) is True
    assert g.verify_payment_signature("order_1", "pay_2", good) is False
    assert g.verify_payment_signature("order_1", "pay_1", "") is False


def test_webhook_signature(keys):
    body = b'{"event":"payment.captured"}'
    assert gateway.verify_webhook_signature(body, sign("hook-secret", body)) is True
    assert gateway.verify_webhook_signature(body + b" ", sign("hook-secret", body)) is False
    assert gateway.verify_webhook_signature(body, "") is False
    keys.RAZORPAY_WEBHOOK_SECRET = ""
    assert gateway.verify_webhook_signature(body, sign("", body)) is False


def test_payment_mode_and_public_key(keys):
    assert gateway.payment_mode() == "test" and gateway.public_key() == "rzp_test_abc"
    keys.RAZORPAY_KEY_ID = "rzp_live_xyz"
    assert gateway.payment_mode() == "live"


def fake_client():
    client = mock.MagicMock()
    return client


def test_create_order_and_error_mapping(keys):
    client = fake_client()
    with mock.patch.object(RazorpayGateway, "_client", return_value=client):
        client.order.create.return_value = {"id": "order_9"}
        assert RazorpayGateway().create_order(209900, "ZB-AAAA1111", {"orderId": "ZB-AAAA1111"}) == "order_9"
        args = client.order.create.call_args
        assert args.args[0] == {"amount": 209900, "currency": "INR", "receipt": "ZB-AAAA1111", "notes": {"orderId": "ZB-AAAA1111"}}
        client.order.create.side_effect = razorpay.errors.BadRequestError("nope")
        with pytest.raises(GatewayRejected):
            RazorpayGateway().create_order(1, "r", {})
        client.order.create.side_effect = razorpay.errors.ServerError("down")
        with pytest.raises(GatewayError):
            RazorpayGateway().create_order(1, "r", {})


def test_fetch_and_capture_payment(keys):
    client = fake_client()
    client.payment.fetch.return_value = {"id": "pay_1", "order_id": "order_9", "amount": 500, "status": "authorized"}
    client.payment.capture.return_value = {"id": "pay_1", "order_id": "order_9", "amount": 500, "status": "captured"}
    with mock.patch.object(RazorpayGateway, "_client", return_value=client):
        assert RazorpayGateway().fetch_payment("pay_1") == PaymentInfo("pay_1", "order_9", 500, "authorized")
        assert RazorpayGateway().capture("pay_1", 500).status == "captured"
        assert client.payment.capture.call_args.args[:2] == ("pay_1", 500)


def test_fake_gateway_round_trip():
    g = FakeGateway()
    order_id = g.create_order(1000, "ZB-1", {})
    assert order_id.startswith("order_fake_")
    FakeGateway.payments["pay_x"] = PaymentInfo("pay_x", order_id, 1000, "captured")
    assert g.fetch_payment("pay_x").order_id == order_id
    assert g.verify_payment_signature(order_id, "pay_x", FakeGateway.signature(order_id, "pay_x")) is True
    assert g.verify_payment_signature(order_id, "pay_x", "wrong") is False
    assert g.capture("pay_x", 1000).status == "captured"
