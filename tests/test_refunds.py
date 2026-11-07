import json
from unittest import mock

import pytest

from audit.models import AuditLog
from orders.gateway import GatewayError, GatewayNotConfigured, RazorpayGateway, RefundResult
from orders.models import Order, Refund
from tests.conftest_orders import make_order

URL = "/api/admin/orders"


class StubGateway:
    def __init__(self, status="processed", error=None, fetch_status="processed", fetch_error=None):
        self.status, self.error, self.fetch_status, self.fetch_error = status, error, fetch_status, fetch_error
        self.keys, self.calls, self.fetches = [], [], 0

    def refund(self, payment_id, amount, idempotency_key, notes):
        self.keys.append(idempotency_key)
        self.calls.append((payment_id, amount))
        if self.error:
            raise self.error
        return RefundResult(id=f"rfnd_{len(self.calls)}", status=self.status, amount=amount)

    def fetch_refund(self, payment_id, refund_id):
        self.fetches += 1
        if self.fetch_error:
            raise self.fetch_error
        return RefundResult(id=refund_id, status=self.fetch_status, amount=0)


@pytest.fixture
def gw(monkeypatch):
    stub = StubGateway()
    monkeypatch.setattr("orders.services.get_gateway", lambda: stub)
    return stub


@pytest.fixture
def admin(api_as):
    return api_as("admin")


def refund(client, order, amount, reason="Damaged"):
    return client.post(f"{URL}/{order.pk}/refund", {"amount": amount, "reason": reason})


@pytest.mark.parametrize("amount", ["", None, 0, -100, 10.5, "abc", True, "500"])
def test_bad_amounts_rejected_without_calling_gateway(admin, gw, amount):
    r = refund(admin, make_order(total=100000), amount)
    assert r.status_code == 400
    assert r.data["message"]
    assert gw.calls == []
    assert Refund.objects.count() == 0


def test_missing_amount_rejected(admin, gw):
    assert admin.post(f"{URL}/{make_order().pk}/refund", {}).status_code == 400
    assert gw.calls == []


def test_over_remaining_rejected(admin, gw):
    order = make_order(total=100000)
    assert refund(admin, order, 100001).status_code == 400
    assert gw.calls == []
    assert refund(admin, order, 60000).status_code == 200
    assert refund(admin, order, 40001).status_code == 400
    assert len(gw.calls) == 1


def test_full_refund_sets_refunded(admin, gw):
    r = refund(admin, make_order(total=100000), 100000)
    assert r.status_code == 200, r.data
    assert r.data["paymentStatus"] == "refunded"
    assert r.data["refund"]["amount"] == 100000
    assert r.data["refund"]["status"] == "processed"
    assert r.data["refund"]["id"] == "rfnd_1"
    assert gw.calls == [("pay_abc", 100000)]


def test_partial_refund_stays_paid_and_sums(admin, gw):
    order = make_order(total=100000)
    r = refund(admin, order, 30000)
    assert r.data["paymentStatus"] == "paid"
    assert r.data["refund"]["amount"] == 30000
    r = refund(admin, order, 70000)
    assert r.data["paymentStatus"] == "refunded"
    assert r.data["refund"]["amount"] == 100000


def test_pending_result_keeps_status(admin, gw):
    gw.status = "pending"
    order = make_order(total=100000)
    r = refund(admin, order, 100000)
    assert r.status_code == 200
    assert r.data["paymentStatus"] == "paid"
    assert r.data["refund"]["status"] == "pending"
    assert Refund.objects.get(order=order).status == "pending"


def test_refund_pending_order_can_be_refunded(admin, gw):
    order = make_order(status="cancelled", payment="refund_pending", total=100000)
    assert refund(admin, order, 100000).data["paymentStatus"] == "refunded"


def test_gateway_error_is_502_and_stores_nothing(admin, gw):
    gw.error = GatewayError("The refund amount is too high.")
    order = make_order()
    r = refund(admin, order, 1000)
    assert r.status_code == 502
    assert r.data["message"] == "The refund amount is too high."
    assert Refund.objects.count() == 0
    assert not AuditLog.objects.filter(action="order.refund").exists()


def test_not_configured_is_503(admin, gw):
    gw.error = GatewayNotConfigured()
    order = make_order()
    r = refund(admin, order, 1000)
    assert r.status_code == 503
    assert r.data["message"]
    assert Refund.objects.count() == 0
    assert Order.objects.get(pk=order.pk).payment_status == "paid"


@pytest.mark.parametrize("payment", ["pending", "failed", "refunded", "created"])
def test_only_paid_orders_can_be_refunded(admin, gw, payment):
    assert refund(admin, make_order(payment=payment), 100).status_code == 400
    assert gw.calls == []


def test_order_without_payment_id_rejected(admin, gw):
    assert refund(admin, make_order(with_payment_id=False), 100).status_code == 400
    assert gw.calls == []


def test_retry_after_timeout_reuses_key(admin, gw):
    order = make_order(total=100000)
    gw.error = GatewayError("timed out")
    refund(admin, order, 5000)
    gw.error = None
    refund(admin, order, 5000)
    assert len(gw.keys) == 2
    assert gw.keys[0] == gw.keys[1]


def test_second_identical_partial_gets_new_key(admin, gw):
    order = make_order(total=100000)
    refund(admin, order, 5000)
    refund(admin, order, 5000)
    assert gw.keys[0] != gw.keys[1]


def test_detail_syncs_pending_refund(admin, gw):
    gw.status = "pending"
    order = make_order(total=100000)
    refund(admin, order, 100000)
    r = admin.get(f"{URL}/{order.pk}")
    assert gw.fetches == 1
    assert r.data["refund"]["status"] == "processed"
    assert r.data["paymentStatus"] == "refunded"


def test_detail_survives_gateway_failure(admin, gw):
    gw.status = "pending"
    order = make_order(total=100000)
    refund(admin, order, 100000)
    gw.fetch_error = GatewayError("down")
    r = admin.get(f"{URL}/{order.pk}")
    assert r.status_code == 200
    assert r.data["refund"]["status"] == "pending"


def test_detail_without_pending_makes_no_call(admin, gw):
    order = make_order()
    refund(admin, order, 100)
    admin.get(f"{URL}/{order.pk}")
    assert gw.fetches == 0


def test_list_never_calls_gateway(admin, gw):
    gw.status = "pending"
    refund(admin, make_order(), 100)
    admin.get(URL)
    assert gw.fetches == 0


def test_refund_is_audited(api_as, gw, make_user):
    u = make_user(role="admin", email="a@x.com")
    order = make_order()
    refund(api_as(user=u), order, 100)
    log = AuditLog.objects.get(action="order.refund")
    assert log.target == order.pk
    assert log.detail == {"amount": 100, "status": "processed"}
    assert Refund.objects.get().actor == "a@x.com"


@pytest.mark.parametrize("role", ["editor", "fulfillment"])
def test_only_refund_permission(api_as, gw, role):
    assert refund(api_as(role), make_order(), 100).status_code == 403
    assert gw.calls == []


def test_razorpay_gateway_sends_idempotency_header(settings):
    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "rzp_test_x", "secret"
    response = mock.Mock(status_code=200, text=json.dumps({"id": "rfnd_9", "status": "processed", "amount": 500}))
    response.json.return_value = {"id": "rfnd_9", "status": "processed", "amount": 500}
    with mock.patch("requests.sessions.Session.post", return_value=response) as post:
        result = RazorpayGateway().refund("pay_1", 500, "key-1", {"reason": "x"})
    assert result == RefundResult(id="rfnd_9", status="processed", amount=500)
    kwargs = post.call_args.kwargs
    assert kwargs["headers"]["X-Refund-Idempotency"] == "key-1"
    assert kwargs["timeout"]
    assert json.loads(kwargs["data"])["amount"] == 500
    assert "pay_1" in post.call_args.args[0]


def test_razorpay_gateway_needs_keys(settings):
    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "", ""
    with pytest.raises(GatewayNotConfigured):
        RazorpayGateway().refund("pay_1", 500, "k", {})


def test_razorpay_network_error_becomes_gateway_error(settings):
    import requests

    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "k", "s"
    with mock.patch("requests.sessions.Session.post", side_effect=requests.Timeout("slow")):
        with pytest.raises(GatewayError):
            RazorpayGateway().refund("pay_1", 500, "k", {})


def test_fake_backend_refunds_locally(admin, settings):
    settings.PAYMENTS_BACKEND = "fake"
    r = refund(admin, make_order(total=1000), 1000)
    assert r.status_code == 200
    assert r.data["paymentStatus"] == "refunded"
