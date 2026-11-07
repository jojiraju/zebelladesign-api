"""A refund the provider accepted must never be lost, and retries must never pay out twice."""
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from audit.models import AuditLog
from orders import services
from orders.gateway import GatewayError, GatewayRejected, RazorpayGateway, RefundResult
from orders.models import Order, Refund
from tests.conftest_orders import make_order

URL = "/api/admin/orders"


class Stub:
    def __init__(self):
        self.error, self.calls, self.keys, self.found = None, [], [], None
        self.status = "processed"

    def refund(self, payment_id, amount, idempotency_key, notes):
        self.calls.append(amount)
        self.keys.append(idempotency_key)
        if self.error:
            raise self.error
        return RefundResult(id=f"rfnd_{len(self.calls)}", status=self.status, amount=amount)

    def fetch_refund(self, payment_id, refund_id):
        return RefundResult(id=refund_id, status="processed", amount=0)

    def find_refund(self, payment_id, idempotency_key):
        return self.found


@pytest.fixture
def gw(monkeypatch):
    stub = Stub()
    monkeypatch.setattr("orders.services.get_gateway", lambda: stub)
    return stub


@pytest.fixture
def admin(api_as):
    return api_as("admin")


def post(client, order, amount, key="attempt-1"):
    return client.post(f"{URL}/{order.pk}/refund", {"amount": amount, "reason": "r", "idempotencyKey": key})


@pytest.mark.parametrize("key", [None, "", "short", 12345678, "x" * 101])
def test_key_is_required_and_sane(admin, gw, key):
    r = admin.post(f"{URL}/{make_order().pk}/refund", {"amount": 100, "idempotencyKey": key})
    assert r.status_code == 400
    assert gw.calls == []


def test_double_submit_with_same_key_refunds_once(admin, gw):
    order = make_order(total=100000)
    first = post(admin, order, 30000)
    second = post(admin, order, 30000)
    assert (first.status_code, second.status_code) == (200, 200)
    assert gw.calls == [30000]
    assert Refund.objects.filter(order=order).count() == 1
    assert second.data["refund"]["amount"] == 30000


def test_same_key_with_different_amount_is_rejected(admin, gw):
    order = make_order(total=100000)
    post(admin, order, 30000)
    assert post(admin, order, 40000).status_code == 400
    assert gw.calls == [30000]


def test_same_key_on_another_order_is_independent(admin, gw):
    post(admin, make_order(total=1000), 500)
    post(admin, make_order(total=1000), 500)
    assert len(gw.calls) == 2
    assert gw.keys[0] != gw.keys[1]


def test_different_attempts_are_separate_refunds(admin, gw):
    order = make_order(total=100000)
    post(admin, order, 30000, key="attempt-a")
    post(admin, order, 30000, key="attempt-b")
    assert gw.calls == [30000, 30000]
    assert gw.keys[0] != gw.keys[1]


def test_definite_rejection_records_nothing_and_can_retry(admin, gw):
    order = make_order(total=1000)
    gw.error = GatewayRejected("Not enough balance.")
    r = post(admin, order, 500)
    assert r.status_code == 502
    assert r.data["message"] == "Not enough balance."
    assert Refund.objects.count() == 0
    gw.error = None
    assert post(admin, order, 500).status_code == 200
    assert gw.keys[0] == gw.keys[1]


def test_unknown_outcome_keeps_a_record_and_blocks_the_amount(admin, gw):
    order = make_order(total=100000)
    gw.error = GatewayError("timed out")
    r = post(admin, order, 50000)
    assert r.status_code == 502
    assert "confirm" in r.data["message"]
    row = Refund.objects.get(order=order)
    assert row.status == "unknown"
    assert row.amount == 50000
    # The money may have gone, so it can't be refunded again under a new attempt.
    gw.error = None
    assert post(admin, order, 60000, key="attempt-other").status_code == 400
    assert gw.calls == [50000]


def test_retry_of_unknown_reuses_key_and_settles(admin, gw):
    order = make_order(total=50000)
    gw.error = GatewayError("timed out")
    post(admin, order, 50000)
    gw.error = None
    r = post(admin, order, 50000)
    assert r.status_code == 200
    assert gw.keys[0] == gw.keys[1]
    assert Refund.objects.get(order=order).status == "processed"
    assert r.data["paymentStatus"] == "refunded"


def test_failed_refund_row_means_a_new_attempt_is_needed(admin, gw):
    order = make_order(total=1000)
    post(admin, order, 500)
    Refund.objects.filter(order=order).update(status="failed")
    assert post(admin, order, 500).status_code == 400
    assert post(admin, order, 500, key="attempt-new").status_code == 200
    assert gw.keys[0] != gw.keys[1]


def test_database_failure_after_gateway_success_is_recoverable(api_as, gw, make_user):
    admin_user = make_user(role="admin")
    order = make_order(total=1000)
    with mock.patch("orders.services._settle", side_effect=RuntimeError("db went away")):
        with pytest.raises(RuntimeError):
            services.issue_refund(admin_user, order.pk, 1000, "r", "attempt-1")
    row = Refund.objects.get(order=order)
    assert row.status == "initiated"
    gw.found = RefundResult(id="rfnd_found", status="processed", amount=1000)
    r = api_as(user=admin_user).get(f"{URL}/{order.pk}")
    row.refresh_from_db()
    assert (row.status, row.provider_refund_id) == ("processed", "rfnd_found")
    assert r.data["paymentStatus"] == "refunded"


def test_detail_reconciles_unknown_refund(admin, gw):
    order = make_order(total=1000)
    gw.error = GatewayError("timed out")
    post(admin, order, 1000)
    gw.error, gw.found = None, RefundResult(id="rfnd_9", status="processed", amount=1000)
    r = admin.get(f"{URL}/{order.pk}")
    assert r.data["refund"]["status"] == "processed"
    assert r.data["paymentStatus"] == "refunded"


def test_recent_unknown_stays_unknown_when_not_found(admin, gw):
    order = make_order(total=1000)
    gw.error = GatewayError("timed out")
    post(admin, order, 1000)
    gw.error = None
    assert admin.get(f"{URL}/{order.pk}").data["refund"]["status"] == "unknown"


def test_old_unknown_not_found_becomes_failed_and_frees_the_amount(admin, gw):
    order = make_order(total=1000)
    gw.error = GatewayError("timed out")
    post(admin, order, 1000)
    Refund.objects.filter(order=order).update(at=timezone.now() - timedelta(minutes=16))
    gw.error = None
    assert admin.get(f"{URL}/{order.pk}").data["refund"]["status"] == "failed"
    assert post(admin, order, 1000, key="attempt-next").status_code == 200


def test_reading_an_order_with_nothing_new_does_not_touch_it(admin, gw):
    order = make_order(total=1000)
    gw.error = GatewayError("timed out")
    post(admin, order, 1000)
    before = Order.objects.get(pk=order.pk).updated_at
    gw.error = None
    admin.get(f"{URL}/{order.pk}")
    assert Order.objects.get(pk=order.pk).updated_at == before


def test_unknown_outcome_is_audited(admin, gw):
    order = make_order(total=1000)
    gw.error = GatewayError("timed out")
    post(admin, order, 1000)
    assert AuditLog.objects.get(action="order.refund").detail == {"amount": 1000, "status": "unknown"}


def test_razorpay_finds_refund_by_key(settings):
    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "k", "s"
    payload = {"items": [
        {"id": "rfnd_1", "status": "processed", "amount": 100, "notes": {"refundKey": "other"}},
        {"id": "rfnd_2", "status": "pending", "amount": 500, "notes": {"refundKey": "mine"}},
    ]}
    with mock.patch("razorpay.resources.payment.Payment.fetch_multiple_refund", return_value=payload):
        assert RazorpayGateway().find_refund("pay_1", "mine") == RefundResult(id="rfnd_2", status="pending", amount=500)
        assert RazorpayGateway().find_refund("pay_1", "absent") is None


def test_razorpay_bad_request_is_a_definite_rejection(settings):
    import razorpay

    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "k", "s"
    with mock.patch("razorpay.resources.payment.Payment.refund", side_effect=razorpay.errors.BadRequestError("too much")):
        with pytest.raises(GatewayRejected):
            RazorpayGateway().refund("pay_1", 500, "k", {})


def test_razorpay_server_error_is_unknown_not_rejected(settings):
    import razorpay

    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "k", "s"
    with mock.patch("razorpay.resources.payment.Payment.refund", side_effect=razorpay.errors.ServerError("boom")):
        with pytest.raises(GatewayError) as caught:
            RazorpayGateway().refund("pay_1", 500, "k", {})
    assert not isinstance(caught.value, GatewayRejected)
