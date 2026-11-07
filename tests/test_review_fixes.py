import random
from io import BytesIO

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.exceptions import ValidationError

from config.checks import validate_runtime
from tests.conftest_catalog import product_body
from uploads.processing import process_image


def test_corrupt_avif_is_a_validation_error_never_a_crash():
    buf = BytesIO()
    Image.effect_noise((64, 64), 40).convert("RGB").save(buf, "AVIF")
    good = buf.getvalue()
    rng = random.Random(7)
    for _ in range(300):
        bad = bytearray(good)
        for _ in range(rng.randint(1, 12)):
            bad[rng.randrange(len(bad))] = rng.randrange(256)
        file = SimpleUploadedFile("x.avif", bytes(bad), content_type="image/avif")
        try:
            process_image(file)
        except ValidationError:
            pass  # Rejected with a message: exactly what a bad file should get.


def test_invalid_second_variant_gets_a_readable_400(api_as):
    body = product_body(variants=[{"id": "m", "sku": "a"}, {"id": "l", "sku": "b", "size": "x" * 61}])
    r = api_as("editor").post("/api/admin/products", body)
    assert r.status_code == 400
    assert "60 characters" in r.data["message"]
    assert "Variants" in r.data["message"]


@pytest.mark.parametrize("key", ["", "short", "generate-with-python-secrets-token-urlsafe-50"])
def test_placeholder_or_short_secret_key_refused(key):
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        validate_runtime(debug=False, secret_key=key, payments_backend="razorpay")


def test_real_secret_key_accepted():
    validate_runtime(debug=False, secret_key="k7Hq2-" * 10, payments_backend="razorpay")


def test_backups_never_reach_the_image_or_git():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    assert "deploy/backups" in (root / ".dockerignore").read_text().split()
    assert "deploy/backups/" in (root / ".gitignore").read_text().split()
