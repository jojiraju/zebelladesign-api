import re
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from rest_framework.exceptions import ValidationError

from config.checks import validate_runtime
from core.exceptions import api_exception_handler

ROOT = Path(__file__).resolve().parent.parent


def test_unknown_store_path_uses_store_error_shape(anon):
    r = anon.get("/api/store/nope")
    assert r.status_code == 404
    assert set(r.json()) >= {"error", "code"}
    assert "message" not in r.json()


def test_store_validation_error_shape(rf):
    request = rf.post("/api/store/x")
    r = api_exception_handler(ValidationError({"first_name": ["Bad."]}), {"request": request})
    assert r.status_code == 400
    assert r.data == {"error": "First name: Bad.", "code": "invalid", "fields": {"firstName": "Bad."}}


def test_store_server_error_shape(rf):
    request = rf.get("/api/store/x")
    r = api_exception_handler(RuntimeError("boom"), {"request": request})
    assert r.status_code == 500
    assert r.data["code"] == "server_error" and r.data["error"]


def test_admin_errors_unchanged(anon):
    r = anon.get("/api/admin/products")
    assert r.status_code == 401
    assert "message" in r.json() and "error" not in r.json()


def test_cors_default_and_example_include_website_dev_origin():
    settings_src = (ROOT / "config" / "settings.py").read_text()
    assert "http://localhost:3000" in settings_src
    example = (ROOT / ".env.example").read_text()
    line = next(l for l in example.splitlines() if l.startswith("CORS_ORIGINS="))
    assert "http://localhost:3000" in line


def test_demo_purchases_refused_without_debug():
    with pytest.raises(ImproperlyConfigured):
        validate_runtime(debug=False, secret_key="x" * 40, payments_backend="razorpay", allow_demo_purchases=True)
    validate_runtime(debug=True, secret_key="", payments_backend="fake", allow_demo_purchases=True)


def test_store_settings_exist(settings):
    assert settings.PAYMENT_HOLD_MINUTES == 30
    assert settings.SITE_URL.startswith("http")
    for scope in ("store_login", "store_register", "store_reset", "store_track", "store_contact", "store_newsletter"):
        assert re.match(r"^\d+/(min|hour)$", settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"][scope])
