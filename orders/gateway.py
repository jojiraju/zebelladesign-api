"""Payment provider access. Everything else talks to get_gateway(), never to Razorpay directly."""
import hashlib
import hmac
import uuid
from dataclasses import dataclass

import razorpay
import requests
from django.conf import settings

TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class RefundResult:
    id: str
    status: str
    amount: int


@dataclass(frozen=True)
class PaymentInfo:
    id: str
    order_id: str
    amount: int
    status: str


def _payment(data) -> PaymentInfo:
    return PaymentInfo(id=data["id"], order_id=data.get("order_id") or "", amount=int(data.get("amount") or 0), status=data.get("status", ""))


def _hmac_ok(secret: str, message: bytes, signature: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_webhook_signature(body: bytes, signature: str) -> bool:
    """Razorpay signs the raw webhook body with the webhook secret set in its dashboard."""
    return _hmac_ok(settings.RAZORPAY_WEBHOOK_SECRET, body, signature or "")


def payment_mode() -> str:
    return "live" if settings.RAZORPAY_KEY_ID.startswith("rzp_live_") else "test"


def public_key() -> str:
    return settings.RAZORPAY_KEY_ID


class GatewayError(Exception):
    """The outcome is unknown: a timeout or server error, so the refund may still have gone through."""


class GatewayRejected(GatewayError):
    """The provider definitely refused the request, so no money moved."""


class GatewayNotConfigured(Exception):
    """No provider keys are set on this server."""


class RazorpayGateway:
    def _client(self):
        if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
            raise GatewayNotConfigured()
        return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))

    def _raw(self, fn):
        try:
            return fn()
        except razorpay.errors.BadRequestError as exc:
            raise GatewayRejected(str(exc) or "Razorpay refused this request.") from exc
        except (razorpay.errors.ServerError, razorpay.errors.GatewayError) as exc:
            raise GatewayError(str(exc) or "Razorpay had a problem with this request.") from exc
        except requests.RequestException as exc:
            raise GatewayError("Could not reach Razorpay. Please try again.") from exc

    def _call(self, fn):
        data = self._raw(fn)
        return RefundResult(id=data["id"], status=data["status"], amount=data.get("amount", 0))

    def create_order(self, amount: int, receipt: str, notes: dict) -> str:
        client = self._client()
        data = self._raw(
            lambda: client.order.create({"amount": amount, "currency": "INR", "receipt": receipt, "notes": notes}, timeout=TIMEOUT_SECONDS)
        )
        return data["id"]

    def fetch_payment(self, payment_id: str) -> PaymentInfo:
        client = self._client()
        return _payment(self._raw(lambda: client.payment.fetch(payment_id, timeout=TIMEOUT_SECONDS)))

    def capture(self, payment_id: str, amount: int) -> PaymentInfo:
        client = self._client()
        return _payment(self._raw(lambda: client.payment.capture(payment_id, amount, {"currency": "INR"}, timeout=TIMEOUT_SECONDS)))

    def verify_payment_signature(self, order_id: str, payment_id: str, signature: str) -> bool:
        """The checkout signature: HMAC-SHA256 of "order_id|payment_id" with the key secret."""
        return _hmac_ok(settings.RAZORPAY_KEY_SECRET, f"{order_id}|{payment_id}".encode(), signature or "")

    def refund(self, payment_id: str, amount: int, idempotency_key: str, notes: dict) -> RefundResult:
        client = self._client()
        return self._call(
            lambda: client.payment.refund(
                payment_id,
                {"amount": amount, "notes": notes},
                headers={"X-Refund-Idempotency": idempotency_key},
                timeout=TIMEOUT_SECONDS,
            )
        )

    def fetch_refund(self, payment_id: str, refund_id: str) -> RefundResult:
        client = self._client()
        return self._call(lambda: client.payment.fetch_refund_id(payment_id, refund_id, timeout=TIMEOUT_SECONDS))

    def find_refund(self, payment_id: str, idempotency_key: str) -> RefundResult | None:
        """Looks a refund up by the key in its notes, for attempts whose response never arrived."""
        client = self._client()
        try:
            items = client.payment.fetch_multiple_refund(payment_id, {"count": 100}, timeout=TIMEOUT_SECONDS).get("items", [])
        except (razorpay.errors.BadRequestError, razorpay.errors.ServerError, razorpay.errors.GatewayError, requests.RequestException) as exc:
            raise GatewayError("Could not reach Razorpay.") from exc
        for item in items:
            if (item.get("notes") or {}).get("refundKey") == idempotency_key:
                return RefundResult(id=item["id"], status=item["status"], amount=item.get("amount", 0))
        return None


class FakeGateway:
    """For tests and local API work. settings refuses it when DEBUG is off.
    The website's real Razorpay window can't open with it: use Razorpay test keys for that."""

    payments: dict[str, PaymentInfo] = {}

    @staticmethod
    def signature(order_id: str, payment_id: str) -> str:
        return f"fake_sig:{order_id}|{payment_id}"

    def create_order(self, amount: int, receipt: str, notes: dict) -> str:
        return f"order_fake_{uuid.uuid4().hex[:14]}"

    def fetch_payment(self, payment_id: str) -> PaymentInfo:
        found = self.payments.get(payment_id)
        if found is None:
            raise GatewayRejected("Unknown payment.")
        return found

    def capture(self, payment_id: str, amount: int) -> PaymentInfo:
        captured = PaymentInfo(payment_id, self.fetch_payment(payment_id).order_id, amount, "captured")
        self.payments[payment_id] = captured
        return captured

    def verify_payment_signature(self, order_id: str, payment_id: str, signature: str) -> bool:
        return signature == self.signature(order_id, payment_id)

    def refund(self, payment_id: str, amount: int, idempotency_key: str, notes: dict) -> RefundResult:
        return RefundResult(id=f"rfnd_fake_{uuid.uuid4().hex[:12]}", status="processed", amount=amount)

    def fetch_refund(self, payment_id: str, refund_id: str) -> RefundResult:
        return RefundResult(id=refund_id, status="processed", amount=0)

    def find_refund(self, payment_id: str, idempotency_key: str) -> RefundResult | None:
        return None


def get_gateway():
    return FakeGateway() if settings.PAYMENTS_BACKEND == "fake" else RazorpayGateway()
