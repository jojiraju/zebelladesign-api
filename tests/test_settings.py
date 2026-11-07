import pytest
from django.core.exceptions import ImproperlyConfigured

from config.checks import validate_runtime

GOOD_KEY = "x" * 50


def test_fake_payments_refused_without_debug():
    with pytest.raises(ImproperlyConfigured, match="PAYMENTS_BACKEND"):
        validate_runtime(debug=False, secret_key=GOOD_KEY, payments_backend="fake")


def test_fake_payments_allowed_in_debug():
    validate_runtime(debug=True, secret_key="", payments_backend="fake")


def test_production_settings_require_secret_key():
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        validate_runtime(debug=False, secret_key="", payments_backend="razorpay")


def test_unknown_payment_backend_refused():
    with pytest.raises(ImproperlyConfigured, match="PAYMENTS_BACKEND"):
        validate_runtime(debug=True, secret_key=GOOD_KEY, payments_backend="paypal")
