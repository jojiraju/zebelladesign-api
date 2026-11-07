"""Payment provider access. Everything else talks to get_gateway(), never to Razorpay directly."""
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


class GatewayError(Exception):
    """The provider refused the request or could not be reached."""


class GatewayNotConfigured(Exception):
    """No provider keys are set on this server."""


class RazorpayGateway:
    def _client(self):
        if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
            raise GatewayNotConfigured()
        return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))

    def _call(self, fn):
        try:
            data = fn()
        except (razorpay.errors.BadRequestError, razorpay.errors.ServerError, razorpay.errors.GatewayError) as exc:
            raise GatewayError(str(exc) or "Razorpay refused this request.") from exc
        except requests.RequestException as exc:
            raise GatewayError("Could not reach Razorpay. Please try again.") from exc
        return RefundResult(id=data["id"], status=data["status"], amount=data.get("amount", 0))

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


class FakeGateway:
    """For local work with seeded orders. settings refuses it when DEBUG is off."""

    def refund(self, payment_id: str, amount: int, idempotency_key: str, notes: dict) -> RefundResult:
        return RefundResult(id=f"rfnd_fake_{uuid.uuid4().hex[:12]}", status="processed", amount=amount)

    def fetch_refund(self, payment_id: str, refund_id: str) -> RefundResult:
        return RefundResult(id=refund_id, status="processed", amount=0)


def get_gateway():
    return FakeGateway() if settings.PAYMENTS_BACKEND == "fake" else RazorpayGateway()
